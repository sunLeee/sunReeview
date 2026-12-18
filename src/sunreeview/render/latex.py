"""LaTeX in cards: Anki syntax to the form KaTeX reads, and an optional image path.

Decision 2026-12-17: LaTeX is always supported. The card page draws ``\\( \\)``, ``\\[ \\]`` and
``$$ $$`` with KaTeX (a static script, see ``web/static/mathrender.js``). This module only
rewrites the text of one rendered card side before it is sanitized:

* ``[$]x[/$]`` becomes ``\\(x\\)`` and ``[$$]x[/$$]`` becomes ``\\[x\\]``.
* ``[latex]...[/latex]`` becomes math when its body is math only (or text with ``$..$`` spans).
  A body that needs packages, tikz or other TeX that KaTeX cannot read stays as written and
  the ``latex_not_rendered`` warning is recorded.
* Tags inside an existing ``\\( \\)`` or ``\\[ \\]`` span are removed, as Anki does for MathJax,
  because the page script reads one text node.

It runs at render time. The stored note is never changed. The tag syntax is the one of Anki
rslib/src/latex.rs (commit d0d3522): three tags, case-insensitive, a line break is a ``<br>``
or ``<div>`` tag, the body is stripped of HTML and its entities are decoded.

The optional second half (``render_images``) turns the same blocks into PNG files with the
system ``latex`` and ``dvipng``, like Anki. It is off unless the caller passes a media folder.
"""

from __future__ import annotations

import hashlib
import html
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from sunreeview.render.textutil import strip_html
from sunreeview.store.fsutil import CREATE_NO_WINDOW, replace_file

WARNING = "latex_not_rendered"
MAX_MATH_SPAN = 100_000  # a longer \( \) span is left alone
MAX_BODY_CHARS = 20_000  # a longer [latex] body is not converted

_OPEN = re.compile(r"\[latex\]|\[\$\$\]|\[\$\]", re.IGNORECASE)
_CLOSERS = {
    "[latex]": re.compile(r"\[/latex\]", re.IGNORECASE),
    "[$$]": re.compile(r"\[/\$\$\]", re.IGNORECASE),
    "[$]": re.compile(r"\[/\$\]", re.IGNORECASE),
}
_NEWLINES = re.compile(r"<br(?: /)?>|<div>", re.IGNORECASE)
_DOLLARS = re.compile(r"(?<!\\)\$\$|(?<!\\)\$")
_MATHY = re.compile(r"[\\^_=]|\{[^}]*\}")
_DISPLAY_ENV = re.compile(
    r"\\begin\{(equation|align|alignat|gather|CD)(\*?)\}.*\\end\{\1\2\}\Z", re.DOTALL
)
# What the image path must never feed to TeX, and what KaTeX cannot do (packages, tikz). Anki
# has no such list; this one covers file access, shell access, package loading and catcode tricks.
UNSAFE_TEX = re.compile(
    r"\\(?:write|immediate|input|include|openin|openout|read|readline|newwrite|newread"
    r"|closein|closeout|csname|detokenize|scantokens|catcode|usepackage|RequirePackage"
    r"|documentclass|directlua|lstinputlisting|verbatiminput|special|pdfshellescape"
    r"|ShellEscape|url|href|includegraphics|usetikzlibrary)(?![A-Za-z])"
    r"|\^\^|\\begin\{(?:tikzpicture|document|filecontents)",
    re.IGNORECASE,
)
# Commands in the text part of a mixed [latex] body that KaTeX does not draw outside math.
_TEXT_ONLY = re.compile(r"\\(?:textbf|textit|emph|section|item|begin|end|par|newline)(?![A-Za-z])")


@dataclass(slots=True)
class LatexResult:
    text: str
    warnings: list[str] = field(default_factory=list)


def _body_text(raw: str) -> str:
    """Plain text of a tag body: line-break tags become newlines, tags go, entities decode."""
    return strip_html(_NEWLINES.sub("\n", raw))


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def _prose(text: str) -> str:
    return _esc(text).replace("\n", "<br>")


def _mixed(body: str) -> str | None:
    """Text with ``$..$`` and ``$$..$$`` spans to HTML, or None if it cannot be drawn."""
    out: list[str] = []
    pos = 0
    while True:
        open_ = _DOLLARS.search(body, pos)
        if open_ is None:
            break
        close = _DOLLARS.search(body, open_.end())
        while close is not None and close.group() != open_.group():
            close = _DOLLARS.search(body, close.end())
        if close is None:
            return None
        text = body[pos : open_.start()]
        if _TEXT_ONLY.search(text):
            return None
        out.append(_prose(text))
        math = body[open_.end() : close.start()]
        left, right = ("\\[", "\\]") if open_.group() == "$$" else ("\\(", "\\)")
        out.append(f"{left}{_esc(math)}{right}")
        pos = close.end()
    tail = body[pos:]
    if _TEXT_ONLY.search(tail):
        return None
    out.append(_prose(tail))
    return "".join(out)


def _latex_block(body: str) -> str | None:
    """The replacement for one ``[latex]`` body, or None to keep the original text."""
    text = body.strip()
    if not text or len(text) > MAX_BODY_CHARS or UNSAFE_TEX.search(text):
        return None
    if "\\(" in text or "\\[" in text:
        return _prose(text)  # already in KaTeX form
    if _DOLLARS.search(text):
        return _mixed(text)
    if not _MATHY.search(text):
        return _prose(text)  # plain words, no math syntax
    if _DISPLAY_ENV.match(text):
        return _esc(text)  # the page script reads \begin{align} ... \end{align} itself
    return f"\\[{_esc(text)}\\]"


def _replace_tag(tag: str, body_raw: str) -> str | None:
    body = _body_text(body_raw)
    if tag == "[$]":
        return f"\\({_esc(body)}\\)" if body.strip() else None
    if tag == "[$$]":
        return f"\\[{_esc(body)}\\]" if body.strip() else None
    return _latex_block(body)


def convert_anki_tags(text: str) -> LatexResult:
    """Replace the Anki tags in ``text`` (card HTML). Linear: no tag is searched twice."""
    if "[" not in text:
        return LatexResult(text)
    out: list[str] = []
    warnings: list[str] = []
    pos = scan = 0
    dead: set[str] = set()  # tags with no closing tag from here to the end
    while True:
        match = _OPEN.search(text, scan)
        if match is None:
            break
        tag = match.group().lower()
        closer = None if tag in dead else _CLOSERS[tag].search(text, match.end())
        if closer is None:
            dead.add(tag)
            scan = match.end()
            continue
        replacement = _replace_tag(tag, text[match.end() : closer.start()])
        if replacement is None:
            if tag == "[latex]" and WARNING not in warnings:
                warnings.append(WARNING)
            scan = closer.end()  # keep the original text and go on after it
            continue
        out.append(text[pos : match.start()])
        out.append(replacement)
        pos = scan = closer.end()
    out.append(text[pos:])
    return LatexResult("".join(out), warnings)


def clean_math_spans(text: str) -> str:
    """Remove tags inside ``\\( \\)`` and ``\\[ \\]`` spans that hold a ``<``."""
    if "\\" not in text or "<" not in text:
        return text
    out: list[str] = []
    pos = scan = 0
    while True:
        at = text.find("\\", scan)
        if at < 0 or at + 1 >= len(text):
            break
        kind = text[at + 1]
        if kind not in "([" or (at > 0 and text[at - 1] == "\\"):
            scan = at + 1
            continue
        end = text.find("\\)" if kind == "(" else "\\]", at + 2)
        if end < 0:
            scan = at + 2
            continue
        span = text[at + 2 : end]
        scan = end + 2
        if "<" not in span or len(span) > MAX_MATH_SPAN:
            continue
        out.append(text[pos:at])
        out.append(text[at : at + 2] + _esc(_body_text(span)) + text[end : end + 2])
        pos = scan
    out.append(text[pos:])
    return "".join(out)


def convert(text: str) -> LatexResult:
    """Anki tags to KaTeX delimiters, then tag-free math spans. The entry point of the engine."""
    result = convert_anki_tags(text)
    result.text = clean_math_spans(result.text)
    return result


# ----- optional: images through the system TeX (off by default) ------------------------------

HEADER = (
    "\\documentclass[12pt]{article}\n\\special{papersize=3in,5in}\n"
    "\\usepackage[utf8]{inputenc}\n\\usepackage{amssymb,amsmath}\n\\pagestyle{empty}\n"
    "\\setlength{\\parindent}{0in}\n\\begin{document}\n"
)
FOOTER = "\n\\end{document}"
TOOL_TIMEOUT_SECONDS = 20.0
MAX_IMAGES_PER_CALL = 20
_SAFE_ENV_KEYS = ("PATH", "HOME", "TEXMFHOME", "TEXMFVAR", "TEXMFCONFIG", "SYSTEMROOT", "LANG")


def tools_available() -> bool:
    """True when both ``latex`` and ``dvipng`` can be found on PATH."""
    return shutil.which("latex") is not None and shutil.which("dvipng") is not None


def tex_source_for(tag: str, body: str) -> str:
    """The text that goes between the header and footer (the same wrapping as Anki)."""
    if tag == "[$]":
        return f"${body}$"
    if tag == "[$$]":
        return f"\\begin{{displaymath}}{body}\\end{{displaymath}}"
    return body


def image_name(tex: str) -> str:
    """``latex-<sha1>.png`` of the TeX text, the same name rule as Anki."""
    return f"latex-{hashlib.sha1(tex.encode('utf-8')).hexdigest()}.png"  # noqa: S324


def _run(args: list[str], cwd: Path) -> bool:
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["openin_any"] = "p"  # paranoid: no absolute path, no parent folder, no dot file
    env["openout_any"] = "p"
    try:
        done = subprocess.run(  # noqa: S603 (argument list, no shell)
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TOOL_TIMEOUT_SECONDS,
            check=False,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def make_image(tex: str, media_dir: Path) -> str | None:
    """Make ``media_dir/latex-<sha1>.png`` for ``tex`` unless it exists. Returns the file name,
    or None when the text is unsafe, a tool is missing, or TeX fails or runs too long."""
    if UNSAFE_TEX.search(tex) or len(tex) > MAX_BODY_CHARS:
        return None
    name = image_name(tex)
    target = media_dir / name
    if target.is_file():
        return name
    latex, dvipng = shutil.which("latex"), shutil.which("dvipng")
    if latex is None or dvipng is None:
        return None
    with tempfile.TemporaryDirectory(prefix="sunreeview-latex-") as tmp:
        folder = Path(tmp)
        (folder / "tmp.tex").write_text(HEADER + tex + FOOTER, encoding="utf-8", newline="\n")
        steps = [
            [latex, "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode", "tmp.tex"],
            [dvipng, "-bg", "Transparent", "-D", "200", "-T", "tight", "tmp.dvi", "-o", "tmp.png"],
        ]
        if not all(_run(step, folder) for step in steps) or not (folder / "tmp.png").is_file():
            return None
        media_dir.mkdir(parents=True, exist_ok=True)
        part = media_dir / f".{name}.part"
        shutil.copyfile(folder / "tmp.png", part)
        replace_file(part, target)
    return name


def render_images(text: str, media_dir: Path) -> LatexResult:
    """Replace each Anki tag by ``<img class=latex>`` made with the system TeX. A block that
    cannot be made stays as written (the KaTeX path then handles it). Does nothing when
    ``latex`` or ``dvipng`` is missing."""
    if "[" not in text or not tools_available():
        return LatexResult(text)
    out: list[str] = []
    pos = scan = made = 0
    dead: set[str] = set()
    while made < MAX_IMAGES_PER_CALL:
        match = _OPEN.search(text, scan)
        if match is None:
            break
        tag = match.group().lower()
        closer = None if tag in dead else _CLOSERS[tag].search(text, match.end())
        if closer is None:
            dead.add(tag)
            scan = match.end()
            continue
        scan = closer.end()
        tex = tex_source_for(tag, _body_text(text[match.end() : closer.start()]))
        name = make_image(tex, media_dir)
        if name is None:
            continue
        made += 1
        out.append(text[pos : match.start()])
        out.append(f'<img class="latex" alt="{html.escape(tex, quote=True)}" src="{name}">')
        pos = scan
    out.append(text[pos:])
    return LatexResult("".join(out))
