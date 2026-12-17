"""O03: `card.factor` and `card.left` after `answer_card`, with FSRS off and on (anki==26.11).

The expected values are the measurements in docs/design/contract-amendments.md section 4.3
(macOS arm64, Python 3.11, default FSRS parameters, default learning steps 1m 10m and
relearning step 10m). They check the rules of contract 6.4 (rules 3, 3a and 3b):

- `after.fac` follows the SM-2 rule whether FSRS is on or off. It is 0 for a card that has
  never graduated (ty 0, 1) and after forget. A graduated card starts at 2500, Again is -200
  (floor 1300), Hard is -150, Easy is +150 and Good keeps the value. A relearning card keeps
  the value it had at the lapse.
- `after.left` is the number of learning steps still to do, and 0 once the card graduates.
- The revlog factor is a different number. Under FSRS it is derived from the difficulty.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("anki.collection")

from anki.collection import Collection  # noqa: E402
from anki.deck_config_pb2 import UpdateDeckConfigsMode  # noqa: E402
from anki.decks import UpdateDeckConfigs  # noqa: E402
from anki.scheduler_pb2 import CardAnswer  # noqa: E402

AGAIN, HARD, GOOD, EASY = (
    CardAnswer.AGAIN,
    CardAnswer.HARD,
    CardAnswer.GOOD,
    CardAnswer.EASY,
)
RATING_NAMES = {AGAIN: "again", HARD: "hard", GOOD: "good", EASY: "easy"}

# (state, rating) -> (card.factor, card.left) after the answer. The same table holds for FSRS
# off and on (section 4.3). Rows marked "4.3" are measured rows of that table. The other rows
# were run on the oracle and are the same rule: a step is repeated or the card graduates.
EXPECTED: dict[tuple[str, int], tuple[int, int]] = {
    # New card, steps 1m 10m. Only Easy graduates it.
    ("new", AGAIN): (0, 2),  # 4.3 (a)
    ("new", HARD): (0, 2),
    ("new", GOOD): (0, 1),  # 4.3 (a)
    ("new", EASY): (2500, 0),  # 4.3 (a)
    # Learning card on the last step (left 1).
    ("learning", AGAIN): (0, 2),  # 4.3 (b)
    ("learning", HARD): (0, 1),
    ("learning", GOOD): (2500, 0),  # 4.3 (b)
    ("learning", EASY): (2500, 0),  # 4.3 (b)
    # Review card with factor 2500.
    ("review", AGAIN): (2300, 1),  # 4.3 (c): lapse, one relearning step
    ("review", HARD): (2350, 0),  # 4.3 (c)
    ("review", GOOD): (2500, 0),  # 4.3 (c)
    ("review", EASY): (2650, 0),  # 4.3 (c)
    # Relearning card that lapsed from factor 2500 (factor 2300, left 1).
    ("relearning", AGAIN): (2300, 1),  # 4.3 (d)
    ("relearning", HARD): (2300, 1),
    ("relearning", GOOD): (2300, 0),  # 4.3 (d)
    ("relearning", EASY): (2300, 0),  # 4.3 (d)
}

# card.type that the state must have before the answer, and the type after the answer.
BEFORE_TYPE = {"new": 0, "learning": 1, "review": 2, "relearning": 3}
# (card.factor, card.left) of the card before the answer in each state.
START = {"new": (0, 0), "learning": (0, 1), "review": (2500, 0), "relearning": (2300, 1)}


@pytest.fixture
def col(tmp_path: Path):
    collection = Collection(str(tmp_path / "collection.anki2"))
    try:
        yield collection
    finally:
        collection.close()


def add_note(col: Collection) -> None:
    basic = col.models.by_name("Basic")
    assert basic is not None
    note = col.new_note(basic)
    note["Front"] = "front"
    note["Back"] = "back"
    col.add_note(note, col.decks.id("Default"))


def enable_fsrs(col: Collection) -> None:
    did = col.decks.id("Default")
    info = col.decks.get_deck_configs_for_update(did)
    req = UpdateDeckConfigs(
        target_deck_id=did,
        configs=[c.config for c in info.all_config],
        mode=UpdateDeckConfigsMode.UPDATE_DECK_CONFIGS_MODE_NORMAL,
        limits=info.current_deck.limits,
        fsrs=True,
    )
    col.decks.update_deck_configs(req)


def answer_next(col: Collection, rating: int) -> int:
    """Answer the first queued card and return its id."""
    queued = col.sched.get_queued_cards().cards[0]
    card_id = queued.card.id
    card = col.get_card(card_id)
    card.start_timer()
    answer = col.sched.build_answer(card=card, states=queued.states, rating=rating)
    col.sched.answer_card(answer)
    return card_id


def make_due_now(col: Collection, card_id: int) -> None:
    """Move a learning card's due into the past so it is queued again."""
    card = col.get_card(card_id)
    assert card.queue == 1  # an intraday learning card: due is epoch seconds
    card.due = int(time.time()) - 10
    col.update_card(card)


def make_due_today(col: Collection, card_id: int) -> None:
    """Make a review card due today so it is queued."""
    card = col.get_card(card_id)
    assert card.queue == 2
    card.due = col.sched.today
    col.update_card(card)


def build_state(col: Collection, state: str, *, fsrs: bool = False) -> int:
    """Return the id of a single card in `state`, due now, built only with answers.

    FSRS is switched on first when asked, so the whole history is an FSRS history. The card is
    never edited except for its due, so every other field is what Anki wrote.
    """
    if fsrs:
        enable_fsrs(col)
    assert bool(col.get_config("fsrs", False)) is fsrs
    add_note(col)
    if state == "new":
        return col.sched.get_queued_cards().cards[0].card.id
    if state == "learning":
        card_id = answer_next(col, GOOD)  # new -> learning, left 1
        make_due_now(col, card_id)
        return card_id
    card_id = answer_next(col, EASY)  # new -> review, factor 2500
    make_due_today(col, card_id)
    if state == "review":
        return card_id
    answer_next(col, AGAIN)  # review -> relearning, factor 2300, left 1
    make_due_now(col, card_id)
    return card_id


def case_id(fsrs: bool, state: str, rating: int) -> str:
    return f"fsrs-{'on' if fsrs else 'off'}-{state}-{RATING_NAMES[rating]}"


CASES = [
    pytest.param(fsrs, state, rating, id=case_id(fsrs, state, rating))
    for fsrs in (False, True)
    for state, rating in EXPECTED
]


@pytest.mark.parametrize(("fsrs", "state", "rating"), CASES)
def test_factor_and_left_after_answer(col: Collection, fsrs: bool, state: str, rating: int) -> None:
    card_id = build_state(col, state, fsrs=fsrs)
    before = col.get_card(card_id)
    assert before.type == BEFORE_TYPE[state]
    assert (before.factor, before.left) == START[state]
    assert (before.memory_state is not None) is (fsrs and state != "new")

    answer_next(col, rating)

    after = col.get_card(card_id)
    assert (after.factor, after.left) == EXPECTED[(state, rating)]


@pytest.mark.parametrize("fsrs", [False, True], ids=["fsrs-off", "fsrs-on"])
@pytest.mark.parametrize("state", list(START))
def test_start_states_of_the_table(col: Collection, fsrs: bool, state: str) -> None:
    """The start states of the table: new 0/0, learning 0/1, review 2500/0, relearning 2300/1."""
    card = col.get_card(build_state(col, state, fsrs=fsrs))
    assert (card.factor, card.left) == START[state]


@pytest.mark.parametrize("fsrs", [False, True], ids=["fsrs-off", "fsrs-on"])
def test_lapse_floor_is_1300(col: Collection, fsrs: bool) -> None:
    """Again lowers a graduated card by 200 and never below 1300 (rule 3)."""
    card_id = build_state(col, "review", fsrs=fsrs)
    seen = []
    for _ in range(8):
        answer_next(col, AGAIN)  # review/relearning -> relearning, factor drops
        card = col.get_card(card_id)
        seen.append(card.factor)
        make_due_now(col, card_id)
        # Graduate back to review. Good keeps the factor, so only the lapses lower it.
        answer_next(col, GOOD)
        make_due_today(col, card_id)
    assert seen[0] == 2300
    assert all(f >= 1300 for f in seen)
    assert seen == sorted(seen, reverse=True)  # never rises while only lapsing
    assert seen[-1] == 1300


@pytest.mark.parametrize("fsrs", [False, True], ids=["fsrs-off", "fsrs-on"])
def test_forget_resets_factor_and_left_to_zero(col: Collection, fsrs: bool) -> None:
    """Right after forget a card is new again: factor 0, left 0 (rule 3)."""
    card_id = build_state(col, "review", fsrs=fsrs)
    answer_next(col, HARD)  # factor 2350 first, so the reset is visible
    assert col.get_card(card_id).factor == 2350

    col.sched.schedule_cards_as_new([card_id], restore_position=False, reset_counts=False)

    card = col.get_card(card_id)
    assert (card.type, card.queue) == (0, 0)
    assert (card.factor, card.left) == (0, 0)


def revlog_factor(col: Collection, card_id: int) -> int:
    value: Any = col.db.scalar("select factor from revlog where cid=? order by id desc", card_id)
    return int(value)


def test_revlog_factor_follows_difficulty_only_with_fsrs(col: Collection) -> None:
    """Rule 3b: the revlog factor is round(((d-1)/9+0.1)*1000) with FSRS and the card factor off."""
    card_id = build_state(col, "review", fsrs=True)

    answer_next(col, GOOD)

    card = col.get_card(card_id)
    assert card.memory_state is not None
    expected = round(((card.memory_state.difficulty - 1) / 9 + 0.1) * 1000)
    assert abs(revlog_factor(col, card_id) - expected) <= 1  # float32 difficulty
    assert 100 <= revlog_factor(col, card_id) <= 1100
    assert card.factor == 2500  # the card keeps the SM-2 value


def test_revlog_factor_is_card_factor_with_sm2(col: Collection) -> None:
    card_id = build_state(col, "review")
    answer_next(col, HARD)
    assert col.get_card(card_id).factor == 2350
    assert revlog_factor(col, card_id) == 2350
