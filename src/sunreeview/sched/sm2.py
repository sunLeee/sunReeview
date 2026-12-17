"""SM-2 scheduler: Anki v3 behaviour for new, learning, review and relearning cards.

Ported from Anki (commit d0d3522) rslib/src/scheduler/states/{learning,relearning,review,
steps,fuzz,normal,mod}.rs, answering/{mod,learning,relearning,review,revlog,current}.rs and
timing.rs. Intervals are computed with single precision (``f32``) like the original, so
the results agree at rounding boundaries.

Not ported, on purpose: FSRS (``sched/fsrs6.py``), filtered decks, the load balancer and the
early-review branch (it needs a filtered deck: in a normal deck a card that is not due yet is
treated as due today, as Anki does). Fuzz uses ``random.Random(fuzz_seed)`` instead of Anki's
ChaCha generator, so fuzzed values differ from Anki's. They are never compared with it.

A ``CardState`` is read as follows. ``ty`` 1 and 3 (learning, relearning) keep the remaining
step count in ``left`` (contract 6.4 rule 3a; only ``left % 1000`` is read) and their ``ivl``
is the review interval to return to. ``fac`` is the ease in permille.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from dataclasses import dataclass, replace

from sunreeview.sched import daycount
from sunreeview.sched.f32 import f32, round_half_away
from sunreeview.sched.labels import interval_label
from sunreeview.sched.types import (
    FQ_DAY,
    FQ_LEARN,
    FQ_NEW,
    FQ_REVIEW,
    SCHED_SM2,
    AnswerResult,
    CardState,
    CardType,
    Queue,
    Rating,
    RevKind,
    SchedConfig,
)

_DAY = 86_400
MINIMUM_EASE = 1300
EASE_AGAIN_DELTA = -200
EASE_HARD_DELTA = -150
EASE_EASY_DELTA = 150
_ALMOST_ONE = 1.0 - 2.0**-24  # the largest f32 below 1.0
_U32_MAX = 2**32 - 1


# ---------------------------------------------------------------------------
# Learning steps (states/steps.rs)
# ---------------------------------------------------------------------------


def _to_secs(minutes: float) -> int:
    return int(f32(f32(minutes) * 60.0))


def _maybe_round_in_days(secs: int) -> int:
    """Past one day, round to whole days so the result does not depend on the time of day."""
    if secs > _DAY:
        return round_half_away(f32(secs / _DAY)) * _DAY
    return secs


class _Steps:
    """The learning steps of one phase (learning or relearning), in minutes."""

    def __init__(self, minutes: tuple[float, ...]) -> None:
        self.secs = tuple(_to_secs(m) for m in minutes)

    def __len__(self) -> int:
        return len(self.secs)

    def _index(self, remaining: int) -> int:
        total = len(self.secs)
        return min(max(total - remaining % 1000, 0), max(total - 1, 0))

    def _at(self, index: int) -> int | None:
        return self.secs[index] if index < len(self.secs) else None

    def again_delay(self) -> int | None:
        return self._at(0)

    def hard_delay(self, remaining: int) -> int | None:
        index = self._index(remaining)
        current = self._at(index)
        if current is None and self.secs:
            current = self.secs[0]
        if current is None:
            return None
        if index != 0:
            return current
        following = self._at(1)
        if following is not None:  # the average of the first (again) and second (good) step
            return _maybe_round_in_days((current + following) // 2)
        # 50 percent more than the step, but at most one day more
        return _maybe_round_in_days(min(current * 3 // 2, current + _DAY))

    def good_delay(self, remaining: int) -> int | None:
        return self._at(self._index(remaining) + 1)

    def current_delay(self, remaining: int) -> int:
        return self._at(self._index(remaining)) or 0

    def remaining_for_good(self, remaining: int) -> int:
        return max(len(self.secs) - (self._index(remaining) + 1), 0)

    def remaining_for_failed(self) -> int:
        return len(self.secs)


# ---------------------------------------------------------------------------
# Fuzz (states/fuzz.rs)
# ---------------------------------------------------------------------------

_FUZZ_RANGES = ((2.5, 7.0, 0.15), (7.0, 20.0, 0.1), (20.0, 3.4028235e38, 0.05))


def _fuzz_delta(interval: float) -> float:
    if interval < 2.5:
        return 0.0
    delta = 1.0
    for start, end, factor in _FUZZ_RANGES:
        delta = f32(delta + f32(f32(factor) * max(f32(min(interval, end) - start), 0.0)))
    return delta


def _fuzz_bounds(interval: float) -> tuple[int, int]:
    delta = _fuzz_delta(interval)
    return (
        max(0, round_half_away(f32(interval - delta))),
        max(0, round_half_away(f32(interval + delta))),
    )


def _constrained_fuzz_bounds(interval: float, minimum: int, maximum: int) -> tuple[int, int]:
    minimum = min(minimum, maximum)
    interval = min(max(interval, float(minimum)), float(maximum))
    lower, upper = _fuzz_bounds(interval)
    lower = min(max(lower, minimum), maximum)
    upper = min(max(upper, minimum), maximum)
    if upper == lower and 2 < upper < maximum:
        upper = lower + 1
    return lower, upper


# ---------------------------------------------------------------------------
# Context and internal states
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Ctx:
    cfg: SchedConfig
    steps: _Steps
    relearn_steps: _Steps
    fuzz_factor: float | None

    def min_and_max(self, minimum: int) -> tuple[int, int]:
        """The bounds of a review interval: at least 1 and at most the configured maximum."""
        maximum = max(self.cfg.max_interval_days, 1)
        return min(max(minimum, 1), maximum), maximum

    def with_fuzz(self, interval: float, minimum: int, maximum: int) -> int:
        if self.fuzz_factor is None:
            return min(max(round_half_away(interval), minimum), maximum)
        lower, upper = _constrained_fuzz_bounds(interval, minimum, maximum)
        spread = f32(self.fuzz_factor * f32(float(1 + upper - lower)))
        return math.floor(f32(lower + spread))

    def constrain(self, interval: float, minimum: int, *, fuzz: bool = True) -> int:
        interval = f32(interval * f32(self.cfg.interval_modifier))
        low, high = self.min_and_max(minimum)
        if fuzz:
            return self.with_fuzz(interval, low, high)
        return min(max(round_half_away(interval), low), high)


@dataclass(frozen=True, slots=True)
class _Learn:
    remaining: int
    secs: int  # the delay of the step the card is on (before) or goes to (after)


@dataclass(frozen=True, slots=True)
class _Review:
    days: int
    ease: int  # permille
    lapses: int
    leeched: bool = False


@dataclass(frozen=True, slots=True)
class _Next:
    """A state after an answer. ``learn`` is set for learning and relearning, ``review`` for
    review and relearning. ``kind`` is the card type."""

    kind: CardType
    learn: _Learn | None = None
    review: _Review | None = None

    def interval_secs(self) -> int | None:
        """The delay in seconds of an intraday step, or None when the interval is in days."""
        return self.learn.secs if self.learn is not None else None


def _leech_met(lapses: int, threshold: int) -> bool:
    """True at the threshold and then at every half threshold (rounded up) after it."""
    if threshold <= 0:
        return False
    half = max(math.ceil(threshold / 2), 1)
    return lapses >= threshold and (lapses - threshold) % half == 0


def _ease_f32(permille: int) -> float:
    return f32(f32(float(permille)) / 1000.0)


def _graduate(ctx: _Ctx, days: float) -> _Next:
    """A learning card that leaves the steps with ``days`` as its interval."""
    low, high = ctx.min_and_max(1)
    interval = ctx.with_fuzz(float(max(round_half_away(days), 1)), low, high)
    review = _Review(days=interval, ease=ctx.cfg.starting_ease, lapses=0)
    return _Next(CardType.REVIEW, review=review)


# ---------------------------------------------------------------------------
# Transitions (states/learning.rs, relearning.rs, review.rs)
# ---------------------------------------------------------------------------


def _learn_next(ctx: _Ctx, remaining: int) -> dict[Rating, _Next]:
    """Answers of a learning card. A new card acts like a learning card on its first step."""
    steps = ctx.steps
    graduating = float(ctx.cfg.graduating_interval_days)

    again_delay = steps.again_delay()
    if again_delay is not None:
        again = _Next(CardType.LEARNING, learn=_Learn(steps.remaining_for_failed(), again_delay))
    else:
        again = _graduate(ctx, graduating)

    hard_delay = steps.hard_delay(remaining)
    if hard_delay is not None:
        hard = _Next(CardType.LEARNING, learn=_Learn(remaining, hard_delay))
    else:
        hard = _graduate(ctx, graduating)

    good_delay = steps.good_delay(remaining)
    if good_delay is not None:
        good = _Next(
            CardType.LEARNING, learn=_Learn(steps.remaining_for_good(remaining), good_delay)
        )
    else:
        good = _graduate(ctx, graduating)

    low, high = ctx.min_and_max(1)
    easy_days = ctx.with_fuzz(float(ctx.cfg.easy_interval_days), low, high)
    easy = _Next(
        CardType.REVIEW, review=_Review(days=easy_days, ease=ctx.cfg.starting_ease, lapses=0)
    )
    return {Rating.AGAIN: again, Rating.HARD: hard, Rating.GOOD: good, Rating.EASY: easy}


def _failing_interval(ctx: _Ctx, review: _Review) -> int:
    """The review interval after a lapse: ``lapse_new_interval`` of the old, at least 1."""
    low, high = ctx.min_and_max(ctx.cfg.min_interval_days)
    scaled = f32(float(max(review.days, 1)) * f32(ctx.cfg.lapse_new_interval))
    return max(round_half_away(float(ctx.with_fuzz(scaled, low, high))), 1)


def _review_next(ctx: _Ctx, review: _Review, days_late: int) -> dict[Rating, _Next]:
    cfg = ctx.cfg

    # again: a lapse
    lapses = review.lapses + 1
    again_review = _Review(
        days=_failing_interval(ctx, review),
        ease=max(review.ease + EASE_AGAIN_DELTA, MINIMUM_EASE),
        lapses=lapses,
        leeched=_leech_met(lapses, cfg.leech_threshold),
    )
    relearn_delay = ctx.relearn_steps.again_delay()
    if relearn_delay is not None:
        again = _Next(
            CardType.RELEARNING,
            learn=_Learn(ctx.relearn_steps.remaining_for_failed(), relearn_delay),
            review=again_review,
        )
    else:
        again = _Next(CardType.REVIEW, review=again_review)

    # hard, good and easy each depend on the previous one
    current = f32(float(max(review.days, 1)))
    late = f32(float(max(days_late, 0)))
    ease = _ease_f32(review.ease)
    hard_factor = f32(cfg.hard_interval)
    hard_minimum = 0 if hard_factor <= 1.0 else review.days + 1
    hard_days = ctx.constrain(f32(current * hard_factor), hard_minimum)
    good_minimum = review.days + 1 if hard_factor <= 1.0 else hard_days + 1
    good_days = ctx.constrain(f32(f32(current + f32(late / 2.0)) * ease), good_minimum)
    easy_days = ctx.constrain(
        f32(f32(f32(current + late) * ease) * f32(cfg.easy_bonus)), good_days + 1
    )
    return {
        Rating.AGAIN: again,
        Rating.HARD: _Next(
            CardType.REVIEW,
            review=replace(
                review, days=hard_days, ease=max(review.ease + EASE_HARD_DELTA, MINIMUM_EASE)
            ),
        ),
        Rating.GOOD: _Next(CardType.REVIEW, review=replace(review, days=good_days)),
        Rating.EASY: _Next(
            CardType.REVIEW,
            review=replace(review, days=easy_days, ease=review.ease + EASE_EASY_DELTA),
        ),
    }


def _relearn_next(ctx: _Ctx, learn: _Learn, review: _Review) -> dict[Rating, _Next]:
    steps = ctx.relearn_steps
    remaining = learn.remaining

    # a failed relearning card goes back to the first step, keeping the lapse interval
    again_delay = steps.again_delay()
    again_review = replace(review, days=_failing_interval(ctx, review))
    if again_delay is not None:
        again = _Next(
            CardType.RELEARNING,
            learn=_Learn(steps.remaining_for_failed(), again_delay),
            review=again_review,
        )
    else:
        again = _Next(CardType.REVIEW, review=review)  # Anki keeps the review state as it is

    hard_delay = steps.hard_delay(remaining)
    if hard_delay is not None:
        hard = _Next(CardType.RELEARNING, learn=_Learn(remaining, hard_delay), review=review)
    else:
        hard = _Next(CardType.REVIEW, review=review)

    good_delay = steps.good_delay(remaining)
    if good_delay is not None:
        good = _Next(
            CardType.RELEARNING,
            learn=_Learn(steps.remaining_for_good(remaining), good_delay),
            review=review,
        )
    else:
        good = _Next(CardType.REVIEW, review=review)

    easy = _Next(CardType.REVIEW, review=replace(review, days=review.days + 1))
    return {Rating.AGAIN: again, Rating.HARD: hard, Rating.GOOD: good, Rating.EASY: easy}


# ---------------------------------------------------------------------------
# Reading a CardState
# ---------------------------------------------------------------------------


def _check_state(state: CardState) -> None:
    ty, qu, due = state.ty, state.qu, state.due
    if ty == CardType.NEW:
        ok = qu == Queue.NEW and (due is None or isinstance(due, int))
    elif ty == CardType.REVIEW:
        ok = qu == Queue.REVIEW and isinstance(due, str)
    elif ty in (CardType.LEARNING, CardType.RELEARNING):
        ok = (qu == Queue.LEARNING and isinstance(due, int) and not isinstance(due, bool)) or (
            qu == Queue.DAY_LEARN and isinstance(due, str)
        )
    else:
        ok = False
    if not ok:
        raise ValueError(f"inconsistent card state: ty={ty} qu={qu} due={due!r}")
    if ty in (CardType.REVIEW, CardType.RELEARNING) and (state.fac <= 0 or state.ivl < 0):
        raise ValueError(f"a graduated card needs fac > 0 and ivl >= 0: fac={state.fac}")
    if state.left < 0:
        raise ValueError("left must not be negative")


def _fq(state: CardState) -> str:
    if state.ty == CardType.NEW:
        return FQ_NEW
    return {Queue.LEARNING: FQ_LEARN, Queue.DAY_LEARN: FQ_DAY}.get(Queue(state.qu), FQ_REVIEW)


def _fuzz_factor(cfg: SchedConfig, fuzz_seed: int | None) -> float | None:
    if fuzz_seed is None or cfg.disable_fuzz:
        return None
    return min(f32(random.Random(fuzz_seed).random()), _ALMOST_ONE)


def _make_ctx(cfg: SchedConfig, fuzz_seed: int | None) -> _Ctx:
    return _Ctx(
        cfg=cfg,
        steps=_Steps(cfg.learn_steps_min),
        relearn_steps=_Steps(cfg.relearn_steps_min),
        fuzz_factor=_fuzz_factor(cfg, fuzz_seed),
    )


def _next_states(
    state: CardState, today: dt.date, ctx: _Ctx
) -> tuple[dict[Rating, _Next], RevKind]:
    """The four answers of ``state`` and the revlog kind of an answer to it."""
    _check_state(state)
    if state.ty == CardType.NEW:
        return _learn_next(ctx, ctx.steps.remaining_for_failed()), RevKind.LEARNING
    if state.ty == CardType.LEARNING:
        return _learn_next(ctx, state.left % 1000), RevKind.LEARNING
    review = _Review(days=state.ivl, ease=state.fac, lapses=state.lapses)
    if state.ty == CardType.RELEARNING:
        learn = _Learn(state.left % 1000, 0)
        return _relearn_next(ctx, learn, review), RevKind.RELEARNING
    # In a normal deck a card that is not due yet counts as due today (Anki current.rs).
    assert isinstance(state.due, str)
    days_late = max(-daycount.days_until(state.due, today), 0)
    return _review_next(ctx, review, days_late), RevKind.REVIEW


def _intraday_or_days(secs: int, until_rollover: int) -> tuple[bool, int]:
    """(is_intraday, value): a delay past the day boundary becomes a number of days."""
    if secs >= until_rollover:
        return False, (secs - until_rollover) // _DAY + 1
    return True, secs


def _label_secs(nxt: _Next, until_rollover: int) -> int:
    secs = nxt.interval_secs()
    if secs is not None:
        intraday, value = _intraday_or_days(secs, until_rollover)
        return value if intraday else value * _DAY
    assert nxt.review is not None
    return nxt.review.days * _DAY


def _current_revlog_ivl(state: CardState, ctx: _Ctx, until_rollover: int) -> int:
    """The signed revlog interval of the state before the answer (0 for a new card)."""
    if state.ty == CardType.NEW:
        return 0
    if state.ty == CardType.REVIEW:
        return state.ivl
    steps = ctx.steps if state.ty == CardType.LEARNING else ctx.relearn_steps
    intraday, value = _intraday_or_days(steps.current_delay(state.left % 1000), until_rollover)
    return -value if intraday else value


# ---------------------------------------------------------------------------
# The scheduler
# ---------------------------------------------------------------------------


class Sm2Scheduler:
    """The SM-2 ``Scheduler`` (``rev.sched`` is ``sm2``)."""

    name = SCHED_SM2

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
        ctx = _make_ctx(cfg, fuzz_seed)
        choices, rev_kind = _next_states(state, today, ctx)
        nxt = choices[Rating(rating)]
        until_rollover = daycount.secs_until_rollover(now_epoch, today, cfg)

        reps = state.reps + 1
        lapses = state.lapses + (1 if state.ty == CardType.REVIEW and rating == Rating.AGAIN else 0)
        pos = state.pos
        if state.ty == CardType.NEW and isinstance(state.due, int):
            pos = state.due  # remember the original new position (Anki original_position)

        if nxt.kind == CardType.REVIEW:
            assert nxt.review is not None
            qu = Queue.REVIEW
            due: int | str = daycount.due_date(today, nxt.review.days)
            ivl, fac, left = nxt.review.days, nxt.review.ease, 0
            ivl_signed = nxt.review.days
        else:
            assert nxt.learn is not None
            intraday, value = _intraday_or_days(nxt.learn.secs, until_rollover)
            if intraday:
                qu = Queue.LEARNING
                due = now_epoch + _fuzzed_learning_secs(nxt.learn.secs, fuzz_seed, cfg)
                ivl_signed = -nxt.learn.secs
            else:
                qu = Queue.DAY_LEARN
                due = daycount.due_date(today, value)
                ivl_signed = value
            left = nxt.learn.remaining
            if nxt.kind == CardType.RELEARNING:
                assert nxt.review is not None
                ivl, fac = nxt.review.days, nxt.review.ease
            else:
                ivl, fac = state.ivl, state.fac

        new_state = CardState(
            ty=nxt.kind,
            qu=qu,
            due=due,
            ivl=ivl,
            fac=fac,
            left=left,
            s=None,
            d=None,
            reps=reps,
            lapses=lapses,
            lrt=now_epoch,
            odue=0,
            pos=pos,
            dr=None,
            dec=None,
        )

        # rev.fac is the ease after the answer for graduated cards and 0 while learning
        rev_fac = nxt.review.ease if nxt.review is not None else 0
        rev_extra: dict[str, object] = {
            "rk": int(rev_kind),
            "fq": _fq(state),
            "ivl": ivl_signed,
            "lastivl": _current_revlog_ivl(state, ctx, until_rollover),
            "fac": rev_fac,
            "rr": None,
            "sched": SCHED_SM2,
        }
        if nxt.review is not None and nxt.review.leeched:
            rev_extra["lk"] = 2 if cfg.leech_suspend else 1

        label = interval_label(_label_secs(nxt, until_rollover))
        return AnswerResult(new_state, new_state.to_after(), rev_extra, label)

    def preview_intervals(
        self, state: CardState, now_epoch: int, today: dt.date, cfg: SchedConfig
    ) -> dict[Rating, str]:
        ctx = _make_ctx(cfg, None)
        choices, _ = _next_states(state, today, ctx)
        until_rollover = daycount.secs_until_rollover(now_epoch, today, cfg)
        return {
            Rating(r): interval_label(_label_secs(choices[Rating(r)], until_rollover))
            for r in Rating
        }


def _fuzzed_learning_secs(secs: int, fuzz_seed: int | None, cfg: SchedConfig) -> int:
    """Add up to 25 percent to a learning delay, at most 5 minutes (Anki learning.rs)."""
    if fuzz_seed is None or cfg.disable_fuzz:
        return secs
    upper_exclusive = secs + math.floor(min(f32(secs * 0.25), 300.0))
    if secs >= upper_exclusive:
        return secs
    return random.Random(fuzz_seed ^ 0x5DEECE66D).randrange(secs, upper_exclusive)


SM2 = Sm2Scheduler()
