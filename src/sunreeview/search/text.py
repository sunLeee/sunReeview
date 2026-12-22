"""Text helpers of the search engine: normalization, wildcards and safe regular expressions.

Python's ``re`` backtracks, so a pattern like ``(a+)+$`` can run for hours. A search comes from
a text box, so the engine does not run a pattern before ``compile_user_regex`` has read its
parse tree and refused the shapes that blow up: nested repeats, alternatives inside an
unbounded repeat, more than ``MAX_UNBOUNDED`` unbounded repeats, back references and look
around (the Rust ``regex`` crate of Anki has neither). The text a regex sees is cut at
``MAX_REGEX_TEXT`` characters (less with two open repeats), which bounds the polynomial cost
that is left. The evaluator also checks a deadline between notes.
"""

from __future__ import annotations

import re
import re._constants as _constants
import re._parser as _p
import unicodedata
from typing import Any

from sunreeview.render.textutil import strip_html
from sunreeview.search.ast import Pattern, SearchError

MAX_QUERY_CHARS = 2_000
MAX_REGEX_CHARS = 200
MAX_UNBOUNDED = 2
MAX_REPEAT_PRODUCT = 100
MAX_WILDCARDS = 8
MAX_REGEX_TEXT = 8_000
MAX_REGEX_TEXT_TWO = 1_000
MAX_WILDCARD_TEXT = 100_000

# The typeshed stub of re._constants lacks the opcode names, so the module is read as Any.
_c: Any = _constants

_BLOCK_TAGS = re.compile(r"<br\s*/?>|</?(?:div|p|li|tr|td|h[1-6])\b[^>]*>", re.IGNORECASE)


def norm(text: str) -> str:
    """NFC and lower case: the form every plain comparison uses."""
    return unicodedata.normalize("NFC", text).lower()


def strip_marks(text: str) -> str:
    """Drop combining marks (``nc:``): ``café`` becomes ``cafe``."""
    decomposed = unicodedata.normalize("NFD", text)
    return unicodedata.normalize(
        "NFC", "".join(c for c in decomposed if not unicodedata.combining(c))
    )


def field_text(html: str) -> str:
    """The text of one field for searching: tags gone, entities decoded, NFC, lower case."""
    if "<" in html:
        html = _BLOCK_TAGS.sub(" ", html)
    return norm(strip_html(html))


def _segments(pattern: Pattern) -> list[str]:
    """Split a pattern at ``*``. Each segment is a regex of literals and ``_`` (one char)."""
    segs = [""]
    for wild, text in pattern.parts:
        if not wild:
            segs[-1] += re.escape(text)
        elif text == "*":
            segs.append("")
        else:
            segs[-1] += "."
    return segs


def wildcard_regex(pattern: Pattern, *, contains: bool, flags: int = 0) -> re.Pattern[str]:
    """A regex for a wildcard pattern. Segments between ``*`` are matched leftmost and
    atomically (the glob algorithm), so there is no catastrophic backtracking."""
    if sum(1 for wild, t in pattern.parts if wild and t == "*") > MAX_WILDCARDS:
        raise SearchError(f"too many * wildcards (at most {MAX_WILDCARDS})")
    segs = _segments(pattern)
    if len(segs) == 1:
        body = segs[0]
        return re.compile(body if contains else f"(?:{body})\\Z", flags | re.DOTALL)
    first, *middle, last = segs
    body = first + "".join(f"(?>.*?{m})" for m in middle)
    if contains:
        body += f"(?>.*?{last})"
        return re.compile(body, flags | re.DOTALL)
    return re.compile(f"{body}.*{last}\\Z", flags | re.DOTALL)


def anchored_wildcard(pattern: Pattern, flags: int = 0) -> re.Pattern[str]:
    """Full-string match of a wildcard pattern (use ``.match``)."""
    return wildcard_regex(pattern, contains=False, flags=flags)


# ----- user regular expressions ---------------------------------------------------------

_REPEATS = (_c.MAX_REPEAT, _c.MIN_REPEAT)
_FORBIDDEN = {
    name: getattr(_c, name)
    for name in (
        "GROUPREF",
        "GROUPREF_EXISTS",
        "ASSERT",
        "ASSERT_NOT",
        "ATOMIC_GROUP",
        "POSSESSIVE_REPEAT",
    )  # fmt: skip
    if hasattr(_c, name)
}


def _children(op, av) -> list:
    """The sub patterns of one parse tree item."""
    if op in _REPEATS:
        return [av[2]]
    if op == _c.SUBPATTERN:
        return [av[3]]
    if op == _c.BRANCH:
        return list(av[1])
    if op == _c.GROUPREF_EXISTS:
        return [x for x in av[1:] if x is not None]
    return []


def _first_literal(seq) -> int | None:
    for op, av in seq:
        if op == _c.LITERAL:
            return av
        if op == _c.SUBPATTERN:
            return _first_literal(av[3])
        return None
    return None


class _Walk:
    def __init__(self) -> None:
        self.unbounded = 0

    def check(self, seq, *, in_unbounded: bool, repeat_mult: int, in_repeat: bool) -> None:
        for op, av in seq:
            if op in _FORBIDDEN.values():
                raise SearchError(
                    "this regex feature is not supported (back reference or look around)"
                )
            if op in _REPEATS:
                lo, hi, sub = av
                if hi != _c.MAXREPEAT and hi > MAX_REPEAT_PRODUCT * 10:
                    raise SearchError("a repeat count in the regex is too large")
                multi = hi > 1
                unbounded = hi == _c.MAXREPEAT
                if in_unbounded:
                    raise SearchError("a repeat inside an open repeat can take too long")
                if unbounded:
                    self.unbounded += 1
                    if self.unbounded > MAX_UNBOUNDED:
                        raise SearchError(
                            f"too many open repeats in the regex (at most {MAX_UNBOUNDED})"
                        )
                if multi and in_repeat and (unbounded or in_unbounded):
                    raise SearchError("nested repeats in the regex can take too long")
                mult = repeat_mult * (hi if multi and not unbounded else 1)
                if mult > MAX_REPEAT_PRODUCT:
                    raise SearchError("nested repeat counts in the regex are too large")
                self.check(
                    sub,
                    in_unbounded=in_unbounded or unbounded,
                    repeat_mult=mult,
                    in_repeat=in_repeat or multi,
                )
                continue
            if op == _c.BRANCH and in_unbounded:
                firsts = [_first_literal(branch) for branch in av[1]]
                if None in firsts or len(set(firsts)) != len(firsts):
                    raise SearchError("overlapping alternatives inside a repeat can take too long")
            for child in _children(op, av):
                self.check(
                    child,
                    in_unbounded=in_unbounded,
                    repeat_mult=repeat_mult,
                    in_repeat=in_repeat,
                )


class UserRegex:
    """A checked regex and the text length it may see (shorter when two repeats are open)."""

    __slots__ = ("limit", "rx")

    def __init__(self, rx: re.Pattern[str], limit: int) -> None:
        self.rx = rx
        self.limit = limit

    def search(self, text: str) -> bool:
        return self.rx.search(text[: self.limit]) is not None


def compile_user_regex(source: str, pos: int | None = None) -> UserRegex:
    """Compile the regex of ``re:``. Case is ignored, as in Anki. Raises ``SearchError``."""
    if len(source) > MAX_REGEX_CHARS:
        raise SearchError(f"the regex is too long (at most {MAX_REGEX_CHARS} characters)", pos)
    try:
        tree = _p.parse(source, re.IGNORECASE)
        walk = _Walk()
        walk.check(tree, in_unbounded=False, repeat_mult=1, in_repeat=False)
        limit = MAX_REGEX_TEXT if walk.unbounded < 2 else MAX_REGEX_TEXT_TWO
        return UserRegex(re.compile(source, re.IGNORECASE), limit)
    except SearchError as exc:
        raise SearchError(exc.message, pos) from None
    except (re.error, RecursionError, OverflowError, ValueError) as exc:
        raise SearchError(f"invalid regex: {exc}", pos) from None


def word_regex(pattern: Pattern, flags: int = 0) -> re.Pattern[str]:
    """``w:`` search: the text as a whole word. ``*`` is any word characters, ``_`` one."""
    body = ""
    for wild, text in pattern.parts:
        body += re.escape(text) if not wild else (r"\w*" if text == "*" else r"\w")
    return re.compile(rf"(?<!\w){body}(?!\w)", flags)
