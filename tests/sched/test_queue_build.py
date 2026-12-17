"""Study queue: order, limits, bury and suspend."""

from __future__ import annotations

import dataclasses
import datetime as dt

from sunreeview.sched.daycount import learner_today
from sunreeview.sched.queue import (
    QueueCard,
    QueueDeck,
    build_queue,
    siblings_to_bury,
)
from sunreeview.sched.sm2 import SM2
from sunreeview.sched.types import CardState, Rating, SchedConfig

NOW = 1_800_000_000
CFG = SchedConfig()
TODAY = learner_today(NOW, CFG)


def deck(deck_id: str = "d", *path: str, cfg: SchedConfig = CFG, **done: int) -> QueueDeck:
    return QueueDeck(deck_id=deck_id, path=path or ("Lang",), cfg=cfg, **done)


def new(
    key: str, pos: int, *, note: str | None = None, ord: int = 0, did: str = "d", **kw
) -> QueueCard:
    return QueueCard(
        card_key=key, note_id=note or key, deck_id=did, state=CardState.new_card(pos), ord=ord, **kw
    )


def due(
    key: str, days_ago: int, *, did: str = "d", qu: int = 2, note: str | None = None
) -> QueueCard:
    day = (TODAY - dt.timedelta(days=days_ago)).isoformat()
    state = CardState(
        ty=2 if qu == 2 else 1, qu=qu, due=day, ivl=5, fac=2500, left=0 if qu == 2 else 1,
        s=None, d=None, reps=3, lapses=0,
    )  # fmt: skip
    return QueueCard(card_key=key, note_id=note or key, deck_id=did, state=state)


def learning(key: str, due_in: int, *, reps: int = 1) -> QueueCard:
    state = dataclasses.replace(
        SM2.answer(CardState.new_card(0), Rating.GOOD, NOW, TODAY, CFG).new_state,
        due=NOW + due_in,
        reps=reps,
    )
    return QueueCard(card_key=key, note_id=key, deck_id="d", state=state)


def keys(result) -> list[tuple[str, str]]:
    return [(e.card_key, e.kind) for e in result.entries]


def test_queue_order_learning_first_then_reviews_and_new_mixed() -> None:
    cards = [
        new("n1", 1), new("n2", 2),
        due("r_late", 3), due("r_today", 0), due("r_future", -2),
        learning("l_now", -30), learning("l_soon", 600), learning("l_later", 5000),
        due("day", 1, qu=3),
    ]  # fmt: skip
    result = build_queue(cards, [deck()], now_epoch=NOW, today=TODAY)
    order = keys(result)
    assert order[0] == ("l_now", "learn") and order[-1] == ("l_soon", "learn")
    main = [k for k, _ in order[1:-1]]
    assert set(main) == {"r_late", "r_today", "day", "n1", "n2"}  # not due and later are left out
    assert main.index("r_late") < main.index("r_today")  # the more overdue card first
    assert main.index("n1") < main.index("n2")
    assert (result.counts.new, result.counts.review, result.counts.learn) == (2, 2, 3)
    assert result.next_learn_epoch == NOW + 5000
    assert build_queue(cards, [deck()], now_epoch=NOW, today=TODAY) == result  # deterministic


def test_daily_limits_cover_sub_decks_and_new_cards_share_the_review_limit() -> None:
    small = dataclasses.replace(CFG, new_per_day=2, review_per_day=3)
    parent, child = deck("p", "Lang", cfg=small), deck("c", "Lang", "Kr", cfg=CFG)
    cards = [new(f"n{i}", i, did="c") for i in range(5)] + [
        due(f"r{i}", i, did="c") for i in range(5)
    ]
    result = build_queue(cards, [parent, child], now_epoch=NOW, today=TODAY, root_deck_id="p")
    # the parent allows 3 reviews. They are gathered first and use up the limit new cards share.
    assert (result.counts.review, result.counts.new) == (3, 0)
    done = deck("p", "Lang", cfg=small, review_done=1, new_done=0)
    result = build_queue(cards, [done, child], now_epoch=NOW, today=TODAY, root_deck_id="p")
    assert (result.counts.review, result.counts.new) == (2, 0)
    ignore = build_queue(
        cards,
        [parent, child],
        now_epoch=NOW,
        today=TODAY,
        root_deck_id="p",
        new_ignore_review_limit=True,
    )
    assert (ignore.counts.review, ignore.counts.new) == (3, 2)
    only_child = build_queue(cards, [parent, child], now_epoch=NOW, today=TODAY, root_deck_id="c")
    assert (only_child.counts.review, only_child.counts.new) == (5, 5)


def test_suspended_and_buried_cards_stay_out_and_siblings_can_be_buried() -> None:
    cards = [
        new("a", 1, suspended=True), new("b", 2, buried=True), new("c", 3),
        due("r1", 0, note="n"), due("r2", 0, note="n"),
    ]  # fmt: skip
    plain = keys(build_queue(cards, [deck()], now_epoch=NOW, today=TODAY))
    assert {k for k, _ in plain} == {"c", "r1", "r2"}
    burying = deck(cfg=dataclasses.replace(CFG, bury_review_siblings=True))
    result = build_queue(cards, [burying], now_epoch=NOW, today=TODAY)
    assert len({k for k, _ in keys(result)} & {"r1", "r2"}) == 1
    sibling = [new("x2", 1, note="x"), new("y", 1), due("x3", 0, note="x")]
    cfg = dataclasses.replace(CFG, bury_new_siblings=True)
    assert siblings_to_bury(new("x1", 1, note="x"), sibling, cfg) == ["x2"]
