"""The parser of the search language (a subset of Anki's).

Grammar (``AND`` binds tighter than ``OR``; two terms next to each other are an ``AND``)::

    query  = or
    or     = and { "or" and }
    and    = unary { ["and"] unary }
    unary  = ["-"] ( "(" or ")" | term )
    term   = word | "quoted text" | key ":" value

A word ends at white space or at an unescaped ``)``. ``\\`` escapes ``" * _ : ( ) - \\``.
Every error carries ``pos``, the 0-based offset of the text that is wrong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sunreeview.search import ast as a
from sunreeview.search.ast import Node, Pattern, SearchError
from sunreeview.search.text import MAX_QUERY_CHARS, compile_user_regex

_ESCAPABLE = '\\"*_:()-'
_IS_KINDS = ("new", "learn", "review", "due", "suspended", "buried")
_PROPS = ("ivl", "due", "reps", "lapses", "ease")
_PROP_RE = re.compile(r"^(ivl|due|reps|lapses|ease)(<=|>=|!=|=|<|>)(.+)$")
_MAX_DEPTH = 40
_MAX_TERMS = 500


@dataclass(frozen=True, slots=True)
class _Tok:
    kind: str  # "(", ")", "neg" (a "-" before a parenthesis), "word"
    text: str  # a word keeps its escapes
    pos: int
    quoted: bool = False
    neg: bool = False  # a leading unquoted "-" was taken off the word


def _tokenize(query: str) -> list[_Tok]:
    toks: list[_Tok] = []
    i, n = 0, len(query)
    while i < n:
        c = query[i]
        if c.isspace():
            i += 1
            continue
        if c == "(":
            toks.append(_Tok("(", "(", i))
            i += 1
            continue
        if c == ")":
            toks.append(_Tok(")", ")", i))
            i += 1
            continue
        start = i
        neg = False
        if c == "-" and query[i + 1 : i + 2] == "(":
            toks.append(_Tok("neg", "-", i))
            i += 1
            continue
        if c == "-":
            neg = True
            i += 1
        buf: list[str] = []
        quoted = False
        depth = 0  # parentheses opened inside this word (a regex like re:(a|b))
        while i < n:
            c = query[i]
            if c == "\\":
                if i + 1 >= n:
                    raise SearchError("a backslash at the end has nothing to escape", i)
                buf.append(query[i : i + 2])
                i += 2
            elif c == '"':
                quoted = True
                close = i + 1
                while close < n and query[close] != '"':
                    close += 2 if query[close] == "\\" else 1
                if close >= n:
                    raise SearchError("missing closing quote", i)
                buf.append(query[i + 1 : close])
                i = close + 1
            elif c.isspace() or (c == ")" and depth == 0):
                break
            else:
                depth += (c == "(") - (c == ")")
                buf.append(c)
                i += 1
        toks.append(_Tok("word", "".join(buf), start, quoted, neg))
    return toks


def _pattern(raw: str, pos: int, *, escapes_only: bool = False) -> Pattern:
    """Resolve escapes. ``*`` and ``_`` are wildcards unless escaped."""
    parts: list[tuple[bool, str]] = []
    lit: list[str] = []
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == "\\":
            nxt = raw[i + 1] if i + 1 < len(raw) else ""
            if nxt not in _ESCAPABLE or not nxt:
                raise SearchError(f"unknown escape sequence '\\{nxt}'", pos + i)
            lit.append(nxt)
            i += 2
            continue
        if c in "*_" and not escapes_only:
            if lit:
                parts.append((False, "".join(lit)))
                lit = []
            parts.append((True, c))
        else:
            lit.append(c)
        i += 1
    if lit:
        parts.append((False, "".join(lit)))
    return Pattern(tuple(parts))


def _unescape(raw: str, pos: int) -> str:
    return _pattern(raw, pos, escapes_only=True).literal


def _split_key(raw: str) -> tuple[str, str] | None:
    """Split at the first unescaped ``:``. ``None`` when there is none."""
    i = 0
    while i < len(raw):
        if raw[i] == "\\":
            i += 2
            continue
        if raw[i] == ":":
            return raw[:i], raw[i + 1 :]
        i += 1
    return None


def _int(text: str, what: str, pos: int, *, lo: int = 0, hi: int | None = None) -> int:
    if not re.fullmatch(r"[0-9]{1,9}", text):
        raise SearchError(f"{what} needs a whole number", pos)
    value = int(text)
    if value < lo or (hi is not None and value > hi):
        limit = f"{lo} to {hi}" if hi is not None else f"{lo} or more"
        raise SearchError(f"{what} must be {limit}", pos)
    return value


class _Parser:
    def __init__(self, query: str) -> None:
        self.toks = _tokenize(query)
        self.i = 0
        self.terms = 0

    def peek(self) -> _Tok | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def _is_kw(self, tok: _Tok | None, word: str) -> bool:
        return (
            tok is not None and tok.kind == "word" and not tok.quoted and not tok.neg
            and tok.text.lower() == word
        )  # fmt: skip

    def parse(self) -> Node:
        if not self.toks:
            return a.All()
        node = self.or_(0)
        tok = self.peek()
        if tok is not None:
            raise SearchError("unmatched closing parenthesis", tok.pos)
        return node

    def or_(self, depth: int) -> Node:
        items = [self.and_(depth)]
        while self._is_kw(self.peek(), "or"):
            kw = self.toks[self.i]
            self.i += 1
            if self.peek() is None or self.peek().kind == ")":  # type: ignore[union-attr]
                raise SearchError("'or' needs a term after it", kw.pos)
            items.append(self.and_(depth))
        return items[0] if len(items) == 1 else a.Or(tuple(items))

    def and_(self, depth: int) -> Node:
        items: list[Node] = []
        while True:
            tok = self.peek()
            if tok is None or tok.kind == ")" or self._is_kw(tok, "or"):
                break
            if self._is_kw(tok, "and"):
                self.i += 1
                nxt = self.peek()
                if nxt is None or nxt.kind == ")" or self._is_kw(nxt, "or") or not items:
                    raise SearchError("'and' needs a term on each side", tok.pos)
                continue
            items.append(self.unary(depth))
        if not items:
            tok = self.peek()
            raise SearchError("a term is missing", tok.pos if tok else len(self.toks))
        return items[0] if len(items) == 1 else a.And(tuple(items))

    def unary(self, depth: int) -> Node:
        tok = self.toks[self.i]
        if tok.kind == "neg":
            self.i += 1
            return a.Not(self.unary(depth))
        if tok.kind == "(":
            if depth >= _MAX_DEPTH:
                raise SearchError("parentheses are nested too deeply", tok.pos)
            self.i += 1
            if self.peek() is not None and self.peek().kind == ")":  # type: ignore[union-attr]
                raise SearchError("empty parentheses", tok.pos)
            inner = self.or_(depth + 1)
            close = self.peek()
            if close is None:
                raise SearchError("missing closing parenthesis", tok.pos)
            self.i += 1
            return inner
        self.i += 1
        self.terms += 1
        if self.terms > _MAX_TERMS:
            raise SearchError("too many terms", tok.pos)
        node = self.term(tok)
        return a.Not(node) if tok.neg else node

    def term(self, tok: _Tok) -> Node:
        text, pos = tok.text, tok.pos + (1 if tok.neg else 0)
        if tok.neg and not text and not tok.quoted:
            raise SearchError("'-' needs a term after it", tok.pos)
        nc = False
        split = _split_key(text)
        if split is not None and split[0].lower() == "nc":
            nc, text = True, split[1]
            split = _split_key(text)
            pos += 3
        if split is None:
            return a.Text(_pattern(text, pos), nc=nc)
        key, value = split
        vpos = pos + len(key) + 1
        return self.keyed(key, value, pos, vpos, nc)

    def keyed(self, key: str, value: str, pos: int, vpos: int, nc: bool) -> Node:
        k = key.lower()
        if k == "deck":
            return a.Deck(_pattern(value, vpos))
        if k == "tag":
            if value.lower() == "none":
                return a.Tag(None)
            return a.Tag(_pattern(value, vpos))
        if k == "note":
            return a.NoteType(_pattern(value, vpos))
        if k == "card":
            if re.fullmatch(r"[0-9]+", value):
                number = _int(value, "card:", vpos, lo=1)
                return a.Card(number, None)
            return a.Card(None, _pattern(value, vpos))
        if k == "is":
            kind = value.lower()
            if kind not in _IS_KINDS:
                raise SearchError(f"is: knows {', '.join(_IS_KINDS)}", vpos)
            return a.Is(kind)
        if k == "flag":
            return a.Flag(_int(value, "flag:", vpos, lo=0, hi=7))
        if k == "added":
            return a.Added(max(1, _int(value, "added:", vpos)))
        if k == "rated":
            days, _, rating = value.partition(":")
            n = max(1, _int(days, "rated:", vpos))
            r = None
            if rating:
                r = _int(rating, "rated: rating", vpos + len(days) + 1, lo=1, hi=4)
            elif ":" in value:
                raise SearchError("rated: rating is empty", vpos + len(days) + 1)
            return a.Rated(min(n, 365), r)
        if k == "prop":
            m = _PROP_RE.match(value)
            if m is None:
                raise SearchError(
                    "prop: needs ivl, due, reps, lapses or ease, an operator and a number", vpos
                )
            name, op, num = m.groups()
            try:
                number = float(num)
            except ValueError:
                raise SearchError(
                    "prop: the value is not a number", vpos + len(name) + len(op)
                ) from None
            if name in ("ivl", "reps", "lapses") and (number < 0 or number != int(number)):
                raise SearchError(f"prop:{name} needs a whole number", vpos + len(name) + len(op))
            if name == "due" and number != int(number):
                raise SearchError(
                    "prop:due needs a whole number of days", vpos + len(name) + len(op)
                )
            return a.Prop(name, op, number)
        if k == "dupe":
            ntype, comma, text = value.partition(",")
            if not comma or not ntype:
                raise SearchError("dupe: needs a notetype and a text, like dupe:Basic,hello", vpos)
            return a.Dupe(_unescape(ntype, vpos), _unescape(text, vpos + len(ntype) + 1))
        if k == "re":
            return self.regex(value, vpos)
        if k == "w":
            return a.Text(_pattern(value, vpos), nc=nc, word=True)
        # a field search: name:value, name:re:regex
        name_pat = _pattern(key, pos)
        sub = _split_key(value)
        if sub is not None and sub[0].lower() == "re":
            regex = self.regex(sub[1], vpos + len(sub[0]) + 1)
            return a.Field(name_pat, None, regex.regex)
        return a.Field(name_pat, _pattern(value, vpos), nc=nc)

    @staticmethod
    def regex(raw: str, pos: int) -> a.Regex:
        source = raw.replace('\\"', '"')
        compile_user_regex(source, pos)  # reject a bad or dangerous regex at parse time
        return a.Regex(source, pos)


def parse(query: str) -> Node:
    """Parse a search expression. Raises ``SearchError`` with a ``pos`` on bad input."""
    if len(query) > MAX_QUERY_CHARS:
        raise SearchError(
            f"the search is too long (at most {MAX_QUERY_CHARS} characters)", MAX_QUERY_CHARS
        )
    return _Parser(query).parse()
