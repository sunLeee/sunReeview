"""Cloze deletions: tokenizer, parser and the ``cloze`` and ``cloze-only`` filters.

Ported from Anki rslib/src/cloze.rs (commit d0d3522). The tokenizer is a linear scanner, not
the nom parser of the original. Nesting is capped at 10 open clozes and MathJax spans are
respected, as in the original. Image occlusion shapes are not drawn (plan v2 section 2.12).
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from sunreeview.render.textutil import strip_html

MAX_CLOZE_NUMBER = 500
MAX_OPEN_CLOZES = 10
_U16_MAX = 65535
_IMAGE_OCCLUSION = "image-occlusion:"

_CANDIDATE = re.compile(r"\{\{c|\}\}|\\[()\[\]]")
_OPEN = re.compile(r"\{\{c([0-9,]*)::")
_MATHJAX_OPEN = re.compile(r"\\[(\[]")
_MATHJAX_CLOSE = re.compile(r"\\[\])]")


@dataclass(slots=True)
class _Cloze:
    ordinals: list[int]
    nodes: list[str | _Cloze] = field(default_factory=list)
    hint: str | None = None

    def hint_text(self) -> str:
        return self.hint if self.hint is not None else "..."

    def clozed_text(self) -> str:
        return "".join(n if isinstance(n, str) else n.clozed_text() for n in self.nodes)

    def image_occlusion(self) -> str | None:
        if self.nodes and isinstance(self.nodes[0], str):
            first = self.nodes[0]
            if first.startswith(_IMAGE_OCCLUSION):
                return first[len(_IMAGE_OCCLUSION) :]
        return None


def _parse_ordinals(digits: str) -> list[int]:
    found = set()
    for part in digits.split(","):
        if part and part.isascii() and part.isdigit() and int(part) <= _U16_MAX:
            found.add(int(part))
    return sorted(found)


def _tokenize(text: str) -> Iterator[tuple[str, list[int] | str | None]]:
    """Yield ("open", ordinals), ("text", str) and ("close", None) tokens."""
    pos = start = 0
    math_close: str | None = None  # closing delimiter of the MathJax span we are in
    math_id = -1
    next_id = 0
    regions: list[int | None] = []  # per open cloze: the MathJax span it was opened in
    last_close = {"\\)": text.rfind("\\)"), "\\]": text.rfind("\\]")}
    while True:
        match = _CANDIDATE.search(text, pos)
        if match is None:
            break
        at = match.start()
        token = match.group()
        if token == "{{c":
            opened = _OPEN.match(text, at)
            ordinals = _parse_ordinals(opened.group(1)) if opened else []
            if opened and ordinals:
                if start < at:
                    yield "text", text[start:at]
                regions.append(math_id if math_close is not None else None)
                yield "open", ordinals
                pos = start = opened.end()
            else:
                pos = at + 1
        elif token == "}}":
            can_close = math_close is None or (bool(regions) and regions[-1] == math_id)
            if can_close:
                if start < at:
                    yield "text", text[start:at]
                if regions:
                    regions.pop()
                yield "close", None
                pos = start = at + 2
            else:
                pos = at + 1
        elif math_close is None:
            # Outside MathJax only an opening delimiter with a closing one later counts.
            closing = "\\)" if token == "\\(" else "\\]" if token == "\\[" else None
            if closing is not None and last_close[closing] >= at + 2:
                math_close = closing
                math_id = next_id
                next_id += 1
                pos = at + 2
            else:
                pos = at + 1
        elif token == math_close:
            math_close = None
            pos = at + 2
        else:
            pos = at + 1
    if start < len(text):
        yield "text", text[start:]


def _parse(text: str) -> list[str | _Cloze]:
    open_clozes: list[_Cloze] = []
    output: list[str | _Cloze] = []
    for kind, value in _tokenize(text):
        if kind == "open":
            if len(open_clozes) < MAX_OPEN_CLOZES:
                open_clozes.append(_Cloze(ordinals=value))  # type: ignore[arg-type]
        elif kind == "text":
            chunk: str = value  # type: ignore[assignment]
            if open_clozes:
                cloze = open_clozes[-1]
                if not chunk.startswith(_IMAGE_OCCLUSION):
                    head, sep, tail = chunk.partition("::")
                    if sep:
                        chunk = head
                        cloze.hint = tail
                cloze.nodes.append(chunk)
            else:
                output.append(chunk)
        elif open_clozes:
            done = open_clozes.pop()
            (open_clozes[-1].nodes if open_clozes else output).append(done)
        else:
            output.append("}}")
    return output


def _ordinals_str(ordinals: list[int]) -> str:
    return ",".join(str(o) for o in ordinals)


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


class _Reveal:
    def __init__(self, ord_: int, question: bool, on_image_occlusion: Callable[[], None] | None):
        self.ord = ord_
        self.question = question
        self.on_image_occlusion = on_image_occlusion
        self.active_found = False

    def cloze(self, cloze: _Cloze, buf: list[str]) -> None:
        active = self.ord in cloze.ordinals
        self.active_found = self.active_found or active
        if cloze.image_occlusion() is not None:
            if self.on_image_occlusion is not None:
                self.on_image_occlusion()
            return
        ords = _ordinals_str(cloze.ordinals)
        if self.question and active:
            inner: list[str] = []
            self.nodes(cloze.nodes, inner)
            buf.append(
                f'<span class="cloze" data-cloze="{_attr("".join(inner))}" '
                f'data-ordinal="{ords}">[{cloze.hint_text()}]</span>'
            )
        elif active:
            buf.append(f'<span class="cloze" data-ordinal="{ords}">')
            self.nodes(cloze.nodes, buf)
            buf.append("</span>")
        else:
            buf.append(f'<span class="cloze-inactive" data-ordinal="{ords}">')
            self.nodes(cloze.nodes, buf)
            buf.append("</span>")

    def nodes(self, nodes: list[str | _Cloze], buf: list[str]) -> None:
        for node in nodes:
            if isinstance(node, str):
                buf.append(node)
            else:
                self.cloze(node, buf)


def reveal_cloze_text(
    text: str,
    cloze_ord: int,
    question: bool,
    on_image_occlusion: Callable[[], None] | None = None,
) -> str:
    """Render the clozes for card number ``cloze_ord`` (N, not N - 1). Empty if N is absent."""
    reveal = _Reveal(cloze_ord, question, on_image_occlusion)
    buf: list[str] = []
    reveal.nodes(_parse(text), buf)
    return "".join(buf) if reveal.active_found else ""


def _collect(node: str | _Cloze, cloze_ord: int, question: bool, out: list[str]) -> None:
    if isinstance(node, str):
        return
    if cloze_ord in node.ordinals:
        out.append(node.hint_text() if question else node.clozed_text())
    for child in node.nodes:
        _collect(child, cloze_ord, question, out)


def reveal_cloze_text_only(text: str, cloze_ord: int, question: bool) -> str:
    out: list[str] = []
    for node in _parse(text):
        _collect(node, cloze_ord, question, out)
    return ", ".join(out)


def extract_cloze_for_typing(text: str, cloze_ord: int) -> str:
    """The answers of cloze N, joined by ", " (one entry if they are all the same)."""
    out: list[str] = []
    for node in _parse(text):
        _collect(node, cloze_ord, False, out)
    if not out:
        return ""
    if min(out) == max(out):
        return out[-1]
    return ", ".join(out)


def cloze_numbers_in_string(text: str) -> set[int]:
    """The cloze numbers (1 and up) that appear in the text, as written."""
    found: set[int] = set()

    def walk(nodes: list[str | _Cloze]) -> None:
        for node in nodes:
            if not isinstance(node, str):
                found.update(o for o in node.ordinals if o != 0)
                walk(node.nodes)

    walk(_parse(text))
    return found


def strip_html_inside_mathjax(text: str) -> str:
    """Strip tags inside ``\\(..\\)`` and ``\\[..\\]`` spans, which MathJax cannot read."""
    if "\\" not in text:
        return text
    out: list[str] = []
    pos = 0
    while True:
        opened = _MATHJAX_OPEN.search(text, pos)
        if opened is None:
            break
        closed = _MATHJAX_CLOSE.search(text, opened.end())
        if closed is None:
            break
        out.append(text[pos : opened.end()])
        out.append(strip_html(text[opened.end() : closed.start()], preserve_entities=True))
        out.append(closed.group())
        pos = closed.end()
    out.append(text[pos:])
    return "".join(out)
