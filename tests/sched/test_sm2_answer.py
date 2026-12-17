"""SM-2 scheduler: the core transitions. Anki parity is checked in tests/oracle/test_sm2_*.py."""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest

from sunreeview.sched.daycount import learner_today
from sunreeview.sched.sm2 import SM2
from sunreeview.sched.types import CardState, Rating, SchedConfig, Scheduler

NOW = 1_800_000_000  # 2027-01-15 08:00 UTC
CFG = SchedConfig(disable_fuzz=True)
TODAY = learner_today(NOW, CFG)
AGAIN, HARD, GOOD, EASY = Rating.AGAIN, Rating.HARD, Rating.GOOD, Rating.EASY


def review(*, ivl: int = 10, fac: int = 2500, late: int = 0, lapses: int = 0) -> CardState:
    due = (TODAY - dt.timedelta(days=late)).isoformat()
    return CardState(
        ty=2, qu=2, due=due, ivl=ivl, fac=fac, left=0, s=None, d=None, reps=5, lapses=lapses
    )


def run(state: CardState, *ratings: Rating, cfg: SchedConfig = CFG):
    result = None
    for rating in ratings:
        result = SM2.answer(state, rating, NOW, TODAY, cfg)
        state = result.new_state
    assert result is not None
    return result


def test_new_card_walks_the_learning_steps_and_graduates() -> None:
    assert isinstance(SM2, Scheduler)
    first = run(CardState.new_card(7), GOOD)
    assert (first.after["ty"], first.after["qu"], first.after["left"]) == (1, 1, 1)
    assert first.after["due"] == NOW + 600
    assert first.after["fac"] == 0 and first.after["pos"] == 7 and first.after["odue"] == 0
    assert first.rev_extra == {
        "rk": 0, "fq": "new", "ivl": -600, "lastivl": 0, "fac": 0, "rr": None, "sched": "sm2"
    }  # fmt: skip
    graduated = run(CardState.new_card(7), GOOD, GOOD)
    assert graduated.after["ty"] == 2 and graduated.after["ivl"] == 1
    assert graduated.after["fac"] == 2500 and graduated.after["left"] == 0
    assert graduated.after["due"] == "2027-01-16"
    assert graduated.rev_extra["rk"] == 0 and graduated.rev_extra["fq"] == "learn"
    assert run(CardState.new_card(0), EASY).after["ivl"] == 4


def test_button_labels_of_a_new_card_and_a_review_card() -> None:
    labels = SM2.preview_intervals(CardState.new_card(0), NOW, TODAY, CFG)
    assert list(labels.values()) == ["1m", "6m", "10m", "4d"]
    labels = SM2.preview_intervals(review(), NOW, TODAY, CFG)
    assert list(labels.values()) == ["10m", "12d", "25d", "1.1mo"]


def test_review_ratings_change_interval_and_ease() -> None:
    outcomes = [run(review(), x).after for x in (HARD, GOOD, EASY)]
    assert [(o["ivl"], o["fac"]) for o in outcomes] == [(12, 2350), (25, 2500), (33, 2650)]
    late = run(review(late=4), GOOD)  # a late card earns half of its lateness
    assert late.after["ivl"] == 30


def test_lapse_relearns_and_keeps_the_lowered_ease() -> None:
    lapse = run(review(ivl=20, lapses=2), AGAIN)
    assert (lapse.after["ty"], lapse.after["qu"], lapse.after["left"]) == (3, 1, 1)
    assert lapse.after["fac"] == 2300 and lapse.after["ivl"] == 1
    assert lapse.new_state.lapses == 3 and lapse.rev_extra["rk"] == 1
    back = run(review(ivl=20), AGAIN, GOOD)
    assert (back.after["ty"], back.after["ivl"], back.after["fac"]) == (2, 1, 2300)
    assert back.rev_extra["rk"] == 2
    floor = dataclasses.replace(review(fac=1400), lapses=0)
    assert run(floor, AGAIN).after["fac"] == 1300
    keeps = dataclasses.replace(CFG, lapse_new_interval=0.5)
    assert run(review(ivl=20), AGAIN, cfg=keeps).after["ivl"] == 10


def test_leech_is_reported_at_the_threshold_with_the_suspend_choice() -> None:
    cfg = dataclasses.replace(CFG, leech_threshold=3, leech_suspend=True)
    assert "lk" not in run(review(lapses=1), AGAIN, cfg=cfg).rev_extra
    assert run(review(lapses=2), AGAIN, cfg=cfg).rev_extra["lk"] == 2
    cfg = dataclasses.replace(cfg, leech_suspend=False)
    assert run(review(lapses=2), AGAIN, cfg=cfg).rev_extra["lk"] == 1


def test_interval_limits_apply() -> None:
    capped = dataclasses.replace(CFG, max_interval_days=15)
    assert run(review(), EASY, cfg=capped).after["ivl"] == 15
    slow = dataclasses.replace(CFG, interval_modifier=0.5, easy_bonus=1.0)
    hard, good, easy = (run(review(), x, cfg=slow).after["ivl"] for x in (HARD, GOOD, EASY))
    assert hard < good < easy  # each button is at least one day above the one before


def test_a_step_that_passes_the_rollover_becomes_a_day_learning_card() -> None:
    cfg = dataclasses.replace(CFG, learn_steps_min=(1.0, 1500.0))
    result = run(CardState.new_card(0), GOOD, cfg=cfg)
    assert (result.after["qu"], result.after["ty"]) == (3, 1)
    assert result.after["due"] == "2027-01-16" and result.next_due_label == "1d"
    # 04:00 rollover: 03:59 local still belongs to the previous day
    assert learner_today(NOW - 4 * 3600 - 1, CFG) == dt.date(2027, 1, 14)
    assert learner_today(NOW - 4 * 3600, CFG) == dt.date(2027, 1, 15)


def test_fuzz_is_seeded_and_can_be_switched_off() -> None:
    fuzzy = SchedConfig()
    state = review(ivl=100)
    plain = run(state, GOOD).after["ivl"]
    seeded = {
        SM2.answer(state, GOOD, NOW, TODAY, fuzzy, fuzz_seed=n).after["ivl"] for n in range(40)
    }
    assert len(seeded) > 3 and all(plain - 16 <= v <= plain + 16 for v in seeded)
    again = SM2.answer(state, GOOD, NOW, TODAY, fuzzy, fuzz_seed=5).after["ivl"]
    assert again == SM2.answer(state, GOOD, NOW, TODAY, fuzzy, fuzz_seed=5).after["ivl"]
    off = SM2.answer(state, GOOD, NOW, TODAY, CFG, fuzz_seed=5).after["ivl"]
    assert off == plain


def test_inconsistent_state_is_an_error() -> None:
    bad = dataclasses.replace(review(), qu=1)
    with pytest.raises(ValueError, match="inconsistent"):
        SM2.answer(bad, GOOD, NOW, TODAY, CFG)
    with pytest.raises(ValueError, match="fac"):
        SM2.answer(review(fac=0), GOOD, NOW, TODAY, CFG)
