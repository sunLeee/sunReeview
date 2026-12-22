"""Text helpers of the renderer: strip_html, entity decoding, size limits.

Ported from Anki rslib/src/text.rs (commit d0d3522). The regexes of the original can backtrack
badly on unclosed constructs, so ``strip_html`` is a linear scanner here.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable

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


_SOUND_START = "[sound:"
_TYPE_START = "[[type:"


def replace_specials(
    text: str,
    sound: Callable[[str], str] | None = None,
    type_spec: Callable[[str], str] | None = None,
) -> str:
    """Replace ``[sound:name]`` and ``[[type:spec]]`` by the callback results.

    A kind without a callback stays as text. The regex form of these two patterns rescans the
    rest of the text for each opener that never closes, which is quadratic on hostile text.
    This scan is linear: a closer that is missing after one opener is missing after all later ones.
    """
    out: list[str] = []
    n = len(text)
    copied = 0
    # Search positions per kind: a failed type opener may skip type openers up to a newline,
    # but not the sound openers in between.
    sound_from = type_from = 0
    sound_open = sound is not None
    type_open = type_spec is not None
    next_sound = next_type = next_nl = -1
    nl_open = True  # False once no newline is left in the text
    while sound_open or type_open:
        if sound_open and next_sound < sound_from:
            next_sound = text.find(_SOUND_START, sound_from)
            sound_open = next_sound >= 0
        if type_open and next_type < type_from:
            next_type = text.find(_TYPE_START, type_from)
            type_open = next_type >= 0
        if not (sound_open or type_open):
            break
        if sound_open and (not type_open or next_sound < next_type):
            at = next_sound
            start = at + len(_SOUND_START)
            end = text.find("]", start)
            if end < 0:
                sound_open = False
            elif end == start:  # the name needs one character
                sound_from = at + 1
            else:
                out.append(text[copied:at])
                out.append(sound(text[start:end]))  # type: ignore[misc]  # sound_open implies sound is set
                copied = sound_from = type_from = end + 1
        else:
            at = next_type
            start = at + len(_TYPE_START)
            if nl_open and next_nl < start:
                next_nl = text.find("\n", start)
                nl_open = next_nl >= 0
            limit = next_nl if nl_open else n  # "." of the original pattern skips newlines
            end = text.find("]]", start + 1, limit)
            if end >= 0:
                out.append(text[copied:at])
                out.append(type_spec(text[start:end]))  # type: ignore[misc]  # type_open implies it is set
                copied = sound_from = type_from = end + 2
            elif nl_open:
                type_from = next_nl + 1  # every opener before the newline fails the same way
            else:
                type_open = False
    out.append(text[copied:])
    return "".join(out)


def strip_av_tags(text: str) -> str:
    return replace_specials(text, sound=lambda _name: "")


def has_type_spec(text: str) -> bool:
    found = False

    def mark(_spec: str) -> str:
        nonlocal found
        found = True
        return ""

    replace_specials(text, type_spec=mark)
    return found
