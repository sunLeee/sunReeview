"""The glue between the search engine and the web layer.

``notes_api`` calls ``search_notes`` from its ``list_notes`` and turns a ``SearchError`` into
the answer ``search_error_response`` makes (422 ``{"code": "E_SEARCH", "message", "pos"}``).
``LocalSource`` feeds the engine from a ``LocalBackend``: notes from the deck store and card
states from the cache. It reads the cache through its own short connection, because a web
worker thread must not share the backend's connection.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from typing import TYPE_CHECKING, Any

from starlette.responses import JSONResponse

from sunreeview.app.deckstore import CardInfo, DeckInfo, NoteEntry
from sunreeview.render.types import Notetype
from sunreeview.sched import daycount
from sunreeview.search import SearchEngine, SearchError, SearchScope
from sunreeview.search.evaluator import SORTS, Clock, Page

if TYPE_CHECKING:
    from sunreeview.app.local_backend import LocalBackend

LIMIT_DEFAULT = 50
LIMIT_MAX = 500


class LocalSource:
    """``SearchSource`` on a ``LocalBackend``."""

    def __init__(self, backend: LocalBackend) -> None:
        self._b = backend

    def notes(self) -> Mapping[str, NoteEntry]:
        return self._b.store.notes

    def notetypes(self) -> Mapping[str, Notetype]:
        return self._b.store.notetypes

    def decks(self) -> Mapping[str, DeckInfo]:
        return self._b.store.decks

    def card_infos(self) -> Mapping[str, CardInfo]:
        return self._b._cards

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{self._b.layout.cache_path}?mode=ro", uri=True)

    def card_rows(self) -> dict[str, tuple[Any, ...]]:
        with closing(self._connect()) as conn:
            return {
                key: (sched, susp, bury_day, flag, reps, lapses)
                for key, sched, susp, bury_day, flag, reps, lapses in conn.execute(
                    "SELECT card_key, sched, susp, bury_day, flag, reps, lapses FROM cards"
                )
            }

    def tag_overlay(self) -> dict[str, dict[str, bool]]:
        out: dict[str, dict[str, bool]] = {}
        with closing(self._connect()) as conn:
            for note, name, on in conn.execute('SELECT note, name, "on" FROM tags'):
                out.setdefault(note, {})[name] = bool(on)
        return out

    def rated_cards(self, since_ms: int, rating: int | None) -> set[str]:
        keys: set[str] = set()
        with closing(self._connect()) as conn:
            cancelled = list(conn.execute("SELECT device, lo, hi FROM cancel"))
            for device, seq, body in conn.execute(
                "SELECT device, seq, body FROM events WHERE k = 'rev' AND ts >= ?", (since_ms,)
            ):
                obj = json.loads(body)
                if rating is not None and obj.get("rating") != rating:
                    continue
                if any(d == device and lo <= seq <= hi for d, lo, hi in cancelled):
                    continue
                keys.add(obj["card"])
        return keys

    def clock(self) -> Clock:
        b = self._b
        now = int(b._now())
        with closing(self._connect()) as conn:
            values = {
                (key, scope): json.loads(val)
                for key, scope, val in conn.execute("SELECT key, scope, val FROM cfg")
            }
        cfg = b._sched_cfg(values, b._offset_minutes(now), None)
        today = daycount.learner_today(now, cfg)
        return Clock(now, today, cfg.next_day_start_epoch(today))

    def created(self, note_id: str, entry: NoteEntry) -> float:
        created = getattr(self._b, "_created_epoch", None)  # notes lane: notemeta.json first
        if created is not None:
            return float(created(entry))
        try:
            return (self._b.store.repo.root / entry.rel).stat().st_mtime
        except OSError:
            return 0.0


def engine_for(backend: LocalBackend, *, time_limit: float = 3.0) -> SearchEngine:
    """A search engine over a ``LocalBackend``. Keep it: it caches a document per note."""
    return SearchEngine(LocalSource(backend), time_limit=time_limit)


def search_error_response(exc: SearchError) -> JSONResponse:
    """422 with ``{"code": "E_SEARCH", "message", "pos"}``."""
    return JSONResponse({"code": exc.code, "message": exc.message, "pos": exc.pos}, status_code=422)


def search_notes(
    engine: SearchEngine,
    q: str = "",
    *,
    deck: str | None = None,
    sort: str = "created",
    direction: str = "asc",
    limit: int | str | None = None,
    offset: int | str = 0,
    seed: int | None = None,
) -> Page:
    """The search part of ``GET /api/notes``: ``total`` and one page of note ids.

    A bad ``sort``, ``dir``, ``limit`` or ``offset`` raises ``ValueError`` with a message (the
    caller answers 422); a bad expression raises ``SearchError``.
    """
    if sort not in SORTS:
        raise ValueError(f"sort must be one of {', '.join(SORTS)}")
    if direction not in ("asc", "desc"):
        raise ValueError("dir must be asc or desc")
    try:
        lim = LIMIT_DEFAULT if limit in (None, "") else int(limit)  # type: ignore[arg-type]
        off = int(offset or 0)
    except (TypeError, ValueError):
        raise ValueError("limit and offset must be whole numbers") from None
    if not 1 <= lim <= LIMIT_MAX or off < 0:
        raise ValueError(f"limit must be 1 to {LIMIT_MAX} and offset 0 or more")
    scope = SearchScope(deck) if deck else None
    return engine.query(
        q, scope, sort=sort, desc=direction == "desc", limit=lim, offset=off, seed=seed
    )


__all__ = ["LocalSource", "engine_for", "search_error_response", "search_notes"]
