"""FSRS-6 parity with Anki (anki==26.11, FSRS on). Dev/test only.

Each scenario is a rating sequence with the days that passed before each answer. Every step
is run twice from the same input: once by Anki's ``answer_card`` and once by
``Fsrs6Scheduler``. The input of the second run is rebuilt from Anki's card, so a one day
rounding difference at one step cannot spread to the next steps. The checks per step:

- exact: card type, queue, interval in days, remaining steps, ease factor, revlog kind,
  revlog interval, last interval and revlog factor
- close: stability and difficulty (relative tolerance ``S_TOL`` and ``D_TOL``), the wait of a
  learning card in seconds, the stored desired retention and decay

The tolerances come from the measurement in ``docs/spec/fsrs6-impl-notes.md``.
Run: ``uv run --group oracle pytest -m oracle -q tests/oracle/test_fsrs6_parity.py``.
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

pytest.importorskip("anki.collection")

from anki.cards import Card  # noqa: E402
from anki.collection import Collection  # noqa: E402
from anki.deck_config_pb2 import UpdateDeckConfigsMode  # noqa: E402
from anki.decks import UpdateDeckConfigs  # noqa: E402
from anki.scheduler_pb2 import CardAnswer  # noqa: E402

from sunreeview.sched.fsrs6 import DEFAULT_PARAMS, Fsrs6Scheduler  # noqa: E402
from sunreeview.sched.types import CardState, Rating, SchedConfig  # noqa: E402

# Stability and difficulty are compared after Anki's storage rounding (4 and 3 decimals). Anki
# computes in f32 and this code in f64, so a value can land one storage unit away. A pass needs
# the difference to be within one unit plus S_REL of the value.
S_UNIT, D_UNIT = 1e-4, 1e-3
S_REL = 1e-5
WAIT_TOL_SECS = 5  # the oracle reads the real clock between two calls

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
ANKI_RATING = {
    AGAIN: CardAnswer.AGAIN,
    HARD: CardAnswer.HARD,
    GOOD: CardAnswer.GOOD,
    EASY: CardAnswer.EASY,
}
FSRS45_DEFAULTS = (
    0.4872,
    1.4003,
    3.7145,
    13.8206,
    5.1618,
    1.2298,
    0.8975,
    0.031,
    1.6474,
    0.1367,
    1.0461,
    2.1072,
    0.0793,
    0.3246,
    1.587,
    0.2272,
    2.8755,
)


@dataclass(frozen=True)
class Scenario:
    steps: tuple[float, ...] = (1.0, 10.0)
    relearn: tuple[float, ...] = (10.0,)
    params: tuple[float, ...] = ()
    retention: float = 0.9
    leech_threshold: int = 8
    seq: tuple[tuple[int, int], ...] = field(default=())  # (rating, days since last answer)


SCENARIOS: dict[str, Scenario] = {
    "easy-then-goods": Scenario(seq=((EASY, 0), (GOOD, 8), (GOOD, 20), (GOOD, 50), (GOOD, 130))),
    "learn-graduate-same-day": Scenario(seq=((GOOD, 0), (GOOD, 0), (GOOD, 2), (HARD, 5))),
    "again-hard-in-learning": Scenario(
        seq=((AGAIN, 0), (HARD, 0), (AGAIN, 0), (GOOD, 0), (GOOD, 0), (GOOD, 1), (EASY, 3))
    ),
    "lapse-and-relearn": Scenario(
        seq=((GOOD, 0), (EASY, 0), (AGAIN, 12), (AGAIN, 0), (HARD, 0), (GOOD, 0), (GOOD, 1))
    ),
    "early-and-late-reviews": Scenario(
        seq=((EASY, 0), (GOOD, 3), (GOOD, 40), (HARD, 5), (EASY, 2), (GOOD, 90))
    ),
    "repeated-lapses": Scenario(
        leech_threshold=2,
        seq=((EASY, 0), (AGAIN, 8), (GOOD, 0), (AGAIN, 3), (GOOD, 0), (AGAIN, 4), (EASY, 0)),
    ),
    "no-steps-short-term": Scenario(
        steps=(),
        relearn=(),
        seq=((AGAIN, 0), (HARD, 0), (GOOD, 0), (GOOD, 0), (EASY, 1), (AGAIN, 6), (GOOD, 0)),
    ),
    "long-steps-day-learning": Scenario(
        steps=(1.0, 1440.0),
        relearn=(60.0, 2880.0),
        seq=((GOOD, 0), (GOOD, 1), (AGAIN, 9), (GOOD, 1)),
    ),
    "retention-80": Scenario(
        retention=0.8, seq=((GOOD, 0), (GOOD, 0), (GOOD, 3), (GOOD, 6), (HARD, 14), (AGAIN, 20))
    ),
    "params-19": Scenario(
        params=DEFAULT_PARAMS[:19], seq=((GOOD, 0), (GOOD, 0), (GOOD, 2), (AGAIN, 5), (GOOD, 0))
    ),
    "params-17": Scenario(
        params=FSRS45_DEFAULTS, seq=((EASY, 0), (GOOD, 9), (HARD, 20), (AGAIN, 30), (GOOD, 0))
    ),
    "custom-21-params": Scenario(
        params=(
            0.35,
            1.5,
            2.8,
            9.0,
            6.0,
            0.9,
            2.8,
            0.01,
            1.7,
            0.2,
            0.9,
            1.3,
            0.07,
            0.3,
            1.5,
            0.5,
            2.0,
            0.6,
            0.1,
            0.08,
            0.2,
        ),  # fmt: skip
        seq=((GOOD, 0), (EASY, 0), (GOOD, 10), (HARD, 25), (AGAIN, 40), (GOOD, 0), (GOOD, 2)),
    ),
}


@pytest.fixture
def col(tmp_path: Path):
    collection = Collection(str(tmp_path / "collection.anki2"))
    try:
        yield collection
    finally:
        collection.close()


def configure(col: Collection, sc: Scenario) -> None:
    did = col.decks.id("Default")
    info = col.decks.get_deck_configs_for_update(did)
    inner = info.all_config[0].config.config
    inner.learn_steps[:] = sc.steps
    inner.relearn_steps[:] = sc.relearn
    inner.desired_retention = sc.retention
    inner.leech_threshold = sc.leech_threshold
    if sc.params:
        # Anki clears fsrs_params_4 and _5 on save, so 17 and 19 values go into _6 as well.
        inner.fsrs_params_6[:] = sc.params
    col.decks.update_deck_configs(
        UpdateDeckConfigs(
            target_deck_id=did,
            configs=[c.config for c in info.all_config],
            mode=UpdateDeckConfigsMode.UPDATE_DECK_CONFIGS_MODE_NORMAL,
            limits=info.current_deck.limits,
            fsrs=True,
        )
    )
    basic = col.models.by_name("Basic")
    assert basic is not None
    note = col.new_note(basic)
    note["Front"], note["Back"] = "front", "back"
    col.add_note(note, did)


def rel_diff(a: float, b: float) -> float:
    return abs(a - b) / max(abs(b), 1e-9)


def run_scenario(col: Collection, sc: Scenario) -> dict[str, float]:
    """Run one scenario. Return the largest deviations. Assert exact fields on the way."""
    configure(col, sc)
    cfg = SchedConfig(
        learn_steps_min=sc.steps,
        relearn_steps_min=sc.relearn,
        fsrs_enabled=True,
        desired_retention=sc.retention,
        fsrs_params=sc.params,
        leech_threshold=sc.leech_threshold,
    )
    scheduler = Fsrs6Scheduler()
    card_id = col.sched.get_queued_cards().cards[0].card.id
    base_day = dt.date(2026, 12, 17)
    worst = {"s": 0.0, "d": 0.0, "wait": 0.0}
    leeched = False
    days_total = 0
    reps = lapses = 0
    for index, (rating, days) in enumerate(sc.seq):
        days_total += days
        card = col.get_card(card_id)
        cutoff = col.sched.day_cutoff
        if index > 0:
            card.last_review_time = cutoff - 86_400 * days - 80_000
            if card.queue == 1:
                card.due = int(time.time()) - 10
            else:
                card.due = col.sched.today
            col.update_card(card)
            card = col.get_card(card_id)
        before = to_state(card, cfg, base_day + dt.timedelta(days=days_total), reps, lapses)
        today = base_day + dt.timedelta(days=days_total)
        now = cfg.next_day_start_epoch(today) - (cutoff - int(time.time()))
        mine = scheduler.answer(before, Rating(rating), now, today, cfg)

        queued = col.sched.get_queued_cards().cards[0]
        assert queued.card.id == card_id
        card = col.get_card(card_id)
        card.start_timer()
        col.sched.answer_card(
            col.sched.build_answer(card=card, states=queued.states, rating=ANKI_RATING[rating])
        )
        theirs = col.get_card(card_id)
        where = f"step {index} rating {rating} days {days}"
        compare(mine.new_state, theirs, today, now, col, where, worst)
        compare_revlog(mine.rev_extra, col, where)
        leeched = leeched or "lk" in mine.rev_extra
        reps += 1
        lapses += 1 if (before.ty == 2 and rating == AGAIN) else 0
    assert leeched == theirs.note().has_tag("leech")
    return worst


def to_state(card: Card, cfg: SchedConfig, today: dt.date, reps: int, lapses: int) -> CardState:
    """Rebuild the scheduler input from Anki's card, with the pseudo clock of the test."""
    cutoff_now = cfg.next_day_start_epoch(today)
    memory = card.memory_state
    last = card.last_review_time
    return CardState(
        ty=card.type,
        qu=card.queue,
        due=_due_of(card, today, cutoff_now),
        ivl=card.ivl,
        fac=card.factor,
        left=card.left % 1000,
        s=memory.stability if memory else None,
        d=memory.difficulty if memory else None,
        reps=reps,
        lapses=lapses,
        lrt=None if last is None else cutoff_now - (card.col.sched.day_cutoff - last),
    )


def _due_of(card: Card, today: dt.date, next_day: int) -> int | str:
    if card.queue == 0:
        return card.due
    if card.queue == 1:
        return next_day - 40_000
    return today.isoformat()


def compare(
    mine: CardState,
    theirs: Card,
    today: dt.date,
    now: int,
    col: Collection,
    where: str,
    worst: dict,
) -> None:
    assert mine.ty == theirs.type, where
    assert mine.qu == theirs.queue, where
    assert mine.ivl == theirs.ivl, where
    assert mine.left == theirs.left % 1000, where
    assert mine.fac == theirs.factor, where
    if theirs.queue == 1:
        wait = abs((mine.due - now) - (theirs.due - int(time.time())))
        worst["wait"] = max(worst["wait"], wait)
        assert wait <= WAIT_TOL_SECS, where
    elif theirs.queue == 2:
        assert (dt.date.fromisoformat(mine.due) - today).days == theirs.due - col.sched.today, where
    memory = theirs.memory_state
    assert memory is not None, where
    ds, dd = rel_diff(mine.s, memory.stability), rel_diff(mine.d, memory.difficulty)
    worst["s"], worst["d"] = max(worst["s"], ds), max(worst["d"], dd)
    s_abs, d_abs = abs(mine.s - memory.stability), abs(mine.d - memory.difficulty)
    assert s_abs <= 1.01 * S_UNIT + S_REL * memory.stability, f"{where}: s {mine.s} {memory}"
    assert d_abs <= 1.01 * D_UNIT + S_REL * memory.difficulty, f"{where}: d {mine.d} {memory}"
    assert theirs.desired_retention == pytest.approx(mine.dr, abs=1e-6), where
    assert theirs.decay == pytest.approx(mine.dec, abs=1e-6), where


def compare_revlog(rev_extra: dict, col: Collection, where: str) -> None:
    kind, ivl, last_ivl, ease = col.db.first(
        "select type, ivl, lastIvl, factor from revlog order by id desc limit 1"
    )
    assert (rev_extra["rk"], rev_extra["ivl"], rev_extra["lastivl"], rev_extra["fac"]) == (
        kind,
        ivl,
        last_ivl,
        ease,
    ), where


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_fsrs6_matches_anki(col: Collection, name: str, capsys: pytest.CaptureFixture) -> None:
    worst = run_scenario(col, SCENARIOS[name])
    with capsys.disabled():
        print(
            f"\nfsrs6-parity {name}: max rel diff s={worst['s']:.2e} d={worst['d']:.2e} "
            f"wait={worst['wait']:.0f}s"
        )
