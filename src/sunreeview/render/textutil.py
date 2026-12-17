"""Text helpers of the renderer: strip_html, entity decoding, size limits.

Ported from Anki rslib/src/text.rs (commit d0d3522). The regexes of the original can backtrack
badly on unclosed constructs, so ``strip_html`` is a linear scanner here.
"""

from __future__ import annotations

import html
import re

from sunreeview.render.types import RenderError

# Input and work limits (the deck repository is untrusted).
MAX_FIELD_CHARS = 1_000_000
MAX_TEMPLATE_CHARS = 500_000
MAX_CSS_CHARS = 1_000_000
MAX_FIELDS = 2_000
MAX_OUTPUT_CHARS = 4_000_000
MAX_WORK_CHARS = 16_000_000
MAX_NESTING = 64
MAX_FILTERS = 16


def limit_error(message: str) -> RenderError:
    return RenderError(message, code="E_LIMIT")


class Budget:
    """Counts the characters a render has produced or processed."""

    __slots__ = ("output", "work")

    def __init__(self) -> None:
        self.output = 0
        self.work = 0

    def spend(self, chars: int) -> None:
        self.work += chars
        if self.work > MAX_WORK_CHARS:
            raise limit_error("render work limit exceeded")

    def emit(self, chars: int) -> None:
        self.output += chars
        self.spend(chars)
        if self.output > MAX_OUTPUT_CHARS:
            raise limit_error("rendered card is too large")


_STYLE_OPEN = re.compile(r"<style", re.IGNORECASE)
_STYLE_CLOSE = re.compile(r"</style>", re.IGNORECASE)
_SCRIPT_OPEN = re.compile(r"<script", re.IGNORECASE)
_SCRIPT_CLOSE = re.compile(r"</script>", re.IGNORECASE)


def strip_html(text: str, *, preserve_entities: bool = False) -> str:
    """Remove tags, comments, style and script blocks. Decode entities unless asked not to."""
    if "<" not in text:
        return text if preserve_entities else decode_entities(text)
    out: list[str] = []
    pos = 0
    n = len(text)
    # A "missing" flag means no closing marker exists after this point, so later tries fail too.
    no_comment_end = no_style_end = no_script_end = no_gt = False
    while pos < n:
        lt = text.find("<", pos)
        if lt < 0:
            out.append(text[pos:])
            break
        out.append(text[pos:lt])
        end = -1
        if text.startswith("<!--", lt) and not no_comment_end:
            found = text.find("-->", lt + 4)
            if found < 0:
                no_comment_end = True
            else:
                end = found + 3
        if end < 0 and not no_style_end and _STYLE_OPEN.match(text, lt):
            gt = text.find(">", lt + 6)
            close = _STYLE_CLOSE.search(text, gt + 1) if gt >= 0 else None
            if close is None:
                no_style_end = True
            else:
                end = close.end()
        if end < 0 and not no_script_end and _SCRIPT_OPEN.match(text, lt):
            gt = text.find(">", lt + 7)
            close = _SCRIPT_CLOSE.search(text, gt + 1) if gt >= 0 else None
            if close is None:
                no_script_end = True
            else:
                end = close.end()
        if end < 0 and not no_gt:
            gt = text.find(">", lt + 1)
            if gt < 0:
                no_gt = True
            else:
                end = gt + 1
        if end < 0:
            out.append(text[lt:])
            break
        pos = end
    stripped = "".join(out)
    return stripped if preserve_entities else decode_entities(stripped)


def decode_entities(text: str) -> str:
    if "&" not in text:
        return text
    return html.unescape(text).replace(" ", " ")


_EMPTY_FIELD = re.compile(r"(?:\s|</?(?:br|div) ?/?>)*", re.IGNORECASE)


def field_is_empty(text: str) -> bool:
    """True if the text holds only whitespace and empty BR or DIV tags (Anki ``field_is_empty``)."""
    return _EMPTY_FIELD.fullmatch(text) is not None


_SOUND = re.compile(r"\[sound:([^\]]+)\]")


def strip_av_tags(text: str) -> str:
    return _SOUND.sub("", text)
