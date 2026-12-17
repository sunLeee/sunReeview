"""FSRS-6 scheduler: the memory model and the card state machine used when FSRS is on.

The memory model (``Fsrs6Model``) follows ``docs/spec/fsrs6.md``. The state machine
(``Fsrs6Scheduler``) follows how Anki 26.11 moves a card between new, learning, review and
relearning when FSRS is on (``rslib/src/scheduler/states/*.rs`` and
``answering/mod.rs``, Anki commit d0d3522). Differences from Anki are listed in
``docs/spec/fsrs6-impl-notes.md``.

Everything here is a pure function of its arguments: no clock, no file, no global random
source. Fuzz uses ``random.Random(fuzz_seed)`` only when the caller passes a seed.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

from sunreeview.sched.types import (
    FQ_DAY,
    FQ_LEARN,
    FQ_NEW,
    FQ_REVIEW,
    SCHED_FSRS6,
    AnswerResult,
    CardState,
    CardType,
    Queue,
    Rating,
    RevKind,
    SchedConfig,
)

# --- Parameters -------------------------------------------------------------------------

DEFAULT_PARAMS: tuple[float, ...] = (
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    0.1542,
)
"""The 21 default FSRS-6 parameters (spec 3.1, identical to ``fsrs_params_6`` of Anki)."""

DECAY_FSRS5 = 0.5
S_MIN = 0.001
S_MAX = 36500.0
D_MIN = 1.0
D_MAX = 10.0
MAX_PARAM_COUNT = 21

_DAY = 86_400
_MIN_EASE = 1300  # Anki's minimum ease factor in permille
_EASE_AGAIN, _EASE_HARD, _EASE_EASY = -200, -150, 150
_COLLAPSE_SECS = 1200  # button labels below this show a "<" prefix (Anki learn-ahead default)
# Anki keeps the memory state of a card rounded in its database (``storage/card/data.rs``):
# stability to 4 decimals, difficulty to 3, desired retention to 2 and decay to 3. The stored
# ``after`` values follow that rounding, so a chain of answers moves like Anki's does.
_S_PLACES, _D_PLACES, _DR_PLACES, _DEC_PLACES = 4, 3, 2, 3
# Anki's "short-term with steps" switch is a collection option that SchedConfig does not carry.
# It is off by default in Anki, so a card keeps its learning steps instead of a sub-day FSRS
# interval whenever steps exist.
SHORT_TERM_WITH_STEPS = False


def normalize_params(params: Sequence[float]) -> tuple[float, ...]:
    """Return 21 parameters from a list of 0, 17, 19 or 21 values (spec 3.1).

    An empty list gives the defaults. A 17-value (FSRS-4.5) or 19-value (FSRS-5) list is
    converted the way ``fsrs-rs`` does it. Other lengths and non-finite values raise
    ``ValueError``.
    """
    values = tuple(float(p) for p in params)
    if not all(math.isfinite(v) for v in values):
        raise ValueError("FSRS parameters must be finite numbers")
    n = len(values)
    if n == 0:
        return DEFAULT_PARAMS
    if n == 17:
        w = list(values)
        w[4] = w[4] + 2.0 * w[5]
        w[5] = math.log(3.0 * w[5] + 1.0) / 3.0
        w[6] = w[6] + 0.5
        return (*w, 0.0, 0.0, 0.0, DECAY_FSRS5)
    if n == 19:
        return (*values, 0.0, DECAY_FSRS5)
    if n == MAX_PARAM_COUNT:
        if values[20] <= 0.0:
            raise ValueError("FSRS decay (the 21st parameter) must be positive")
        return values
    raise ValueError("FSRS parameters must have 0, 17, 19 or 21 values")


def decay_of(params: Sequence[float]) -> float:
    """The forgetting-curve decay Anki stores on a card (positive, ``params[20]`` or 0.5)."""
    if len(params) == 0:
        return DEFAULT_PARAMS[20]
    if len(params) < MAX_PARAM_COUNT:
        return DECAY_FSRS5
    return float(params[20])


def allows_short_term(params: Sequence[float]) -> bool:
    """Anki's rule for sub-day FSRS intervals: ``w17`` and ``w18`` must be positive."""
    if len(params) == 0:
        return True
    if len(params) >= 19:
        return params[17] > 0.0 and params[18] > 0.0
    return False


# --- Memory model -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MemoryState:
    """FSRS memory of a card: stability in days and difficulty in 1..10."""

    stability: float
    difficulty: float


@dataclass(frozen=True, slots=True)
class ItemState:
    """Memory state after one rating and the (unrounded) interval in days it asks for."""

    memory: MemoryState
    interval: float


@dataclass(frozen=True, slots=True)
class NextStates:
    """The four possible outcomes of the next answer."""

    again: ItemState
    hard: ItemState
    good: ItemState
    easy: ItemState

    def of(self, rating: Rating) -> ItemState:
        return (self.again, self.hard, self.good, self.easy)[int(rating) - 1]


def _clamp(x: float, lo: float, hi: float) -> float:
    return min(max(x, lo), hi)


class Fsrs6Model:
    """The FSRS-6 formulas for one parameter set (spec 3.2 to 3.7)."""

    def __init__(self, params: Sequence[float] = ()) -> None:
        self.w = normalize_params(params)
        self.decay = -self.w[20]
        self.factor = 0.9 ** (1.0 / self.decay) - 1.0

    def retrievability(self, elapsed_days: float, stability: float) -> float:
        """R(t, S) = (1 + factor * t / S) ^ decay."""
        return (1.0 + self.factor * elapsed_days / stability) ** self.decay

    def next_interval(self, stability: float, retention: float) -> float:
        """Days until recall probability falls to ``retention`` (unrounded)."""
        return stability / self.factor * (retention ** (1.0 / self.decay) - 1.0)

    def init_stability(self, rating: int) -> float:
        return self.w[rating - 1]

    def init_difficulty(self, rating: int, *, clamp: bool = True) -> float:
        d = self.w[4] - math.exp(self.w[5] * (rating - 1)) + 1.0
        return _clamp(d, D_MIN, D_MAX) if clamp else d

    def next_difficulty(self, d: float, rating: int) -> float:
        w = self.w
        delta = -w[6] * (rating - 3)
        linear = d + delta * (10.0 - d) / 9.0
        reverted = w[7] * self.init_difficulty(4, clamp=False) + (1.0 - w[7]) * linear
        return _clamp(reverted, D_MIN, D_MAX)

    def stability_after_recall(self, d: float, s: float, r: float, rating: int) -> float:
        w = self.w
        hard = w[15] if rating == 2 else 1.0
        easy = w[16] if rating == 4 else 1.0
        gain = math.exp(w[8]) * (11.0 - d) * s ** (-w[9]) * math.expm1((1.0 - r) * w[10])
        return s * (1.0 + gain * hard * easy)

    def stability_after_failure(self, d: float, s: float, r: float) -> float:
        w = self.w
        base = w[11] * d ** (-w[12]) * ((s + 1.0) ** w[13] - 1.0) * math.exp((1.0 - r) * w[14])
        return min(base, s / math.exp(w[17] * w[18]))

    def stability_same_day(self, s: float, rating: int) -> float:
        w = self.w
        sinc = math.exp(w[17] * (rating - 3.0 + w[18])) * s ** (-w[19])
        if rating >= 2:
            sinc = max(sinc, 1.0)
        return s * sinc

    def step(self, memory: MemoryState | None, rating: int, elapsed_days: int) -> MemoryState:
        """The memory state after one review (spec 3.7). ``None`` means a first review."""
        if rating not in (1, 2, 3, 4):
            raise ValueError("rating must be 1-4")
        if memory is None:
            return MemoryState(
                _clamp(self.init_stability(rating), S_MIN, S_MAX), self.init_difficulty(rating)
            )
        s = _clamp(memory.stability, S_MIN, S_MAX)
        d = _clamp(memory.difficulty, D_MIN, D_MAX)
        r = self.retrievability(elapsed_days, s)
        if elapsed_days == 0:
            new_s = self.stability_same_day(s, rating)
        elif rating == 1:
            new_s = self.stability_after_failure(d, s, r)
        else:
            new_s = self.stability_after_recall(d, s, r, rating)
        return MemoryState(_clamp(new_s, S_MIN, S_MAX), self.next_difficulty(d, rating))

    def next_states(
        self, memory: MemoryState | None, desired_retention: float, elapsed_days: int
    ) -> NextStates:
        """The outcome of each of the four ratings (like ``FSRS::next_states`` of fsrs-rs)."""
        items = []
        for rating in (1, 2, 3, 4):
            new = self.step(memory, rating, elapsed_days)
            items.append(ItemState(new, self.next_interval(new.stability, desired_retention)))
        return NextStates(*items)

    def memory_from_reviews(self, reviews: Sequence[tuple[int, int]]) -> MemoryState | None:
        """Replay ``(rating, elapsed_days)`` pairs, oldest first. The first pair's days are unused.

        This is the simple case of Anki's ``reviews_for_fsrs``: no reset, cram or manual rows.
        """
        memory: MemoryState | None = None
        for rating, elapsed in reviews:
            memory = self.step(memory, rating, 0 if memory is None else elapsed)
        return memory


@lru_cache(maxsize=16)
def _model_for(params: tuple[float, ...]) -> Fsrs6Model:
    return Fsrs6Model(params)


# --- Rounding, fuzz and learning steps (Anki: states/fuzz.rs, states/steps.rs) ------------


def _round_half_up(x: float) -> int:
    """Rust ``f32::round`` for the non-negative values used here, as an int (negative is 0)."""
    return max(0, math.floor(x + 0.5))


def _round_places(value: float, places: int) -> float:
    factor = 10.0**places
    return math.floor(value * factor + 0.5) / factor


_FUZZ_RANGES = ((2.5, 7.0, 0.15), (7.0, 20.0, 0.1), (20.0, float("inf"), 0.05))


def _fuzz_delta(interval: float) -> float:
    if interval < 2.5:
        return 0.0
    delta = 1.0
    for start, end, factor in _FUZZ_RANGES:
        delta += factor * max(min(interval, end) - start, 0.0)
    return delta


def _fuzz_bounds(interval: float, minimum: int, maximum: int) -> tuple[int, int]:
    minimum = min(minimum, maximum)
    interval = _clamp(interval, float(minimum), float(maximum))
    delta = _fuzz_delta(interval)
    lower = int(_clamp(_round_half_up(interval - delta), minimum, maximum))
    upper = int(_clamp(_round_half_up(interval + delta), minimum, maximum))
    if upper == lower and 2 < upper < maximum:
        upper = lower + 1
    return lower, upper


def _with_review_fuzz(factor: float | None, interval: float, minimum: int, maximum: int) -> int:
    if factor is None:
        return int(_clamp(_round_half_up(interval), min(minimum, maximum), maximum))
    lower, upper = _fuzz_bounds(interval, minimum, maximum)
    return math.floor(lower + factor * (1 + upper - lower))


def _min_fuzz_interval(interval: float, previous: int, maximum: int) -> int:
    rounded = _round_half_up(interval)
    _, upper = _fuzz_bounds(interval, 1, maximum)
    if rounded > previous:
        return previous + 1
    if previous <= upper:
        return previous
    return 0


def _to_secs(minutes: float) -> int:
    return int(minutes * 60.0 + 1e-6)


class _Steps:
    """Learning steps in seconds (Anki ``LearningSteps``)."""

    def __init__(self, minutes: Sequence[float]) -> None:
        self.secs = tuple(_to_secs(m) for m in minutes)

    def __len__(self) -> int:
        return len(self.secs)

    def _index(self, remaining: int) -> int:
        total = len(self.secs)
        return min(max(total - remaining % 1000, 0), max(total - 1, 0))

    def again(self) -> int | None:
        return self.secs[0] if self.secs else None

    def hard(self, remaining: int) -> int | None:
        if not self.secs:
            return None
        idx = self._index(remaining)
        current = self.secs[idx]
        if idx != 0:
            return current
        if len(self.secs) > 1:
            return self._round_days((current + self.secs[1]) // 2)
        return self._round_days(min(current * 3 // 2, current + _DAY))

    def good(self, remaining: int) -> int | None:
        idx = self._index(remaining)
        return self.secs[idx + 1] if idx + 1 < len(self.secs) else None

    def current(self, remaining: int) -> int:
        if not self.secs:
            return 0
        return self.secs[self._index(remaining)]

    def remaining_for_good(self, remaining: int) -> int:
        return max(len(self.secs) - (self._index(remaining) + 1), 0)

    @staticmethod
    def _round_days(secs: int) -> int:
        if secs > _DAY:
            return _round_half_up(secs / _DAY) * _DAY
        return secs


def _leech_met(lapses: int, threshold: int) -> bool:
    if threshold <= 0:
        return False
    half = max(math.ceil(threshold / 2.0), 1)
    return lapses >= threshold and (lapses - threshold) % half == 0


# --- State machine ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Node:
    """One scheduling state. ``kind`` is learn, relearn or review.

    ``secs`` is the wait of a learn or relearn node. ``days``, ``ease``, ``lapses`` and
    ``leeched`` describe the review part (the whole state for ``review``, the card to return
    to for ``relearn``). ``ease`` is permille and 0 for a card that has never graduated.
    """

    kind: str
    memory: MemoryState | None
    remaining: int = 0
    secs: int = 0
    days: int = 0
    ease: int = 0
    lapses: int = 0
    leeched: bool = False


@dataclass(frozen=True, slots=True)
class _Ctx:
    cfg: SchedConfig
    states: NextStates
    steps: _Steps
    relearn_steps: _Steps
    allow_short_term: bool
    fuzz_factor: float | None
    max_ivl: int

    def short_term_ok(self, steps: _Steps, interval: float) -> bool:
        return self.allow_short_term and (SHORT_TERM_WITH_STEPS or not steps) and interval < 0.5

    def bounds(self, minimum: int) -> tuple[int, int]:
        maximum = max(self.max_ivl, 1)
        return min(max(minimum, 1), maximum), maximum

    def fuzz(self, interval: float, minimum: int, maximum: int) -> int:
        return _with_review_fuzz(self.fuzz_factor, interval, minimum, maximum)


def _graduate(node: _Node, rating: Rating, ctx: _Ctx, *, remaining: int) -> _Node:
    """A learning card with no step left: a review card, or a sub-day wait if FSRS asks."""
    item = ctx.states.of(rating)
    if ctx.short_term_ok(ctx.steps, item.interval):
        return replace(
            node, memory=item.memory, remaining=remaining, secs=int(item.interval * _DAY)
        )
    lo, hi = ctx.bounds(1)
    days = ctx.fuzz(float(max(_round_half_up(item.interval), 1)), lo, hi)
    return _Node("review", item.memory, days=days, ease=ctx.cfg.starting_ease, lapses=node.lapses)


def _easy_days(ctx: _Ctx) -> int:
    lo, hi = ctx.bounds(1)
    good = ctx.fuzz(ctx.states.good.interval, lo, hi)
    easy = float(max(_round_half_up(ctx.states.easy.interval), 1))
    return ctx.fuzz(easy, good + 1, hi)


def _learn_nodes(cur: _Node, ctx: _Ctx) -> dict[Rating, _Node]:
    st = ctx.states
    steps = ctx.steps
    again_delay, hard_delay = steps.again(), steps.hard(cur.remaining)
    good_delay = steps.good(cur.remaining)
    n_steps = len(steps)
    out: dict[Rating, _Node] = {}
    if again_delay is not None:
        out[Rating.AGAIN] = replace(
            cur, memory=st.again.memory, remaining=n_steps, secs=again_delay
        )
    else:
        out[Rating.AGAIN] = _graduate(cur, Rating.AGAIN, ctx, remaining=n_steps)
    if hard_delay is not None:
        out[Rating.HARD] = replace(cur, memory=st.hard.memory, secs=hard_delay)
    else:
        out[Rating.HARD] = _graduate(cur, Rating.HARD, ctx, remaining=cur.remaining)
    if good_delay is not None:
        out[Rating.GOOD] = replace(
            cur,
            memory=st.good.memory,
            remaining=steps.remaining_for_good(cur.remaining),
            secs=good_delay,
        )
    else:
        out[Rating.GOOD] = _graduate(cur, Rating.GOOD, ctx, remaining=cur.remaining)
    out[Rating.EASY] = _Node(
        "review",
        st.easy.memory,
        days=_easy_days(ctx),
        ease=ctx.cfg.starting_ease,
        lapses=cur.lapses,
    )
    return out


def _lapse_nodes(cur: _Node, ctx: _Ctx) -> tuple[_Node, bool]:
    """The node after Again on a review card, and whether the card became a leech."""
    again = ctx.states.again
    lapses = cur.lapses + 1
    leeched = _leech_met(lapses, ctx.cfg.leech_threshold)
    days = max(_round_half_up(again.interval), 1)
    review = _Node(
        "review",
        again.memory,
        days=days,
        ease=max(cur.ease + _EASE_AGAIN, _MIN_EASE),
        lapses=lapses,
        leeched=leeched,
    )
    delay = ctx.relearn_steps.again()
    if delay is not None:
        return replace(
            review, kind="relearn", remaining=len(ctx.relearn_steps), secs=delay
        ), leeched
    if ctx.short_term_ok(ctx.relearn_steps, again.interval):
        wait = int(again.interval * _DAY)
        return replace(review, kind="relearn", remaining=0, secs=wait), leeched
    return review, leeched


def _review_nodes(cur: _Node, ctx: _Ctx) -> dict[Rating, _Node]:
    st = ctx.states

    def passing(item: ItemState, floor: int) -> int:
        minimum = max(_min_fuzz_interval(item.interval, cur.days, ctx.max_ivl), floor)
        lo, hi = ctx.bounds(minimum)
        return ctx.fuzz(item.interval, lo, hi)

    hard = passing(st.hard, 1)
    good = passing(st.good, hard + 1)
    easy = passing(st.easy, good + 1)
    again, _ = _lapse_nodes(cur, ctx)
    return {
        Rating.AGAIN: again,
        Rating.HARD: replace(
            cur, memory=st.hard.memory, days=hard, ease=max(cur.ease + _EASE_HARD, _MIN_EASE)
        ),
        Rating.GOOD: replace(cur, memory=st.good.memory, days=good),
        Rating.EASY: replace(cur, memory=st.easy.memory, days=easy, ease=cur.ease + _EASE_EASY),
    }


def _relearn_graduate(cur: _Node, rating: Rating, ctx: _Ctx, *, remaining: int) -> _Node:
    """Relearning with no step left: back to review, or a sub-day wait if FSRS asks."""
    item = ctx.states.of(rating)
    lo, hi = ctx.bounds(1)
    days = ctx.fuzz(float(max(_round_half_up(item.interval), 1)), lo, hi)
    if ctx.short_term_ok(ctx.relearn_steps, item.interval):
        wait = int(item.interval * _DAY)
        return replace(cur, memory=item.memory, remaining=remaining, secs=wait, days=days)
    return replace(cur, kind="review", memory=item.memory, days=days, remaining=0, secs=0)


def _relearn_nodes(cur: _Node, ctx: _Ctx) -> dict[Rating, _Node]:
    st = ctx.states
    steps = ctx.relearn_steps
    n_steps = len(steps)
    out: dict[Rating, _Node] = {}
    again_delay = steps.again()
    if again_delay is not None:
        days = max(_round_half_up(st.again.interval), 1)
        out[Rating.AGAIN] = replace(
            cur, memory=st.again.memory, remaining=n_steps, secs=again_delay, days=days
        )
    else:
        item = st.again
        lo, hi = ctx.bounds(1)
        days = ctx.fuzz(float(max(_round_half_up(item.interval), 1)), lo, hi)
        if ctx.short_term_ok(steps, item.interval):
            out[Rating.AGAIN] = replace(
                cur,
                memory=item.memory,
                remaining=n_steps,
                secs=int(item.interval * _DAY),
                days=days,
            )
        else:
            out[Rating.AGAIN] = replace(
                cur, kind="review", memory=item.memory, days=days, remaining=0, secs=0
            )
    hard_delay = steps.hard(cur.remaining)
    if hard_delay is not None:
        out[Rating.HARD] = replace(cur, memory=st.hard.memory, secs=hard_delay)
    else:
        out[Rating.HARD] = _relearn_graduate(cur, Rating.HARD, ctx, remaining=cur.remaining)
    good_delay = steps.good(cur.remaining)
    if good_delay is not None:
        out[Rating.GOOD] = replace(
            cur,
            memory=st.good.memory,
            remaining=steps.remaining_for_good(cur.remaining),
            secs=good_delay,
        )
    else:
        out[Rating.GOOD] = _relearn_graduate(
            cur, Rating.GOOD, ctx, remaining=steps.remaining_for_good(cur.remaining)
        )
    out[Rating.EASY] = replace(
        cur, kind="review", memory=st.easy.memory, days=_easy_days(ctx), remaining=0, secs=0
    )
    return out


# --- Reading and writing card states ----------------------------------------------------


def _check_state(state: CardState) -> None:
    """Reject states whose ``qu`` and ``due`` do not fit each other (no silent repair)."""
    if state.ty not in tuple(CardType):
        raise ValueError(f"unknown card type {state.ty}")
    if state.ty == CardType.NEW:
        if state.qu != Queue.NEW or not (state.due is None or isinstance(state.due, int)):
            raise ValueError("a new card needs qu 0 and an integer position")
        return
    if state.ty in (CardType.LEARNING, CardType.RELEARNING):
        learn_ok = state.qu == Queue.LEARNING and isinstance(state.due, int)
        day_ok = state.qu == Queue.DAY_LEARN and isinstance(state.due, str)
        if not (learn_ok or day_ok):
            raise ValueError("a learning card needs qu 1 with epoch due or qu 3 with a date")
    elif state.qu != Queue.REVIEW or not isinstance(state.due, str):
        raise ValueError("a review card needs qu 2 and a date due")
    if state.s is None or state.d is None:
        raise ValueError("an FSRS card that is not new needs a memory state (s, d)")
    if not (state.s > 0 and math.isfinite(state.s) and math.isfinite(state.d)):
        raise ValueError("memory state must be positive and finite")


def _elapsed_days(state: CardState, today: dt.date, cfg: SchedConfig) -> int:
    """Whole days since the last review, counted in rollover days like Anki does."""
    if state.ty == CardType.NEW:
        return 0
    if state.lrt is not None:
        return max(0, cfg.next_day_start_epoch(today) - state.lrt) // _DAY
    if state.ty == CardType.REVIEW and isinstance(state.due, str):
        due = dt.date.fromisoformat(state.due)
        return max(0, (today - due).days + state.ivl)
    return 0


def _current_node(state: CardState, ctx_steps: _Steps) -> _Node:
    memory = None if state.s is None or state.d is None else MemoryState(state.s, state.d)
    if state.ty == CardType.NEW:
        return _Node("learn", None, remaining=len(ctx_steps), lapses=state.lapses)
    if state.ty == CardType.LEARNING:
        return _Node("learn", memory, remaining=state.left, ease=state.fac, lapses=state.lapses)
    ease = max(state.fac, _MIN_EASE)
    if state.ty == CardType.REVIEW:
        return _Node("review", memory, days=state.ivl, ease=ease, lapses=state.lapses)
    return _Node(
        "relearn", memory, remaining=state.left, days=state.ivl, ease=ease, lapses=state.lapses
    )


def _fq_of(state: CardState) -> str:
    return {
        Queue.NEW: FQ_NEW,
        Queue.LEARNING: FQ_LEARN,
        Queue.DAY_LEARN: FQ_DAY,
        Queue.REVIEW: FQ_REVIEW,
    }[Queue(state.qu)]


def _resolve(secs: int, until_rollover: int) -> tuple[bool, int]:
    """Anki ``maybe_as_days``: a wait that passes the day end becomes whole days."""
    if secs >= until_rollover:
        return True, (secs - until_rollover) // _DAY + 1
    return False, secs


def _revlog_ivl(node: _Node, until_rollover: int) -> int:
    if node.kind == "review":
        return node.days
    is_days, value = _resolve(node.secs, until_rollover)
    return value if is_days else -value


def _learn_wait(seed: int | None, secs: int) -> int:
    """Learning wait plus up to 25 percent (at most 5 minutes), like Anki. No seed, no fuzz."""
    if seed is None:
        return secs
    upper = secs + min(int(secs * 0.25), 300)
    if secs >= upper:
        return secs
    return random.Random(seed).randrange(secs, upper)


def format_interval(secs: int, collapse_secs: int = _COLLAPSE_SECS) -> str:
    """Short label of an interval in seconds, like Anki's answer buttons: ``<10m``, ``4d``.

    A temporary home: ``sched/labels.py`` of the sm2 lane takes over once it is merged.
    """
    if secs <= 0:
        return "(end)"

    def num(x: float) -> str:
        return f"{x:.1f}".rstrip("0").rstrip(".")

    year = 365 * _DAY
    month = year / 12
    if secs < 60:
        text = f"{secs}s"
    elif secs < 3600:
        text = f"{_round_half_up(secs / 60)}m"
    elif secs < _DAY:
        text = f"{num(_round_half_up(secs / 360) / 10)}h"
    elif secs < month:
        text = f"{_round_half_up(secs / _DAY)}d"
    elif secs < year:
        text = f"{num(_round_half_up(secs / month * 10) / 10)}mo"
    else:
        text = f"{num(_round_half_up(secs / year * 10) / 10)}y"
    return f"<{text}" if secs < collapse_secs else text


class Fsrs6Scheduler:
    """The ``Scheduler`` of the FSRS-6 algorithm (``rev.sched`` is ``fsrs6``)."""

    name = SCHED_FSRS6

    def _prepare(
        self,
        state: CardState,
        now_epoch: int,
        today: dt.date,
        cfg: SchedConfig,
        fuzz_seed: int | None,
    ) -> tuple[Fsrs6Model, _Ctx, _Node, int, int]:
        _check_state(state)
        elapsed = _elapsed_days(state, today, cfg)
        memory = None if state.ty == CardType.NEW else MemoryState(state.s or 0.0, state.d or 0.0)
        try:
            model = _model_for(tuple(cfg.fsrs_params))
            states = model.next_states(memory, cfg.desired_retention, elapsed)
        except (OverflowError, ZeroDivisionError) as exc:
            # Absurd but finite parameters must not leak arithmetic errors (contract: ValueError).
            raise ValueError("FSRS parameters give a number out of range") from exc
        use_fuzz = fuzz_seed is not None and not cfg.disable_fuzz
        ctx = _Ctx(
            cfg=cfg,
            states=states,
            steps=_Steps(cfg.learn_steps_min),
            relearn_steps=_Steps(cfg.relearn_steps_min),
            allow_short_term=allows_short_term(cfg.fsrs_params),
            fuzz_factor=random.Random(fuzz_seed).random() if use_fuzz else None,
            max_ivl=cfg.max_interval_days,
        )
        cur = _current_node(state, ctx.steps)
        until = max(0, cfg.next_day_start_epoch(today) - now_epoch)
        return model, ctx, cur, elapsed, until

    @staticmethod
    def _nodes(cur: _Node, ctx: _Ctx) -> dict[Rating, _Node]:
        if cur.kind == "learn":
            return _learn_nodes(cur, ctx)
        if cur.kind == "relearn":
            return _relearn_nodes(cur, ctx)
        return _review_nodes(cur, ctx)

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
        rating = Rating(rating)
        model, ctx, cur, elapsed, until = self._prepare(state, now_epoch, today, cfg, fuzz_seed)
        node = self._nodes(cur, ctx)[rating]
        assert node.memory is not None

        leeched = False
        if cur.kind == "review" and rating == Rating.AGAIN:
            _, leeched = _lapse_nodes(cur, ctx)
        is_lapse = cur.kind == "review" and rating == Rating.AGAIN
        seed = None if cfg.disable_fuzz else fuzz_seed

        ty, qu, due, ivl, fac, left = self._write(node, state, now_epoch, today, until, seed)
        new_state = CardState(
            ty=ty,
            qu=qu,
            due=due,
            ivl=ivl,
            fac=fac,
            left=left,
            s=_round_places(node.memory.stability, _S_PLACES),
            d=_round_places(node.memory.difficulty, _D_PLACES),
            reps=state.reps + 1,
            lapses=state.lapses + (1 if is_lapse else 0),
            lrt=now_epoch,
            odue=0,
            pos=state.due if state.ty == CardType.NEW and isinstance(state.due, int) else state.pos,
            dr=_round_places(cfg.desired_retention, _DR_PLACES),
            dec=_round_places(decay_of(cfg.fsrs_params), _DEC_PLACES),
        )
        rev_extra: dict[str, object] = {
            "rk": int(self._rev_kind(state)),
            "fq": _fq_of(state),
            "ivl": _revlog_ivl(node, until),
            "lastivl": self._last_ivl(state, cur, ctx, until),
            "fac": _revlog_fac(node.memory.difficulty),
            "rr": None
            if state.ty == CardType.NEW
            else round(model.retrievability(elapsed, state.s or S_MIN), 4),
            "sched": self.name,
        }
        if leeched:
            rev_extra["lk"] = 2 if cfg.leech_suspend else 1
        return AnswerResult(new_state, new_state.to_after(), rev_extra, self._label(node, until))

    def preview_intervals(
        self, state: CardState, now_epoch: int, today: dt.date, cfg: SchedConfig
    ) -> dict[Rating, str]:
        _, ctx, cur, _, until = self._prepare(state, now_epoch, today, cfg, None)
        nodes = self._nodes(cur, ctx)
        return {rating: self._label(nodes[rating], until) for rating in Rating}

    @staticmethod
    def _label(node: _Node, until: int) -> str:
        if node.kind == "review":
            return format_interval(node.days * _DAY)
        is_days, value = _resolve(node.secs, until)
        return format_interval(value * _DAY if is_days else value)

    @staticmethod
    def _rev_kind(state: CardState) -> int:
        if state.ty == CardType.REVIEW:
            return RevKind.REVIEW
        if state.ty == CardType.RELEARNING:
            return RevKind.RELEARNING
        return RevKind.LEARNING

    @staticmethod
    def _last_ivl(state: CardState, cur: _Node, ctx: _Ctx, until: int) -> int:
        if state.ty == CardType.NEW:
            return 0
        if state.ty == CardType.REVIEW:
            return state.ivl
        steps = ctx.steps if state.ty == CardType.LEARNING else ctx.relearn_steps
        secs = steps.current(cur.remaining)
        is_days, value = _resolve(secs, until)
        return value if is_days else -value

    @staticmethod
    def _write(
        node: _Node,
        state: CardState,
        now_epoch: int,
        today: dt.date,
        until: int,
        seed: int | None,
    ) -> tuple[int, int, int | str, int, int, int]:
        """Return ``(ty, qu, due, ivl, fac, left)`` of a node."""
        if node.kind == "review":
            due = (today + dt.timedelta(days=node.days)).isoformat()
            return CardType.REVIEW, Queue.REVIEW, due, node.days, node.ease, 0
        ty = CardType.LEARNING if node.kind == "learn" else CardType.RELEARNING
        ivl = state.ivl if node.kind == "learn" else node.days
        fac = state.fac if node.kind == "learn" else node.ease
        if state.ty == CardType.NEW:
            fac = 0
        is_days, value = _resolve(node.secs, until)
        if is_days:
            due = (today + dt.timedelta(days=value)).isoformat()
            return ty, Queue.DAY_LEARN, due, ivl, fac, node.remaining
        return ty, Queue.LEARNING, now_epoch + _learn_wait(seed, value), ivl, fac, node.remaining


def _revlog_fac(difficulty: float) -> int:
    """``rev.fac`` under FSRS: the difficulty as an ease-like permille (contract 6.4 rule 3b)."""
    return _round_half_up(((difficulty - 1.0) / 9.0 + 0.1) * 1000.0)
