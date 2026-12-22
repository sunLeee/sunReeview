"""Statistics of ``sunreeview serve --demo``: a fake study record that is the same on every run.

The record is written as real event lines (``rev`` and ``ovr``) by a tiny toy scheduler, and
the real cache code folds it into an in-memory SQLite copy. The statistics then come from the
same pure functions the app uses, so every chart of the stats page is filled and checked
against the real tables. The event files live in a temporary folder that is removed at once.

The record is NOT the study session of the demo backend: answers given in the demo study
screen do not show up here. The toy scheduler is not SM-2: it only makes plausible intervals.
Weekdays are busier than weekends, three days are skipped (so the streak is cut) and the
last day is a half day.
"""

from __future__ import annotations

import random
import shutil
import sqlite3
import tempfile
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

from sunreeview import events as ev
from sunreeview.ids import card_key
from sunreeview.stats.learner import learner_stats, local_today
from sunreeview.store import cache as ca
from sunreeview.store import eventlog, rebuild
from sunreeview.web.backend import DeckSummary, NotFoundError

DEVICE = "d-demostatsaaa"
HISTORY_DAYS = 75
SKIPPED_DAYS_AGO = (9, 31, 58)  # days without any answer
WEEKDAY_LOAD = (1.0, 1.0, 1.0, 1.0, 0.9, 0.7, 0.45)  # Monday first
CARDS_PER_DECK = 200
NEVER_STUDIED_PER_DECK = 25  # cards that stay new
NEW_PER_DAY = 4
REVIEW_CAP = 40
BASE32 = "abcdefghijklmnopqrstuvwxyz234567"


@dataclass(slots=True)
class _Card:
    key: str
    deck: str
    ty: int = 0  # 0 new, 2 review
    ivl: int = 0
    fac: int = 0
    due: date | None = None


def _note_id(seed: int) -> str:
    """A valid 16 character note id that depends only on ``seed``."""
    chars = []
    for _ in range(16):
        chars.append(BASE32[seed % 32])
        seed //= 32
    return "".join(chars)


def _pick(rng: random.Random, weights: tuple[float, float, float, float]) -> int:
    return rng.choices((1, 2, 3, 4), weights=weights)[0]


class _Simulation:
    """Writes the fake record into ``root`` as event lines."""

    def __init__(self, root: Path, today: date, tz_offset_min: int, deck_ids: list[str]) -> None:
        self.today = today
        self.off = tz_offset_min
        self.rng = random.Random(20261217)
        layout = eventlog.LocalLayout.for_user(root, "4242")
        self.events_root = layout.events_root
        self.now = 0
        self.writer = eventlog.EventLogWriter(
            layout, DEVICE, clock=lambda: self.now, durable=False
        ).open()
        # Interleaved, so every deck gets new cards from the first day on.
        self.cards = [
            _Card(card_key(_note_id(1000 * d + i), template_id="0000000a"), deck)
            for i in range(CARDS_PER_DECK)
            for d, deck in enumerate(deck_ids)
        ]
        self.deck_count = len(deck_ids)
        self.seq_minute = 0

    def run(self) -> list[str]:
        try:
            introduced = 0
            for ago in range(HISTORY_DAYS - 1, -1, -1):
                if ago in SKIPPED_DAYS_AGO:
                    continue
                day = self.today - timedelta(days=ago)
                load = WEEKDAY_LOAD[day.weekday()] * (0.5 if ago == 0 else 1.0)
                self.seq_minute = 7 * 60
                due = [c for c in self.cards if c.ty == 2 and c.due is not None and c.due <= day]
                self.rng.shuffle(due)
                for card in due[: int(REVIEW_CAP * load)]:
                    self._review(card, day)
                limit = len(self.cards) - NEVER_STUDIED_PER_DECK * self.deck_count
                for _ in range(max(1, int(NEW_PER_DAY * load))):
                    if introduced < limit:
                        self._new_card(self.cards[introduced], day)
                        introduced += 1
            self._overrides()
        finally:
            self.writer.close()
        return [c.key for c in self.cards]

    # ----- lines ----------------------------------------------------------------------

    def _write(self, build: Any, day: date) -> None:
        self.seq_minute += self.rng.randint(1, 3)
        midnight = datetime(
            day.year, day.month, day.day, tzinfo=timezone(timedelta(minutes=self.off))
        )
        self.now = int((midnight + timedelta(minutes=self.seq_minute)).timestamp() * 1000)
        self.writer.append_new(build)

    def _answer(
        self,
        card: _Card,
        day: date,
        fq: str,
        rk: int,
        rating: int,
        *,
        ivl: int,
        lastivl: int,
        after: ev.After,
    ) -> None:
        slow = 1.6 if rating == 1 else 1.0
        ms = int(self.rng.uniform(2200, 11000) * slow)

        def build(seq: int, ts: int) -> ev.Rev:
            return ev.Rev(
                seq=seq,
                ts=ts,
                card=card.key,
                rating=rating,
                rk=rk,
                ms=ms,
                ivl=ivl,
                lastivl=lastivl,
                fac=after.fac,
                sched="sm2",
                fq=fq,
                did=card.deck,
                day=day.isoformat(),
                off=self.off,
                cv="a1b2c3d4e5f6",
                after=after,
            )

        self._write(build, day)

    def _learning(self, ty: int, secs_after: int, left: int, fac: int, ivl: int) -> ev.After:
        due = (self.now // 1000) + secs_after
        return ev.After(ty=ty, qu=1, due=due, ivl=ivl, fac=fac, left=left, s=None, d=None)

    def _graduated(self, card: _Card, day: date, ivl: int, fac: int) -> ev.After:
        card.ty, card.ivl, card.fac = 2, ivl, fac
        card.due = day + timedelta(days=ivl)
        return ev.After(
            ty=2, qu=2, due=card.due.isoformat(), ivl=ivl, fac=fac, left=0, s=None, d=None
        )

    # ----- scheduler ------------------------------------------------------------------

    def _new_card(self, card: _Card, day: date) -> None:
        rating = _pick(self.rng, (0.1, 0.1, 0.7, 0.1))
        if rating == 4:
            after = self._graduated(card, day, 4, 2500)
            self._answer(card, day, "new", 0, 4, ivl=4, lastivl=0, after=after)
            return
        step = self._learning(1, 600, 1, 0, 0)
        self._answer(card, day, "new", 0, rating, ivl=-600, lastivl=0, after=step)
        if day == self.today and self.rng.random() < 0.5:
            return  # still in its learning step when the record ends
        while True:  # learning steps until a Good
            rating = 1 if self.rng.random() < 0.2 else 3
            if rating == 3:
                after = self._graduated(card, day, 1, 2500)
                self._answer(card, day, "learn", 0, 3, ivl=1, lastivl=-600, after=after)
                return
            step = self._learning(1, 600, 2, 0, 0)
            self._answer(card, day, "learn", 0, 1, ivl=-600, lastivl=-600, after=step)

    def _review(self, card: _Card, day: date) -> None:
        last, fac = card.ivl, card.fac
        rating = _pick(self.rng, (0.1, 0.08, 0.67, 0.15))
        if rating == 1:
            fac = max(1300, fac - 200)
            lapse = self._learning(3, 600, 1, fac, last)
            self._answer(card, day, "review", 1, 1, ivl=-600, lastivl=last, after=lapse)
            ivl = max(1, round(last * 0.3))
            after = self._graduated(card, day, ivl, fac)
            self._answer(card, day, "learn", 2, 3, ivl=ivl, lastivl=-600, after=after)
            return
        if rating == 2:
            fac, ivl = max(1300, fac - 150), max(last + 1, round(last * 1.2))
        elif rating == 3:
            ivl = max(last + 1, round(last * fac / 1000 * 0.7))
        else:
            fac, ivl = fac + 150, max(last + 2, round(last * fac * 1.3 / 1000 * 0.7))
        after = self._graduated(card, day, ivl, fac)
        self._answer(card, day, "review", 1, rating, ivl=ivl, lastivl=last, after=after)

    def _overrides(self) -> None:
        """Two suspended and two buried cards, so every state of the donut has a value."""
        reviewed = [c for c in self.cards if c.ty == 2]
        for index, card in enumerate(reviewed[:4]):
            if index < 2:
                self._write(
                    lambda seq, ts, c=card: ev.Ovr(seq=seq, ts=ts, op="susp", tgt=c.key, val=True),
                    self.today,
                )
            else:
                self._write(
                    lambda seq, ts, c=card: ev.Ovr(
                        seq=seq,
                        ts=ts,
                        op="bury",
                        tgt=c.key,
                        val=True,
                        day=self.today.isoformat(),
                        off=self.off,
                    ),
                    self.today,
                )


class DemoStats:
    """A ``StatsBackend`` for the demo: statistics of the fake record of two decks.

    ``backend`` is the demo ``StudyBackend``; its deck ids tell which decks get a record.
    ``today`` and ``tz_offset_min`` can be fixed (for a test); by default they follow the clock.
    """

    def __init__(
        self, backend: Any, *, today: str | None = None, tz_offset_min: int | None = None
    ) -> None:
        self._backend = backend
        clock_day, clock_off = local_today()
        self._today = today or clock_day
        self._off = clock_off if tz_offset_min is None else tz_offset_min
        self._lock = threading.Lock()
        self._image: bytes | None = None
        self._card_decks: dict[str, str] = {}
        self._sim_ids: dict[str, str] = {}  # demo backend deck id -> id in the fake record

    def _decks(self) -> list[DeckSummary]:
        return list(self._backend.list_decks())

    def _build(self) -> None:
        # The demo backend ids are 16 characters; an event ``did`` has 12. Keep a table.
        sim_ids = ["m5xk2r7tq3ab", "n5xk2r7tq3ab"]
        self._sim_ids = {d.deck_id: sim for d, sim in zip(self._decks(), sim_ids, strict=False)}
        root = Path(tempfile.mkdtemp(prefix="sunreeview-demo-stats-"))
        try:
            sim = _Simulation(root, date.fromisoformat(self._today), self._off, sim_ids)
            universe = sim.run()
            self._card_decks = {c.key: c.deck for c in sim.cards}
            conn = ca.connect(":memory:")
            try:
                rebuild.update_cache(conn, sim.events_root, deck_cards=universe, full=True)
                self._image = conn.serialize()
            finally:
                conn.close()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def stats(self, deck: str | None) -> dict[str, Any]:
        with self._lock:
            if self._image is None:
                self._build()
            image = cast(bytes, self._image)  # _build() above always sets it
            known = {d.deck_id for d in self._decks()}
            sim_id = None if deck is None else self._sim_ids.get(deck, deck)
        if deck is not None and deck not in known:
            raise NotFoundError("There is no deck with that id.")
        conn: sqlite3.Connection = ca.connect(":memory:")
        try:
            conn.deserialize(image)
            body = learner_stats(
                conn, self._today, self._off, deck=sim_id, card_decks=self._card_decks
            )
            body["deck"] = "all" if deck is None else deck
            return body
        finally:
            conn.close()
