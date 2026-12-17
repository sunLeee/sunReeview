"""Run a parsed search over the notes of the deck folder and the card states of the cache.

``SearchEngine`` keeps one small document per note (field texts, tags, created time) and
rebuilds a document when the note object or its notetype object changed, so a note edit (the
deck store replaces the object) shows in the next search with no explicit call. Card state
(``cards`` table of the cache) is read per search, and only when the query or the sort needs it.

A card term (``is:``, ``flag:``, ``card:``, ``prop:``, ``rated:``) is tested on one card at a
time. A note matches when one of its cards makes the whole expression true, as in Anki.
"""

from __future__ import annotations

import datetime as dt
import json
import random
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from sunreeview.app.deckstore import DECK_SEP, CardInfo, DeckInfo, NoteEntry
from sunreeview.render.textutil import strip_html
from sunreeview.render.types import Notetype
from sunreeview.search import ast as a
from sunreeview.search.ast import Node, Pattern, SearchError
from sunreeview.search.parser import parse
from sunreeview.search.text import (
    MAX_WILDCARD_TEXT,
    anchored_wildcard,
    compile_user_regex,
    field_text,
    norm,
    strip_marks,
    wildcard_regex,
    word_regex,
)

DEFAULT_TIME_LIMIT = 3.0
LEARN_AHEAD_SECS = 1200
SORTS = ("field", "created", "due", "ivl", "random")
_DAY = 86_400
_CHECK_EVERY = 64
_OPS: dict[str, Callable[[float, float], bool]] = {
    "=": lambda x, y: x == y,
    "!=": lambda x, y: x != y,
    "<": lambda x, y: x < y,
    "<=": lambda x, y: x <= y,
    ">": lambda x, y: x > y,
    ">=": lambda x, y: x >= y,
}


@dataclass(frozen=True, slots=True)
class Clock:
    """``now`` (epoch seconds), the learner's ``today`` and when the next day starts."""

    now: int
    today: dt.date
    next_day_at: int


class SearchSource(Protocol):
    """What the engine reads. ``sunreeview.web.search_api.LocalSource`` backs it with the app."""

    def notes(self) -> Mapping[str, NoteEntry]: ...

    def notetypes(self) -> Mapping[str, Notetype]: ...

    def decks(self) -> Mapping[str, DeckInfo]: ...

    def card_infos(self) -> Mapping[str, CardInfo]: ...

    def card_rows(self) -> Mapping[str, tuple[Any, ...]]:
        """``card_key`` to ``(sched_json | None, susp, bury_day, flag, reps, lapses)``."""
        ...

    def tag_overlay(self) -> Mapping[str, Mapping[str, bool]]:
        """``note_id`` to ``{tag: on}`` changes made by the learner (the ``marked`` tag)."""
        ...

    def rated_cards(self, since_ms: int, rating: int | None) -> set[str]:
        """Keys of the cards answered at or after ``since_ms`` (with ``rating`` when given)."""
        ...

    def clock(self) -> Clock: ...

    def created(self, note_id: str, entry: NoteEntry) -> float:
        """Epoch seconds the note was made. The default source uses the note file's mtime."""
        ...


@dataclass(frozen=True, slots=True)
class SearchScope:
    """Limits a search to one deck (and its sub decks unless ``children`` is false)."""

    deck_id: str | None = None
    children: bool = True


@dataclass(frozen=True, slots=True)
class Hit:
    """One matching note with the keys the caller may sort by."""

    note_id: str
    sort_text: str
    pos: int
    due: tuple[int, int]  # (0, epoch) scheduled, (1, position) new, (2, 0) no cards
    ivl: int


@dataclass(frozen=True, slots=True)
class Page:
    total: int
    note_ids: list[str]


class _Doc:
    __slots__ = (
        "created", "deck_id", "first", "ncall", "note_id", "ntid", "pos", "raw", "sort_text",
        "tags", "text_all", "texts",
    )  # fmt: skip

    note_id: str
    ntid: str
    deck_id: str
    pos: int
    created: float
    raw: tuple[str, ...]
    texts: tuple[str, ...]
    text_all: str
    sort_text: str
    tags: tuple[str, ...]
    first: str
    ncall: str | None


class _Card:
    __slots__ = ("buried", "due", "fac", "flag", "ivl", "key", "lapses", "ord", "qu", "reps",
                 "susp", "ty")  # fmt: skip

    def eq(self) -> int:
        """The queue as Anki sees it: -1 suspended, -2 buried, else the scheduling queue."""
        return -1 if self.susp else -2 if self.buried else self.qu


@lru_cache(maxsize=1 << 16)
def _parse_sched(sched: str) -> tuple[int, int, Any, int, int]:
    after = json.loads(sched)
    qu, due = after["qu"], after["due"]
    if qu in (2, 3) and isinstance(due, str):
        due = dt.date.fromisoformat(due).toordinal()
    return after["ty"], qu, due, after["ivl"], after["fac"]


def _tags_of(entry: NoteEntry) -> tuple[str, ...]:
    return tuple(norm(t) for t in entry.note.tags)


def _build_doc(note_id: str, entry: NoteEntry, nt: Notetype, created: float) -> _Doc:
    by_id = entry.note.fields
    raws = tuple(by_id.get(f.field_id, "") if f.field_id else "" for f in nt.fields)
    texts = tuple(field_text(r) for r in raws)
    d = _Doc()
    d.note_id, d.ntid, d.deck_id = note_id, nt.id_key, entry.deck_id
    d.pos = entry.note.pos
    d.created = created
    d.raw, d.texts = raws, texts
    d.text_all = "\x1f".join(texts)
    sort_idx = 0
    if nt.sort_field is not None and nt.sort_field in nt.field_names:
        sort_idx = nt.field_names.index(nt.sort_field)
    d.sort_text = texts[sort_idx] if texts else ""
    d.tags = _tags_of(entry)
    d.first = norm_case(strip_html(raws[0])) if raws else ""
    d.ncall = None
    return d


def norm_case(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _lit(p: Pattern, *, nc: bool = False) -> str:
    text = norm(p.literal)
    return strip_marks(text) if nc else text


def _regex_for(p: Pattern, *, contains: bool, nc: bool = False) -> re.Pattern[str]:
    """Wildcard pattern as a regex over lower case text (``nc`` also drops marks)."""
    parts = tuple((w, t if w else (strip_marks(norm(t)) if nc else norm(t))) for w, t in p.parts)
    return (
        wildcard_regex(Pattern(parts), contains=contains)
        if contains
        else anchored_wildcard(Pattern(parts))
    )


class _Query:
    """One search: the compile step turns the tree into a function of a note and a card."""

    def __init__(self, engine: SearchEngine, src: SearchSource, clock: Clock, deadline: float):
        self.engine = engine
        self.src = src
        self.clock = clock
        self.deadline = deadline
        self.notetypes = src.notetypes()
        self.decks = src.decks()
        self.overlay = src.tag_overlay()
        self.docs: list[_Doc] = []  # the candidates, for the regex pre-pass
        self._tag_cache: dict[tuple[int, str], bool] = {}

    # ----- compile ----------------------------------------------------------------

    def compile(self, node: Node) -> Callable[[_Doc, _Card | None], bool]:
        if isinstance(node, a.All):
            return lambda d, c: True
        if isinstance(node, a.And):
            fns = [self.compile(n) for n in node.items]
            fns.sort(key=lambda f: getattr(f, "cost", 1))
            return lambda d, c: all(f(d, c) for f in fns)
        if isinstance(node, a.Or):
            fns = [self.compile(n) for n in node.items]
            return lambda d, c: any(f(d, c) for f in fns)
        if isinstance(node, a.Not):
            inner = self.compile(node.item)
            return lambda d, c: not inner(d, c)
        method = getattr(self, "_c_" + type(node).__name__.lower())
        return method(node)

    def _c_text(self, n: a.Text) -> Callable[[_Doc, _Card | None], bool]:
        p = n.pattern
        if n.word:
            rx = word_regex(Pattern(tuple((w, t if w else norm(t)) for w, t in p.parts)))
            return lambda d, c: rx.search(d.text_all[:MAX_WILDCARD_TEXT]) is not None
        if p.has_wildcard:
            rx = _regex_for(p, contains=True, nc=n.nc)
            if n.nc:
                return lambda d, c: rx.search(self._nc_all(d)[:MAX_WILDCARD_TEXT]) is not None
            return lambda d, c: rx.search(d.text_all[:MAX_WILDCARD_TEXT]) is not None
        lit = _lit(p, nc=n.nc)
        if n.nc:
            return lambda d, c: lit in self._nc_all(d)
        return lambda d, c: lit in d.text_all

    @staticmethod
    def _nc_all(d: _Doc) -> str:
        if d.ncall is None:
            d.ncall = strip_marks(d.text_all)
        return d.ncall

    def _field_indexes(self, name: Pattern) -> dict[str, tuple[int, ...]]:
        rx = _regex_for(name, contains=False) if name.has_wildcard else None
        want = _lit(name)
        out: dict[str, tuple[int, ...]] = {}
        for ntid, nt in self.notetypes.items():
            idx = []
            for i, f in enumerate(nt.fields):
                low = norm(f.name)
                if rx.match(low) if rx is not None else low == want:
                    idx.append(i)
            out[ntid] = tuple(idx)
        return out

    def _c_field(self, n: a.Field) -> Callable[[_Doc, _Card | None], bool]:
        idx = self._field_indexes(n.name)
        if n.regex is not None:
            ur = compile_user_regex(n.regex)
            return lambda d, c: any(ur.search(d.raw[i]) for i in idx.get(d.ntid, ()))
        assert n.value is not None
        p = n.value
        if p.has_wildcard:
            rx = _regex_for(p, contains=False, nc=n.nc)

            def fn(d: _Doc, c: _Card | None) -> bool:
                for i in idx.get(d.ntid, ()):
                    t = strip_marks(d.texts[i]) if n.nc else d.texts[i]
                    if rx.match(t[:MAX_WILDCARD_TEXT]):
                        return True
                return False

            return fn
        lit = _lit(p, nc=n.nc)
        if n.nc:
            return lambda d, c: any(strip_marks(d.texts[i]) == lit for i in idx.get(d.ntid, ()))
        return lambda d, c: any(d.texts[i] == lit for i in idx.get(d.ntid, ()))

    def _c_regex(self, n: a.Regex) -> Callable[[_Doc, _Card | None], bool]:
        ur = compile_user_regex(n.regex, n.pos)
        return lambda d, c: ur.search("\x1f".join(d.raw))

    def _deck_ids(self, p: Pattern) -> set[str]:
        rx = _regex_for(p, contains=False) if p.has_wildcard else None
        want = _lit(p)
        out = set()
        for info in self.decks.values():
            low = tuple(norm(x) for x in info.path)
            for k in range(1, len(low) + 1):
                name = DECK_SEP.join(low[:k])
                if (rx.match(name) is not None) if rx is not None else name == want:
                    out.add(info.deck_id)
                    break
        return out

    def _c_deck(self, n: a.Deck) -> Callable[[_Doc, _Card | None], bool]:
        ids = self._deck_ids(n.pattern)
        return lambda d, c: d.deck_id in ids

    def _tags_for(self, d: _Doc) -> tuple[str, ...]:
        ov = self.overlay.get(d.note_id)
        if not ov:
            return d.tags
        low = {norm(k): v for k, v in ov.items()}
        keep = [t for t in d.tags if low.get(t, True)]
        keep += [t for t, on in low.items() if on and t not in d.tags]
        return tuple(keep)

    def _c_tag(self, n: a.Tag) -> Callable[[_Doc, _Card | None], bool]:
        p = n.pattern
        if p is None:
            return lambda d, c: not self._tags_for(d)
        if not p.parts == () and all(w and t == "*" for w, t in p.parts):
            return lambda d, c: True  # Anki: tag:* is every note
        rx = _regex_for(p, contains=False) if p.has_wildcard else None
        want = _lit(p)

        def tag_ok(tag: str) -> bool:
            parts = tag.split("::")
            for k in range(1, len(parts) + 1):
                name = "::".join(parts[:k])
                if (rx.match(name) is not None) if rx is not None else name == want:
                    return True
            return False

        return lambda d, c: any(tag_ok(t) for t in self._tags_for(d))

    def _c_notetype(self, n: a.NoteType) -> Callable[[_Doc, _Card | None], bool]:
        rx = _regex_for(n.pattern, contains=False) if n.pattern.has_wildcard else None
        want = _lit(n.pattern)
        ids = {
            k
            for k, nt in self.notetypes.items()
            if k == n.pattern.literal
            or ((rx.match(norm(nt.name)) is not None) if rx else norm(nt.name) == want)
        }
        return lambda d, c: d.ntid in ids

    def _c_dupe(self, n: a.Dupe) -> Callable[[_Doc, _Card | None], bool]:
        want_nt = norm(n.notetype)
        ids = {k for k, nt in self.notetypes.items() if k == n.notetype or norm(nt.name) == want_nt}
        text = norm_case(strip_html(n.text))
        return lambda d, c: d.ntid in ids and d.first == text

    def _c_added(self, n: a.Added) -> Callable[[_Doc, _Card | None], bool]:
        cutoff = self.clock.next_day_at - _DAY * n.days
        return lambda d, c: d.created > cutoff

    # ----- card terms ---------------------------------------------------------------

    def _c_card(self, n: a.Card) -> Callable[[_Doc, _Card | None], bool]:
        if n.number is not None:
            number = n.number
            return lambda d, c: c is not None and c.ord + 1 == number
        assert n.pattern is not None
        rx = _regex_for(n.pattern, contains=False) if n.pattern.has_wildcard else None
        want = _lit(n.pattern)

        def fn(d: _Doc, c: _Card | None) -> bool:
            nt = self.notetypes[d.ntid]
            if c is None or not nt.templates:
                return False
            tmpl = nt.templates[0 if nt.kind == "cloze" else min(c.ord, len(nt.templates) - 1)]
            name = norm(tmpl.name)
            return (rx.match(name) is not None) if rx else name == want

        return fn

    def _c_is(self, n: a.Is) -> Callable[[_Doc, _Card | None], bool]:
        today = self.clock.today.toordinal()
        cutoff = self.clock.now + LEARN_AHEAD_SECS
        kind = n.kind

        def fn(d: _Doc, c: _Card | None) -> bool:
            if c is None:
                return False
            if kind == "new":
                return c.ty == 0
            if kind == "learn":
                return c.ty in (1, 3)
            if kind == "review":
                return c.ty in (2, 3)
            if kind == "suspended":
                return c.susp
            if kind == "buried":
                return c.buried and not c.susp
            q = c.eq()  # due
            return (q in (2, 3) and c.due <= today) or (q == 1 and c.due <= cutoff)

        return fn

    def _c_flag(self, n: a.Flag) -> Callable[[_Doc, _Card | None], bool]:
        return lambda d, c: c is not None and c.flag == n.number

    def _c_rated(self, n: a.Rated) -> Callable[[_Doc, _Card | None], bool]:
        since = (self.clock.next_day_at - _DAY * n.days) * 1000
        keys = self.src.rated_cards(since, n.rating)
        return lambda d, c: c is not None and c.key in keys

    def _c_prop(self, n: a.Prop) -> Callable[[_Doc, _Card | None], bool]:
        op = _OPS[n.op]
        value = n.value
        today = self.clock.today.toordinal()
        day_end = self.clock.next_day_at
        if n.name in ("ivl", "reps", "lapses"):
            attr = n.name
            return lambda d, c: c is not None and op(getattr(c, attr), value)
        if n.name == "ease":
            want = int(value * 1000)
            return lambda d, c: c is not None and op(c.fac, want)

        def due(d: _Doc, c: _Card | None) -> bool:
            if c is None:
                return False
            q = c.eq()
            if q in (2, 3):
                return op(c.due - today, value)
            if q == 1:
                return op(int((c.due - day_end) / _DAY), value)
            return False

        return due

    def check_time(self) -> None:
        if time.monotonic() > self.deadline:
            raise SearchError("the search took too long")


class SearchEngine:
    """Search notes. Thread safe: one search runs at a time."""

    def __init__(self, source: SearchSource, *, time_limit: float = DEFAULT_TIME_LIMIT) -> None:
        self._src = source
        self._time_limit = time_limit
        self._lock = threading.Lock()
        self._docs: dict[str, tuple[object, object, _Doc]] = {}
        self._by_note: tuple[int, int, dict[str, list[CardInfo]]] | None = None

    # ----- documents ----------------------------------------------------------------

    def _refresh(self) -> list[_Doc]:
        notes = self._src.notes()
        nts = self._src.notetypes()
        if len(self._docs) != len(notes) or not notes.keys() >= self._docs.keys():
            self._docs = {k: v for k, v in self._docs.items() if k in notes}
        out = []
        for nid, entry in notes.items():
            nt = nts.get(entry.note.notetype)
            if nt is None:
                continue
            hit = self._docs.get(nid)
            if hit is None or hit[0] is not entry.note or hit[1] is not nt:
                doc = _build_doc(nid, entry, nt, self._src.created(nid, entry))
                self._docs[nid] = (entry.note, nt, doc)
            else:
                doc = hit[2]
                doc.deck_id = entry.deck_id
            out.append(doc)
        return out

    def _cards(self, clock: Clock) -> dict[str, list[_Card]]:
        infos = self._src.card_infos()
        rows = self._src.card_rows()
        notes = self._src.notes()
        today = clock.today.isoformat()
        out: dict[str, list[_Card]] = {}
        for key, info in infos.items():
            c = _Card()
            c.key, c.ord = key, info.ord
            row = rows.get(key)
            if row is not None and row[0]:
                c.ty, c.qu, c.due, c.ivl, c.fac = _parse_sched(row[0])
                _, susp, bury_day, flag, reps, lapses = row
            else:
                entry = notes.get(info.note_id)
                c.ty, c.qu, c.due, c.ivl, c.fac = 0, 0, entry.note.pos if entry else 0, 0, 0
                susp, bury_day, flag, reps, lapses = row[1:] if row else (0, None, 0, 0, 0)
            c.susp = bool(susp)
            c.buried = bury_day == today
            c.flag = flag or 0
            c.reps, c.lapses = reps or 0, lapses or 0
            out.setdefault(info.note_id, []).append(c)
        return out

    # ----- search -------------------------------------------------------------------

    def search(
        self,
        q: str,
        scope: SearchScope | None = None,
        *,
        want_due: bool = False,
    ) -> list[Hit]:
        """Every note that matches, in no particular order, with its sort keys.

        Raises ``SearchError`` (code ``E_SEARCH``, with ``pos``) for a bad expression or a
        search that runs over its time limit. ``want_due`` fills ``Hit.due`` and ``Hit.ivl``
        (reads the card states even when the expression has no card term).
        """
        node = parse(q)
        with self._lock:
            deadline = time.monotonic() + self._time_limit
            clock = self._src.clock()
            query = _Query(self, self._src, clock, deadline)
            pred = query.compile(node)
            docs = self._refresh()
            if scope is not None and scope.deck_id is not None:
                keep = self._scope_decks(scope)
                docs = [d for d in docs if d.deck_id in keep]
            card_terms = a.needs_cards(node)
            cards = self._cards(clock) if (card_terms or want_due) else {}
            hits: list[Hit] = []
            every = 1 if a.has_regex(node) else _CHECK_EVERY
            for i, d in enumerate(docs):
                if i % every == 0:
                    query.check_time()
                mine = cards.get(d.note_id, ()) if cards else ()
                if card_terms:
                    ok = any(pred(d, c) for c in mine)
                else:
                    ok = pred(d, None)
                if ok:
                    hits.append(
                        self._hit(d, mine)
                        if want_due
                        else Hit(d.note_id, d.sort_text, d.pos, (2, 0), 0)
                    )
            return hits

    def _scope_decks(self, scope: SearchScope) -> set[str]:
        decks = self._src.decks()
        root = decks.get(scope.deck_id or "")
        if root is None:
            return set()
        if not scope.children:
            return {root.deck_id}
        n = len(root.path)
        return {d.deck_id for d in decks.values() if d.path[:n] == root.path}

    @staticmethod
    def _hit(d: _Doc, cards: list[_Card] | tuple[()]) -> Hit:
        if not cards:
            return Hit(d.note_id, d.sort_text, d.pos, (2, 0), 0)
        sched = []
        for c in cards:
            if c.ty == 0:
                continue
            if c.qu in (2, 3) and isinstance(c.due, int):
                sched.append(dt.date.fromordinal(c.due))
            elif isinstance(c.due, int):
                sched.append(c.due)
        epoch = []
        for v in sched:
            epoch.append(
                int(dt.datetime(v.year, v.month, v.day, tzinfo=dt.UTC).timestamp())
                if isinstance(v, dt.date)
                else v
            )
        due = (0, min(epoch)) if epoch else (1, d.pos)
        return Hit(d.note_id, d.sort_text, d.pos, due, max(c.ivl for c in cards))

    def query(
        self,
        q: str,
        scope: SearchScope | None = None,
        *,
        sort: str = "created",
        desc: bool = False,
        limit: int | None = 50,
        offset: int = 0,
        seed: int | None = None,
    ) -> Page:
        """Search, sort and cut one page. ``sort`` is one of ``SORTS``."""
        if sort not in SORTS:
            raise SearchError(f"unknown sort {sort!r}")
        hits = self.search(q, scope, want_due=sort in ("due", "ivl"))
        ordered = sort_hits(hits, sort, desc=desc, seed=seed)
        end = None if limit is None else offset + limit
        return Page(len(ordered), [h.note_id for h in ordered[offset:end]])


def sort_hits(
    hits: list[Hit], sort: str, *, desc: bool = False, seed: int | None = None
) -> list[Hit]:
    """Order hits by ``field`` (sort field text), ``created`` (insert order), ``due``,
    ``ivl`` or ``random`` (``seed`` makes it repeatable). Ties break by note id."""
    if sort == "random":
        out = sorted(hits, key=lambda h: h.note_id)
        random.Random(seed).shuffle(out)
        return out
    keys: dict[str, Callable[[Hit], Any]] = {
        "field": lambda h: (h.sort_text, h.note_id),
        "created": lambda h: (h.pos, h.note_id),
        "due": lambda h: (h.due, h.note_id),
        "ivl": lambda h: (h.ivl, h.note_id),
    }
    return sorted(hits, key=keys[sort], reverse=desc)
