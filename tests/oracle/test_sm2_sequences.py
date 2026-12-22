"""SM-2 against Anki 26.11: the same answer sequences give the same card fields (anki==26.11).

Each scenario answers one card with a list of ratings in Anki (``answer_card``) and in
``sunreeview.sched.sm2`` and compares ``ty``, ``qu``, ``ivl``, ``fac``, ``left`` and ``due``
after every answer. ``due`` is compared as a number of days from today (``qu`` 2, 3) or as
seconds from the answer (``qu`` 1, at most 2 seconds apart). The button labels before every
answer are compared too.

Between answers the test makes the card due, like time passing: an intraday learning card is
due now, a review card is due ``late`` days ago (the ``late`` of a step is part of the
scenario). The day rollover is set 12 hours from now so the test does not depend on the time.

known_diffs (documented, not hidden):
- Fuzz is off here (ANKI_TEST_MODE=1 and ``disable_fuzz``). Fuzzed values use a different
  random generator and are never compared.
- Anki's Unicode isolation marks around numbers are removed before comparing.
- Anki's "<" prefix on labels that are shorter than the learn-ahead time is not implemented.
  The test sets ``collapseTime`` to 0 in Anki so that Anki does not print it.
- Filtered decks, the load balancer and FSRS are not ported.
- ``lapses`` is counted by the event log, not by the card, so it is not compared here.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("anki.collection")

from anki.collection import Collection  # noqa: E402
from anki.scheduler_pb2 import CardAnswer  # noqa: E402

from sunreeview.sched.daycount import learner_today  # noqa: E402
from sunreeview.sched.sm2 import SM2  # noqa: E402
from sunreeview.sched.types import CardState, Rating, SchedConfig  # noqa: E402

DEFAULT_RATINGS = {1: CardAnswer.AGAIN, 2: CardAnswer.HARD, 3: CardAnswer.GOOD, 4: CardAnswer.EASY}


# Fluent wraps numbers in Unicode isolation marks.
BIDI_MARKS = {0x2068: None, 0x2069: None}


@dataclass
class Scenario:
    """Ratings (a number or a ``(rating, late_days)`` pair) and deck options."""

    steps: list[Any]
    learn: list[float] = field(default_factory=lambda: [1.0, 10.0])
    relearn: list[float] = field(default_factory=lambda: [10.0])
    grad: int = 1
    easy: int = 4
    ease: int = 2500
    easy_bonus: float = 1.3
    hard: float = 1.2
    modifier: float = 1.0
    max_ivl: int = 36500
    lapse_mult: float = 0.0
    min_ivl: int = 1


SCENARIOS = {
    "graduate-and-review": Scenario([3, 3, 3, 3, 3, 2, 4]),
    "easy-then-lapse": Scenario([4, 3, 1, 3, 3, 3]),
    "failing-in-learning": Scenario([1, 2, 3, 3, 1, 3, 2, 3, 3, 3]),
    "late-reviews": Scenario([3, 3, (3, 5), (2, 20), (4, 3), (1, 40), 3, 3]),
    "day-learning-step": Scenario([3, 3, 3, 3, 2, 3, 3], learn=[1.0, 10.0, 780.0]),
    "no-relearn-steps": Scenario(
        [4, 3, 1, 3, 1, 3], relearn=[], lapse_mult=0.5, min_ivl=3, grad=2, easy=5
    ),
    "custom-multipliers": Scenario(
        [4, 4, 3, 4, 4, 2, 3, 4],
        easy_bonus=1.5,
        modifier=0.8,
        hard=1.0,
        max_ivl=30,
        ease=2000,
    ),
    "empty-learn-steps": Scenario([3, 3, 2, 1, 3, 3], learn=[], grad=3, easy=6),
    "single-step": Scenario([2, 2, 3, 3, 3], learn=[10.0]),
    "ease-floor": Scenario(
        [4, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3, 3, 1, 3], relearn=[5.0, 15.0]
    ),
}


@pytest.fixture
def col(tmp_path: Path):
    collection = Collection(str(tmp_path / "collection.anki2"))
    try:
        yield collection
    finally:
        collection.close()


def configure(col: Collection, sc: Scenario, rollover_hour: int) -> None:
    conf = col.decks.get_config(1)
    conf["new"].update(delays=sc.learn, ints=[sc.grad, sc.easy, 0], initialFactor=sc.ease)
    conf["rev"].update(ease4=sc.easy_bonus, hardFactor=sc.hard, ivlFct=sc.modifier)
    conf["rev"]["maxIvl"] = sc.max_ivl
    conf["lapse"].update(delays=sc.relearn, mult=sc.lapse_mult, minInt=sc.min_ivl, leechFails=100)
    col.decks.update_config(conf)
    col.set_config("rollover", rollover_hour)
    col.set_config("collapseTime", 0)
    col.set_config("loadBalancerEnabled", False)


def state_of(card) -> tuple[int, int, int, int, int]:
    return card.type, card.queue, card.ivl, card.factor, card.left


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_sequence_matches_anki(col: Collection, name: str) -> None:
    sc = SCENARIOS[name]
    local = dt.datetime.now().astimezone()
    utc_offset = local.utcoffset()
    assert utc_offset is not None  # an aware datetime has an offset
    offset_min = int(utc_offset.total_seconds() // 60)
    rollover = (local.hour + 12) % 24
    configure(col, sc, rollover)

    basic = col.models.by_name("Basic")
    note = col.new_note(basic)
    note["Front"], note["Back"] = "f", "b"
    col.add_note(note, col.decks.id("Default"))

    cfg = SchedConfig(
        learn_steps_min=tuple(sc.learn),
        relearn_steps_min=tuple(sc.relearn),
        graduating_interval_days=sc.grad,
        easy_interval_days=sc.easy,
        starting_ease=sc.ease,
        easy_bonus=sc.easy_bonus,
        hard_interval=sc.hard,
        interval_modifier=sc.modifier,
        max_interval_days=sc.max_ivl,
        lapse_new_interval=sc.lapse_mult,
        min_interval_days=sc.min_ivl,
        rollover_hour=rollover,
        utc_offset_min=offset_min,
        disable_fuzz=True,
        leech_threshold=100,
    )
    card_id = 0
    ours = CardState.new_card(0)
    for i, step in enumerate(sc.steps):
        rating, late = step if isinstance(step, tuple) else (step, 0)
        now = int(time.time())
        anki_today = col.sched.today
        our_today = learner_today(now, cfg)

        # time passes: the card is due now (intraday) or `late` days ago (review, day learn)
        if i > 0:
            card = col.get_card(card_id)
            if card.queue == 1:
                card.due = now - 10
            else:
                card.due = anki_today - late
                due = (our_today - dt.timedelta(days=late)).isoformat()
                ours = dataclasses.replace(ours, due=due)
            col.update_card(card)

        queued = col.sched.get_queued_cards().cards[0]
        card_id = queued.card.id
        expected_labels = [
            text.translate(BIDI_MARKS) for text in col.sched.describe_next_states(queued.states)
        ]
        labels = SM2.preview_intervals(ours, now, our_today, cfg)
        assert [labels[Rating(r)] for r in (1, 2, 3, 4)] == expected_labels, f"labels at {i}"

        card = col.get_card(card_id)
        card.start_timer()
        col.sched.answer_card(
            col.sched.build_answer(card=card, states=queued.states, rating=DEFAULT_RATINGS[rating])
        )
        answered_at = int(time.time())
        ours = SM2.answer(ours, Rating(rating), now, our_today, cfg).new_state

        anki = col.get_card(card_id)
        got = (ours.ty, ours.qu, ours.ivl, ours.fac, ours.left)
        assert got == state_of(anki), f"{name} step {i} rating {rating}"
        if ours.qu == 1:
            assert isinstance(ours.due, int)
            assert abs((ours.due - now) - (anki.due - answered_at)) <= 2, f"due at {i}"
        else:
            assert isinstance(ours.due, str)
            ours_days = (dt.date.fromisoformat(ours.due) - our_today).days
            assert ours_days == anki.due - anki_today, f"due at {i}"
