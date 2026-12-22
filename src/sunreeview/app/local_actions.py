"""The reviewer actions of the local backend (the ``StudyActions`` of ``web.backend``).

``ActionsMixin`` is mixed into ``LocalBackend``. Every action appends event lines through
``LocalBackend._write`` (the one append path) and nothing else: the contract has an event for
each of them.

* undo: an ``undo`` line (6.6). It targets the newest own ``rev`` or ``ovr`` line that no undo
  has cancelled. A note-wide bury or suspend writes one ``ovr`` line per card, so its undo is a
  run of consecutive ``undo`` lines (6.5, last remark).
* bury, suspend, flag, mark: ``ovr`` lines ``bury``, ``susp``, ``flag`` and ``tag`` (``marked``).
* forget and set due: an ``ovr`` ``sched`` line with the whole new state in ``after``.

The groups of a note-wide action are kept in memory. After a restart the undo takes back one
line at a time, which is the safe direction.
"""

from __future__ import annotations

import json
import random
import re
from typing import TYPE_CHECKING, Any

from sunreeview import events as ev
from sunreeview.sched import daycount
from sunreeview.sched.labels import interval_label
from sunreeview.sched.types import CardType
from sunreeview.web.backend import (
    FLAG_MAX,
    ActionOutcome,
    ActionScope,
    BadRequestError,
    CardInfo,
    NothingToUndoError,
    ReviewEntry,
)

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable

    from sunreeview.app.deckstore import CardInfo as CardRef
    from sunreeview.app.deckstore import DeckStore
    from sunreeview.app.local_backend import _Snapshot
    from sunreeview.sched.types import CardState
    from sunreeview.store.eventlog import LocalLayout

_DAY_SECS = 86_400
_DUE_RE = re.compile(r"(\d{1,4})(?:-(\d{1,4}))?(!)?")
_UNDO_LIMIT = 200
HISTORY_SHOWN = 10
# The lookup key can be ``None`` (an ``ovr`` line without a ``why``), which maps to no label.
_SCHED_LABELS: dict[str | None, str] = {"forget": "forget", "setdue": "set_due"}


class ActionsMixin:
    """``StudyActions`` on top of ``LocalBackend`` (uses its cache, clock and event writer)."""

    # Provided by ``LocalBackend`` (the one definition). Seen by the type checker only, so
    # nothing here exists at runtime and the real attributes and methods are not shadowed.
    if TYPE_CHECKING:
        device_id: str
        layout: LocalLayout
        _study_root: str | None
        _conn: sqlite3.Connection
        _cards: dict[str, CardRef]
        store: DeckStore
        _now: Callable[[], float]

        def _write(self, build: Callable[[int, int], ev.Event]) -> int: ...
        def _require_card(self, card_id: str) -> CardRef: ...
        def _day_off(self) -> tuple[str, int]: ...
        def _override(self, op: str, tgt: str, val: Any, **extra: Any) -> int: ...
        def _state_of(self, card_id: str) -> tuple[_Snapshot, CardState]: ...

    # last seq of a note-wide action -> all seqs of the action
    _undo_groups: dict[int, list[int]]

    def _groups(self) -> dict[int, list[int]]:
        groups = self._undo_groups
        while len(groups) > _UNDO_LIMIT:
            del groups[next(iter(groups))]
        return groups

    # ----- undo -----------------------------------------------------------------------

    def _own_effective_seqs(self) -> list[int]:
        """Seqs of own ``rev`` and ``ovr`` lines that no undo has cancelled, newest first."""
        cancelled = [
            (lo, hi)
            for lo, hi in self._conn.execute(
                "SELECT lo, hi FROM cancel WHERE device = ?", (self.device_id,)
            )
        ]
        rows = self._conn.execute(
            "SELECT seq FROM events WHERE device = ? AND k IN ('rev', 'ovr') ORDER BY seq DESC",
            (self.device_id,),
        )
        return [s for (s,) in rows if not any(lo <= s <= hi for lo, hi in cancelled)]

    def _describe_line(self, seq: int) -> tuple[str, str | None]:
        """What an own line did (the ``undone`` name of the outcome) and its card, if any."""
        row = self._conn.execute(
            "SELECT k, body FROM events WHERE device = ? AND seq = ?", (self.device_id, seq)
        ).fetchone()
        if row is None:
            return "action", None
        body = json.loads(row[1])
        if row[0] == "rev":
            return "answer", body.get("card")
        op, tgt, val = body.get("op"), body.get("tgt"), body.get("val")
        if op == "bury":
            return "bury", tgt
        if op == "susp":
            return "suspend", tgt
        if op == "flag":
            return "flag", tgt
        if op == "tag":
            return "mark", None
        if op == "sched" and isinstance(val, dict):
            return _SCHED_LABELS.get(val.get("why"), "action"), tgt
        return "action", tgt

    def undo(self) -> ActionOutcome:
        """Take back the newest answer or change of this device (contract 6.6)."""
        seqs = self._own_effective_seqs()
        if not seqs:
            raise NothingToUndoError("There is nothing to undo.")
        group = self._groups().get(seqs[0], [seqs[0]])
        label, card_id = self._describe_line(seqs[0])
        for target in reversed(group):  # newest line first
            self._write(lambda seq, ts, t=target: ev.Undo(seq=seq, ts=ts, tgt=t))
        return ActionOutcome(action="undo", card_id=card_id, affected=len(group), undone=label)

    # ----- bury and suspend -----------------------------------------------------------

    def _scope_cards(self, card_id: str, scope: ActionScope) -> list[str]:
        info = self._require_card(card_id)
        if scope == "card":
            return [card_id]
        if scope != "note":
            raise BadRequestError('scope must be "card" or "note".')
        return [k for k, c in self._cards.items() if c.note_id == info.note_id]

    def _write_group(self, seqs: list[int]) -> None:
        if len(seqs) > 1:
            self._groups()[seqs[-1]] = seqs

    def bury(self, card_id: str, *, scope: ActionScope) -> ActionOutcome:
        """Hide the card (or all cards of its note) until the next day (contract 6.5)."""
        keys = self._scope_cards(card_id, scope)
        day, off = self._day_off()
        todo = [
            k
            for k in keys
            if (self._card_row(k) or (0, None))[1] != day  # not buried today yet
        ]
        seqs = [self._override("bury", k, True, day=day, off=off) for k in todo]
        self._write_group(seqs)
        return ActionOutcome(action="bury", card_id=card_id, affected=len(todo))

    def suspend(self, card_id: str, *, scope: ActionScope) -> ActionOutcome:
        """Take the card (or all cards of its note) out of study (contract 6.5)."""
        keys = self._scope_cards(card_id, scope)
        todo = [k for k in keys if not (self._card_row(k) or (0, None))[0]]
        seqs = [self._override("susp", k, True) for k in todo]
        self._write_group(seqs)
        return ActionOutcome(action="suspend", card_id=card_id, affected=len(todo))

    def _card_row(self, card_key: str) -> tuple[int, str | None] | None:
        """``(susp, bury_day)`` of a card from the cache, ``None`` if it has no state yet."""
        row = self._conn.execute(
            "SELECT susp, bury_day FROM cards WHERE card_key = ?", (card_key,)
        ).fetchone()
        return None if row is None else (row[0] or 0, row[1])

    # ----- mark and flag --------------------------------------------------------------

    def toggle_mark(self, card_id: str) -> ActionOutcome:
        """Mark or unmark the note of the card (tag ``marked``). ``marked`` is the new state."""
        info = self._require_card(card_id)
        row = self._conn.execute(
            'SELECT "on" FROM tags WHERE note = ? AND name = ?', (info.note_id, "marked")
        ).fetchone()
        now_marked = not bool(row and row[0])
        self._override("tag", info.note_id, ev.TagVal(n="marked", on=now_marked))
        return ActionOutcome(action="mark", card_id=card_id, marked=now_marked)

    def set_flag(self, card_id: str, flag: int) -> ActionOutcome:
        """Set the flag of the card: 0 (none) to 7 (contract 6.5 ``flag``)."""
        self._require_card(card_id)
        if isinstance(flag, bool) or not isinstance(flag, int) or not 0 <= flag <= FLAG_MAX:
            raise BadRequestError(f"flag must be an integer from 0 to {FLAG_MAX}.")
        self._override("flag", card_id, flag)
        return ActionOutcome(action="flag", card_id=card_id, flag=flag)

    # ----- forget and set due ---------------------------------------------------------

    def forget(self, card_id: str) -> ActionOutcome:
        """Make the card new again and count its answers from zero (``sched`` ``forget``)."""
        info = self._require_card(card_id)
        pos = self.store.notes[info.note_id].note.pos
        after = ev.After(ty=0, qu=0, due=pos, ivl=0, fac=0, left=0, s=None, d=None, pos=pos)
        self._override("sched", card_id, ev.SchedVal(why="forget", rc=True), after=after)
        return ActionOutcome(action="forget", card_id=card_id)

    def set_due(self, card_id: str, spec: str) -> ActionOutcome:
        """Make the card a review card due in ``spec`` days (``sched`` ``setdue``).

        ``spec`` is ``3``, ``0``, ``1-7`` (a random day of the range) or ``3!`` (the interval
        becomes the same number of days).
        """
        info = self._require_card(card_id)
        match = _DUE_RE.fullmatch(spec) if isinstance(spec, str) else None
        if match is None:
            raise BadRequestError('spec must look like "3", "0", "1-7" or "3!".')
        low = int(match.group(1))
        high = int(match.group(2)) if match.group(2) else low
        if high < low:
            raise BadRequestError("The range of days is backwards.")
        days = random.randint(low, high)
        snap, state = self._state_of(card_id)
        cfg = snap.decks[info.deck_id].cfg
        review = state.ty in (CardType.REVIEW, CardType.RELEARNING)
        ivl = max(days, 1) if match.group(3) or not review else max(state.ivl, 1)
        after = ev.After(
            ty=2,
            qu=2,
            due=daycount.due_date(snap.today, days),
            ivl=ivl,
            fac=state.fac or cfg.starting_ease,
            left=0,
            s=state.s if state.s is not None else (float(ivl) if cfg.fsrs_enabled else None),
            d=state.d if state.d is not None else (5.0 if cfg.fsrs_enabled else None),
            pos=state.pos,
            lrt=state.lrt,
        )
        self._override("sched", card_id, ev.SchedVal(why="setdue", rc=False), after=after)
        return ActionOutcome(action="set_due", card_id=card_id)

    # ----- card info ------------------------------------------------------------------

    def card_details(self, card_id: str) -> dict[str, Any]:
        """The schedule, the flags and the answers so far of one card."""
        info = self._require_card(card_id)
        snap, state = self._state_of(card_id)
        qcard = snap.cards[card_id]
        deck = self.store.decks[info.deck_id]
        note = self.store.notes[info.note_id].note
        cancelled = list(self._conn.execute("SELECT device, lo, hi FROM cancel"))
        history = []
        for device, seq, ts, body in self._conn.execute(
            "SELECT device, seq, ts, body FROM events WHERE k = 'rev' ORDER BY ts, device, seq"
        ):
            obj = json.loads(body)
            if obj.get("card") != card_id:
                continue
            if any(d == device and lo <= seq <= hi for d, lo, hi in cancelled):
                continue
            history.append(
                {"ts": ts, "day": obj.get("day"), "rating": obj["rating"], "ms": obj["ms"],
                 "ivl": obj["ivl"], "sched": obj["sched"]}
            )  # fmt: skip
        marked = self._conn.execute(
            'SELECT "on" FROM tags WHERE note = ? AND name = ?', (info.note_id, "marked")
        ).fetchone()
        return {
            "card_id": card_id,
            "note_id": info.note_id,
            "deck_id": info.deck_id,
            "deck_name": deck.name,
            "notetype": self.store.notetypes[note.notetype].name,
            "state": {
                "ty": int(state.ty),
                "qu": int(state.qu),
                "due": state.due,
                "ivl": state.ivl,
                "fac": state.fac,
                "left": state.left,
                "s": state.s,
                "d": state.d,
                "reps": state.reps,
                "lapses": state.lapses,
            },
            "suspended": qcard.suspended,
            "buried": qcard.buried,
            "flag": snap.flags[card_id],
            "marked": bool(marked and marked[0]),
            "tags": list(note.tags),
            "history": history,
            "_today": snap.today,
            "_now": snap.now_epoch,
        }

    def card_info(self, card_id: str) -> CardInfo:
        """The statistics and state of one card, as the card info dialog shows them."""
        d = self.card_details(card_id)
        st: dict[str, Any] = d["state"]
        today, now_epoch = d["_today"], d["_now"]
        history = d["history"]
        if d["suspended"]:
            name = "suspended"
        elif d["buried"]:
            name = "buried"
        elif st["ty"] == CardType.NEW:
            name = "new"
        elif st["ty"] in (CardType.LEARNING, CardType.RELEARNING):
            name = "learning"
        else:
            name = "review"
        is_new = st["ty"] == CardType.NEW
        due_label: str | None = None
        due = st["due"]
        if not is_new and isinstance(due, str):
            due_label = interval_label(max(daycount.days_until(due, today), 0) * _DAY_SECS)
        elif not is_new and isinstance(due, int):
            due_label = interval_label(max(due - now_epoch, 0))
        total = sum(h["ms"] for h in history)
        added = ""  # the log does not record when a note was added
        if history:
            added = history[0]["day"] or ""
        reviews = tuple(
            ReviewEntry(
                when=h["day"] or "",
                rating=h["rating"],
                ms=h["ms"],
                interval_label=interval_label(abs(h["ivl"]) * _DAY_SECS)
                if h["ivl"] >= 0
                else interval_label(-h["ivl"]),  # a negative ivl is in seconds (learning step)
            )
            for h in reversed(history[-HISTORY_SHOWN:])
        )
        return CardInfo(
            card_id=card_id,
            deck_name=d["deck_name"],
            state=name,
            flag=d["flag"],
            marked=d["marked"],
            added=added,
            reps=st["reps"],
            lapses=st["lapses"],
            interval_label=interval_label(st["ivl"] * _DAY_SECS) if st["ivl"] > 0 else "0d",
            ease_percent=None if is_new or not st["fac"] else round(st["fac"] / 10),
            due_label=due_label,
            average_ms=total // len(history) if history else 0,
            total_ms=total,
            reviews=reviews,
        )
