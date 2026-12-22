"""The demo backend with the study actions, all in memory (``StudyActions`` of ``backend``).

It mimics the reviewer actions on the toy schedule of ``DemoBackend``: undo takes back the last
answer or action, bury and suspend take cards out of the queue, flag and mark are remembered,
forget turns a card into a new card, set due moves a card out of today's queue, and the card
info shows made-up statistics. Nothing is real data and nothing is written to disk.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from sunreeview.ids import note_of_card_key
from sunreeview.sched.types import Rating
from sunreeview.web.backend import (
    FLAG_MAX,
    ActionOutcome,
    ActionScope,
    AnswerOutcome,
    BadRequestError,
    CardInfo,
    NotFoundError,
    NothingToUndoError,
    ReviewEntry,
)
from sunreeview.web.demo_backend import _Card, _day_label
from sunreeview.web.demo_settings import DemoSettingsBackend

UNDO_LIMIT = 50
HISTORY_SHOWN = 10
_DUE_RE = re.compile(r"(\d{1,4})(?:-(\d{1,4}))?(!)?")


@dataclass(slots=True)
class _Review:
    when: str
    rating: int
    ms: int
    interval_label: str


@dataclass(slots=True)
class _Snapshot:
    """What an action may change, taken before it runs."""

    label: str
    cards: dict[str, _Card]
    order: list[str]
    history: dict[str, list[_Review]]
    flags: dict[str, int]
    marked: set[str]
    suspended: set[str]
    buried: set[str]


class DemoActionsBackend(DemoSettingsBackend):
    """``DemoSettingsBackend`` plus the ``StudyActions`` methods."""

    def __init__(self) -> None:
        super().__init__()
        self._history: dict[str, list[_Review]] = {}
        self._flags: dict[str, int] = {}
        self._marked: set[str] = set()  # note ids
        self._suspended: set[str] = set()
        self._buried: set[str] = set()
        self._undo_stack: list[_Snapshot] = []

    # ----- undo plumbing ----------------------------------------------------------------

    def _take_snapshot(self, label: str, card_ids: list[str]) -> _Snapshot:
        return _Snapshot(
            label=label,
            cards={c: replace(self._cards[c]) for c in card_ids if c in self._cards},
            order=list(self._order),
            history={c: list(self._history.get(c, [])) for c in card_ids},
            flags=dict(self._flags),
            marked=set(self._marked),
            suspended=set(self._suspended),
            buried=set(self._buried),
        )

    def _push(self, snapshot: _Snapshot) -> None:
        self._undo_stack.append(snapshot)
        del self._undo_stack[:-UNDO_LIMIT]

    def _restore(self, snap: _Snapshot) -> None:
        self._cards.update(snap.cards)
        self._order[:] = snap.order
        self._history.update(snap.history)
        self._flags = snap.flags
        self._marked = snap.marked
        self._suspended = snap.suspended
        self._buried = snap.buried

    def _card(self, card_id: str) -> _Card:
        card = self._cards.get(card_id)
        if card is None:
            raise NotFoundError("There is no such card.")
        return card

    def _scope_ids(self, card_id: str, scope: ActionScope) -> list[str]:
        self._card(card_id)
        if scope == "card":
            return [card_id]
        if scope != "note":
            raise BadRequestError('scope must be "card" or "note".')
        note = note_of_card_key(card_id)
        return [c for c in self._cards if note_of_card_key(c) == note]

    # ----- answer: remember it for undo and for the card info -----------------------------

    def answer(self, card_id: str, rating: Rating, *, ms: int, card_token: str) -> AnswerOutcome:
        before = self._take_snapshot("answer", [card_id])
        outcome = super().answer(card_id, rating, ms=ms, card_token=card_token)
        self._history.setdefault(card_id, []).append(
            _Review(date.today().isoformat(), int(rating), ms, outcome.next_due_label)
        )
        self._push(before)
        return outcome

    # ----- StudyActions -----------------------------------------------------------------

    def undo(self) -> ActionOutcome:
        if not self._undo_stack:
            raise NothingToUndoError("There is nothing to undo.")
        snapshot = self._undo_stack.pop()
        self._restore(snapshot)
        card_id = next(iter(snapshot.cards), None)
        return ActionOutcome(
            action="undo", card_id=card_id, affected=len(snapshot.cards), undone=snapshot.label
        )

    def bury(self, card_id: str, *, scope: ActionScope) -> ActionOutcome:
        ids = self._scope_ids(card_id, scope)
        self._push(self._take_snapshot("bury", ids))
        for cid in ids:
            self._buried.add(cid)
            if cid in self._order:
                self._order.remove(cid)
        return ActionOutcome(action="bury", card_id=card_id, affected=len(ids))

    def suspend(self, card_id: str, *, scope: ActionScope) -> ActionOutcome:
        ids = self._scope_ids(card_id, scope)
        self._push(self._take_snapshot("suspend", ids))
        for cid in ids:
            self._suspended.add(cid)
            if cid in self._order:
                self._order.remove(cid)
        return ActionOutcome(action="suspend", card_id=card_id, affected=len(ids))

    def toggle_mark(self, card_id: str) -> ActionOutcome:
        self._card(card_id)
        self._push(self._take_snapshot("mark", [card_id]))
        note = note_of_card_key(card_id)
        if note in self._marked:
            self._marked.discard(note)
        else:
            self._marked.add(note)
        return ActionOutcome(action="mark", card_id=card_id, marked=note in self._marked)

    def set_flag(self, card_id: str, flag: int) -> ActionOutcome:
        self._card(card_id)
        if type(flag) is not int or not 0 <= flag <= FLAG_MAX:
            raise BadRequestError(f"flag must be an integer from 0 to {FLAG_MAX}.")
        self._push(self._take_snapshot("flag", [card_id]))
        if flag:
            self._flags[card_id] = flag
        else:
            self._flags.pop(card_id, None)
        return ActionOutcome(action="flag", card_id=card_id, flag=flag)

    def forget(self, card_id: str) -> ActionOutcome:
        card = self._card(card_id)
        self._push(self._take_snapshot("forget", [card_id]))
        card.kind = "new"
        card.ivl_days = 0
        card.done = False
        card.reps += 1  # a new schedule: the old card token is not valid any more
        self._history.pop(card_id, None)
        if card_id in self._order:
            self._order.remove(card_id)
        if card_id not in self._suspended and card_id not in self._buried:
            self._order.append(card_id)
        return ActionOutcome(action="forget", card_id=card_id)

    def extend_limits(self, deck_id: str | None, *, new: int = 0, rev: int = 0) -> dict[str, Any]:
        """The demo schedule has no daily limits, so there is nothing to raise."""
        return {"decks": 0, "new": 0, "rev": 0}

    def set_due(self, card_id: str, spec: str) -> ActionOutcome:
        card = self._card(card_id)
        match = _DUE_RE.fullmatch(spec) if isinstance(spec, str) else None
        if match is None:
            raise BadRequestError('spec must look like "3", "0", "1-7" or "3!".')
        low = int(match.group(1))
        high = int(match.group(2)) if match.group(2) else low
        if high < low:
            raise BadRequestError("The range of days is backwards.")
        days = random.randint(low, high)
        self._push(self._take_snapshot("set_due", [card_id]))
        card.reps += 1
        if card_id in self._order:
            self._order.remove(card_id)
        if days == 0:
            card.done = False
            self._order.insert(0, card_id)
        else:
            card.done = True
            card.kind = "review"
            if match.group(3):
                card.ivl_days = days
        return ActionOutcome(action="set_due", card_id=card_id)

    def card_info(self, card_id: str) -> CardInfo:
        card = self._card(card_id)
        history = self._history.get(card_id, [])
        lapses = sum(1 for r in history if r.rating == int(Rating.AGAIN))
        total = sum(r.ms for r in history)
        if card_id in self._suspended:
            state = "suspended"
        elif card_id in self._buried:
            state = "buried"
        else:
            state = {"learn": "learning"}.get(card.kind, card.kind)
        # Made-up values: the added date is a fixed function of the card id.
        added = date(2026, 1, 1) + timedelta(days=sum(map(ord, card_id)) % 120)
        is_new = card.kind == "new"
        return CardInfo(
            card_id=card_id,
            deck_name=self._decks[card.deck_id].name,
            state=state,
            flag=self._flags.get(card_id, 0),
            marked=note_of_card_key(card_id) in self._marked,
            added=added.isoformat(),
            reps=len(history),
            lapses=lapses,
            interval_label="0d" if is_new else _day_label(max(card.ivl_days, 1)),
            ease_percent=None if is_new else max(130, 250 - 20 * lapses),
            due_label=None if is_new else _day_label(max(card.ivl_days, 1)),
            average_ms=total // len(history) if history else 0,
            total_ms=total,
            reviews=tuple(
                ReviewEntry(when=r.when, rating=r.rating, ms=r.ms, interval_label=r.interval_label)
                for r in reversed(history[-HISTORY_SHOWN:])
            ),
        )
