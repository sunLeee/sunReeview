"""Shared types of the schedulers (SM-2 and FSRS-6): the contract between lanes.

The integer values follow the data contract 6.3 and 6.4. ``CardState`` maps one to one onto the
``after`` object of a ``rev`` event, plus the two counters (``reps``, ``lapses``) that the
event log keeps out of ``after`` (contract 6.4 rule 1) and the fold counts from events.

A scheduler is a pure function of its arguments. It reads no clock, no file and no random
source. The caller passes ``now_epoch`` (UTC seconds), ``today`` (the learner's local date after
the rollover hour) and, for fuzz, a seed. See ``docs/spec/impl-interfaces.md`` section 2.1.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Protocol, runtime_checkable


class Rating(IntEnum):
    """The four answer buttons (contract 6.3 ``rating``)."""

    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


class CardType(IntEnum):
    """``after.ty`` (contract 6.4)."""

    NEW = 0
    LEARNING = 1
    REVIEW = 2
    RELEARNING = 3


class Queue(IntEnum):
    """``after.qu``, the active queue (contract 6.4). Suspend and bury are not queues here."""

    NEW = 0
    LEARNING = 1
    REVIEW = 2
    DAY_LEARN = 3


class RevKind(IntEnum):
    """``rev.rk``, the revlog kind (contract 6.3)."""

    LEARNING = 0
    REVIEW = 1
    RELEARNING = 2
    FILTERED = 3


# ``rev.fq`` values: the queue a card was in just before the answer (contract 6.3).
FQ_NEW = "new"
FQ_LEARN = "learn"
FQ_DAY = "day"
FQ_REVIEW = "review"
# ``rev.sched`` values written by the schedulers (``import`` is written by importers only).
SCHED_SM2 = "sm2"
SCHED_FSRS6 = "fsrs6"

_AFTER_REQUIRED = ("ty", "qu", "due", "ivl", "fac", "left", "s", "d")
_AFTER_OPTIONAL = ("dr", "dec", "lrt", "pos", "odue")


@dataclass(frozen=True, slots=True, kw_only=True)
class CardState:
    """Scheduling state of one card before or after an answer.

    ``due`` follows contract 6.4: a position (int) for ``qu`` 0, epoch seconds (int) for
    ``qu`` 1, a local date string ``YYYY-MM-DD`` for ``qu`` 2 and 3. ``ivl`` is in days.
    ``fac`` is the SM-2 ease in permille (2500 = 250 percent); contract 6.4 rule 3 says when it
    is 0. ``left`` is the number of remaining learning steps only (rule 3a). ``s`` and ``d``
    are FSRS stability and difficulty, ``None`` under SM-2. ``reps`` and ``lapses`` are not
    part of ``after``.
    """

    ty: int
    qu: int
    due: int | str | None
    ivl: int
    fac: int
    left: int
    s: float | None
    d: float | None
    reps: int
    lapses: int
    lrt: int | None = None
    odue: int | None = None
    pos: int | None = None
    dr: float | None = None
    dec: float | None = None

    @classmethod
    def new_card(cls, pos: int | None = None) -> CardState:
        """The initial state of a card: type 0, queue 0, ``due`` is the note position."""
        return cls(
            ty=CardType.NEW,
            qu=Queue.NEW,
            due=pos,
            ivl=0,
            fac=0,
            left=0,
            s=None,
            d=None,
            reps=0,
            lapses=0,
        )

    @classmethod
    def from_after(cls, after: Mapping[str, Any], *, reps: int = 0, lapses: int = 0) -> CardState:
        """Build a state from an ``after`` mapping and the counters counted from events."""
        extra = {key: after[key] for key in _AFTER_OPTIONAL if after.get(key) is not None}
        return cls(
            ty=after["ty"],
            qu=after["qu"],
            due=after["due"],
            ivl=after["ivl"],
            fac=after["fac"],
            left=after["left"],
            s=after["s"],
            d=after["d"],
            reps=reps,
            lapses=lapses,
            **extra,
        )

    def to_after(self) -> dict[str, Any]:
        """The ``after`` object of contract 6.4: all required keys, optional keys if not None."""
        full = {
            "ty": int(self.ty),
            "qu": int(self.qu),
            "due": self.due,
            "ivl": self.ivl,
            "fac": self.fac,
            "left": self.left,
            "s": self.s,
            "d": self.d,
            "dr": self.dr,
            "dec": self.dec,
            "lrt": self.lrt,
            "pos": self.pos,
            "odue": self.odue,
        }
        return {k: v for k, v in full.items() if k in _AFTER_REQUIRED or v is not None}


@dataclass(frozen=True, slots=True, kw_only=True)
class SchedConfig:
    """Effective scheduler settings of one deck preset for one learner (contract 12.1).

    Step lists are in minutes. ``lapse_new_interval`` is a fraction (0.0 resets to the minimum
    interval, 0.7 keeps 70 percent). ``utc_offset_min`` and ``rollover_hour`` fix where a day
    ends, see ``next_day_start_epoch``. The defaults are Anki's defaults and are not yet
    checked against the oracle (the lanes do that).
    """

    learn_steps_min: tuple[float, ...] = (1.0, 10.0)
    relearn_steps_min: tuple[float, ...] = (10.0,)
    graduating_interval_days: int = 1
    easy_interval_days: int = 4
    starting_ease: int = 2500
    easy_bonus: float = 1.3
    hard_interval: float = 1.2
    interval_modifier: float = 1.0
    max_interval_days: int = 36500
    lapse_new_interval: float = 0.0
    min_interval_days: int = 1
    new_per_day: int = 20
    review_per_day: int = 200
    rollover_hour: int = 4
    utc_offset_min: int = 0
    disable_fuzz: bool = False
    leech_threshold: int = 8
    leech_suspend: bool = False
    bury_new_siblings: bool = False
    bury_review_siblings: bool = False
    fsrs_enabled: bool = False
    desired_retention: float = 0.9
    fsrs_params: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not 0 <= self.rollover_hour <= 23:
            problems.append("rollover_hour must be 0-23")
        if not -840 <= self.utc_offset_min <= 840:
            problems.append("utc_offset_min must be -840..840")
        if not 0.70 <= self.desired_retention <= 0.99:
            problems.append("desired_retention must be 0.70-0.99")
        if len(self.fsrs_params) not in (0, 17, 19, 21):
            problems.append("fsrs_params must be empty or have 17, 19 or 21 values")
        if not 1300 <= self.starting_ease <= 10_000:
            problems.append("starting_ease must be 1300-10000")
        if any(step <= 0 for step in (*self.learn_steps_min, *self.relearn_steps_min)):
            problems.append("learning steps must be positive")
        if not 0.0 <= self.lapse_new_interval <= 1.0:
            problems.append("lapse_new_interval must be 0.0-1.0")
        if min(self.min_interval_days, self.max_interval_days, self.graduating_interval_days) < 1:
            problems.append("interval limits must be at least 1 day")
        if self.min_interval_days > self.max_interval_days:
            problems.append("min_interval_days must not exceed max_interval_days")
        if self.interval_modifier <= 0 or self.easy_bonus <= 0 or self.hard_interval <= 0:
            problems.append("multipliers must be positive")
        if min(self.new_per_day, self.review_per_day, self.leech_threshold) < 0:
            problems.append("limits must not be negative")
        if problems:
            raise ValueError("; ".join(problems))

    def next_day_start_epoch(self, today: dt.date) -> int:
        """Epoch seconds at which the day after ``today`` starts (local date plus rollover)."""
        start = dt.datetime(today.year, today.month, today.day, tzinfo=dt.UTC)
        end = start + dt.timedelta(days=1, hours=self.rollover_hour)
        return int(end.timestamp()) - self.utc_offset_min * 60


@dataclass(frozen=True, slots=True)
class AnswerResult:
    """What ``Scheduler.answer`` returns.

    ``after`` is ``new_state.to_after()``: the object that goes into the ``rev`` event as
    ``after``. ``rev_extra`` holds the other ``rev`` fields that only the scheduler knows:
    ``rk``, ``fq``, ``ivl``, ``lastivl``, ``fac``, ``rr`` (``None`` under SM-2), ``sched`` and,
    only when the answer made the card a leech, ``lk`` (1 tag, 2 tag and suspend). The caller
    adds ``card``, ``rating``, ``ms``, ``did``, ``odid``, ``day``, ``off``, ``cv``, ``bs`` and
    ``pe``. ``rev.fac`` differs from ``after.fac`` under FSRS (contract 6.4 rule 3b).
    ``next_due_label`` is the compact interval text of the new due time, for example ``10m``.
    """

    new_state: CardState
    after: dict[str, Any]
    rev_extra: dict[str, Any]
    next_due_label: str


@runtime_checkable
class Scheduler(Protocol):
    """A scheduling algorithm. ``name`` is the ``rev.sched`` value (``sm2`` or ``fsrs6``)."""

    name: str

    def answer(
        self,
        state: CardState,
        rating: Rating,
        now_epoch: int,
        today: dt.date,
        cfg: SchedConfig,
        *,
        fuzz_seed: int | None = None,
    ) -> AnswerResult:
        """Return the state after ``rating``. ``fuzz_seed`` is ``store.cache.card_seed`` of the
        card and day. ``None`` means no fuzz. ``cfg.disable_fuzz`` also turns fuzz off."""
        ...

    def preview_intervals(
        self,
        state: CardState,
        now_epoch: int,
        today: dt.date,
        cfg: SchedConfig,
    ) -> dict[Rating, str]:
        """The button labels of the four ratings, without fuzz and without side effects."""
        ...
