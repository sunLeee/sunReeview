"""FSRS-6 scheduler: the reference vectors of docs/spec/fsrs6.md and the state machine.

The recorded chains come from the oracle run ``tests/oracle/test_fsrs6_parity.py``
(anki==26.11, FSRS on, default parameters, steps 1m 10m, relearning step 10m).
"""

from __future__ import annotations

import datetime as dt

import pytest

from sunreeview.sched.fsrs6 import (
    DEFAULT_PARAMS,
    Fsrs6Model,
    Fsrs6Scheduler,
    MemoryState,
    normalize_params,
)
from sunreeview.sched.types import CardState, Rating, SchedConfig, Scheduler

AGAIN, HARD, GOOD, EASY = Rating
CFG = SchedConfig(fsrs_enabled=True)
SCHED = Fsrs6Scheduler()
DAY0 = dt.date(2026, 12, 17)


def clock(cfg: SchedConfig, gap_days: int, today: dt.date) -> tuple[dt.date, int]:
    """The date after ``gap_days`` and a time ten hours before that day ends."""
    new_day = today + dt.timedelta(days=gap_days)
    return new_day, cfg.next_day_start_epoch(new_day) - 36_000


def run(
    seq: list[tuple[Rating, int]], cfg: SchedConfig = CFG, state: CardState | None = None
) -> list:
    """Answer ``(rating, days since the last answer)`` in turn. Return every AnswerResult."""
    state = state or CardState.new_card(1)
    today, results = DAY0, []
    for rating, gap in seq:
        today, now = clock(cfg, gap, today)
        result = SCHED.answer(state, rating, now, today, cfg)
        results.append(result)
        state = result.new_state
    return results


def test_conforms_to_the_scheduler_protocol() -> None:
    assert isinstance(SCHED, Scheduler)
    assert SCHED.name == "fsrs6"


def test_params_of_every_allowed_length_become_21() -> None:
    assert normalize_params(()) == DEFAULT_PARAMS
    assert len(normalize_params(DEFAULT_PARAMS[:19])) == 21
    converted = normalize_params((1.0,) * 17)
    assert len(converted) == 21 and converted[20] == 0.5  # FSRS-4.5 and 5 keep decay 0.5
    with pytest.raises(ValueError):
        normalize_params((1.0,) * 20)


def test_absurd_parameters_raise_value_error_not_arithmetic_errors() -> None:
    state = run([(EASY, 0)])[0].new_state
    for index, value in ((20, 0.0), (8, 1000.0), (14, 1e6)):
        params = list(DEFAULT_PARAMS)
        params[index] = value
        cfg = SchedConfig(fsrs_enabled=True, fsrs_params=tuple(params))
        with pytest.raises(ValueError):
            SCHED.answer(state, GOOD, 1_800_000_000, DAY0 + dt.timedelta(days=20), cfg)


def test_forgetting_curve_and_interval_agree_at_the_desired_retention() -> None:
    model = Fsrs6Model()
    assert model.retrievability(5.0, 5.0) == pytest.approx(0.9)
    assert model.next_interval(7.0, 0.9) == pytest.approx(7.0)
    assert model.next_interval(7.0, 0.8) > 7.0  # a lower target retention waits longer


def test_first_answers_match_the_reference_vectors() -> None:
    """Spec 5.2: Good, then Good again the same day, and Easy on a new card."""
    good, again_good = run([(GOOD, 0), (GOOD, 0)])
    assert (good.after["ty"], good.after["qu"], good.after["left"]) == (1, 1, 1)
    assert good.after["s"] == pytest.approx(2.3065, abs=1e-3)
    assert good.after["d"] == pytest.approx(2.118, abs=1e-3)
    assert good.rev_extra["ivl"] == -600 and good.rev_extra["fq"] == "new"
    assert (again_good.after["ty"], again_good.after["ivl"]) == (2, 2)
    assert again_good.after["s"] == pytest.approx(2.3065, abs=1e-3)  # same day Good never shrinks S
    assert again_good.after["d"] == pytest.approx(2.111, abs=1e-3)
    (easy,) = run([(EASY, 0)])
    assert (easy.after["ty"], easy.after["ivl"], easy.after["fac"]) == (2, 8, 2500)
    assert easy.after["s"] == pytest.approx(8.2956, abs=1e-3)


def test_recorded_oracle_chain_with_lapses() -> None:
    """Easy, then lapses with relearning. Values are the oracle's card after each answer."""
    seq = [(EASY, 0), (AGAIN, 8), (GOOD, 0), (AGAIN, 3), (GOOD, 0), (AGAIN, 4), (EASY, 0)]
    expected = [  # ty, ivl, left, fac, s, d
        (2, 8, 0, 2500, 8.2956, 1.0),
        (3, 1, 1, 2300, 1.3886, 7.027),
        (2, 1, 0, 2300, 1.4279, 7.015),
        (3, 1, 1, 2100, 0.4488, 9.004),
        (2, 1, 0, 2100, 0.4971, 8.99),
        (3, 1, 1, 1900, 0.2325, 9.653),
        (2, 2, 0, 1900, 0.4626, 9.522),
    ]
    for result, (ty, ivl, left, fac, s, d) in zip(run(seq), expected, strict=True):
        a = result.after
        assert (a["ty"], a["ivl"], a["left"], a["fac"]) == (ty, ivl, left, fac)
        assert a["s"] == pytest.approx(s, abs=3e-4) and a["d"] == pytest.approx(d, abs=3e-3)


def test_review_buttons_grow_with_the_rating_and_lapse_enters_relearning() -> None:
    state = run([(EASY, 0), (GOOD, 8)])[-1].new_state
    today, now = clock(CFG, 20, DAY0)
    state = CardState.from_after({**state.to_after(), "lrt": now - 20 * 86_400}, reps=2, lapses=0)
    hard, good, easy = (
        SCHED.answer(state, r, now, today, CFG).after["ivl"] for r in (HARD, GOOD, EASY)
    )
    assert state.ivl < hard < good < easy
    lapse = SCHED.answer(state, AGAIN, now, today, CFG)
    assert (lapse.after["ty"], lapse.after["qu"], lapse.after["left"]) == (3, 1, 1)
    assert lapse.after["fac"] == state.fac - 200 and lapse.new_state.lapses == 1
    assert lapse.rev_extra["rk"] == 1 and lapse.rev_extra["lastivl"] == state.ivl
    assert lapse.rev_extra["rr"] == pytest.approx(
        Fsrs6Model().retrievability(20, state.s), abs=1e-4
    )


def test_relearning_graduates_with_the_lapse_ease_and_a_day_long_step_is_day_learning() -> None:
    cfg = SchedConfig(fsrs_enabled=True, learn_steps_min=(1.0, 1440.0))
    first, second = run([(GOOD, 0), (GOOD, 1)], cfg)
    assert (first.after["qu"], first.after["due"]) == (3, "2026-12-18")  # a whole day: day learning
    assert (second.after["ty"], second.after["qu"]) == (2, 2)
    lapse, relearn_good = run([(EASY, 0), (AGAIN, 8), (GOOD, 0)])[1:]
    assert relearn_good.after["ty"] == 2 and relearn_good.after["fac"] == lapse.after["fac"]


def test_no_steps_uses_short_term_waits_below_half_a_day() -> None:
    cfg = SchedConfig(fsrs_enabled=True, learn_steps_min=(), relearn_steps_min=())
    again = run([(AGAIN, 0)], cfg)[0]
    assert (again.after["ty"], again.after["qu"]) == (1, 1)  # S 0.212 days: 5 hours
    assert again.rev_extra["ivl"] == -int(0.212 * 86_400)


def test_fuzz_needs_a_seed_and_is_repeatable() -> None:
    state = run([(EASY, 0), (GOOD, 8), (GOOD, 20)])[-1].new_state
    today, now = clock(CFG, 55, DAY0)
    args = (state, GOOD, now, today, CFG)
    plain = SCHED.answer(*args).after["ivl"]
    seeded = {SCHED.answer(*args, fuzz_seed=seed).after["ivl"] for seed in range(40)}
    assert len(seeded) > 1 and all(abs(i - plain) <= 0.1 * plain + 2 for i in seeded)
    assert SCHED.answer(*args, fuzz_seed=5) == SCHED.answer(*args, fuzz_seed=5)
    off = SchedConfig(fsrs_enabled=True, disable_fuzz=True)
    assert SCHED.answer(state, GOOD, now, today, off, fuzz_seed=5).after["ivl"] == plain


def test_leech_sets_lk_at_the_threshold() -> None:
    cfg = SchedConfig(fsrs_enabled=True, leech_threshold=2, leech_suspend=True)
    results = run([(EASY, 0), (AGAIN, 8), (GOOD, 0), (AGAIN, 3)], cfg)
    assert "lk" not in results[1].rev_extra and results[3].rev_extra["lk"] == 2


def test_preview_labels_are_pure_and_match_the_answers() -> None:
    state = CardState.new_card(1)
    today, now = clock(CFG, 0, DAY0)
    labels = SCHED.preview_intervals(state, now, today, CFG)
    assert labels == SCHED.preview_intervals(state, now, today, CFG)
    assert [labels[r] for r in Rating] == ["<1m", "<6m", "<10m", "8d"]
    assert SCHED.answer(state, GOOD, now, today, CFG).next_due_label == labels[GOOD]


def test_a_state_with_missing_memory_or_a_wrong_queue_is_refused() -> None:
    today, now = clock(CFG, 0, DAY0)
    review = run([(EASY, 0)])[0].new_state
    for broken in (
        CardState.from_after({**review.to_after(), "s": None, "d": None}),
        CardState.from_after({**review.to_after(), "qu": 1}),
    ):
        with pytest.raises(ValueError):
            SCHED.answer(broken, GOOD, now, today, CFG)


def test_memory_replay_equals_stepping() -> None:
    model = Fsrs6Model()
    state = model.step(None, 3, 0)
    state = model.step(state, 3, 2)
    assert model.memory_from_reviews([(3, 0), (3, 2)]) == state
    assert isinstance(state, MemoryState)
