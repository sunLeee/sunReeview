"""Scenario lane 'stats': one learner studies for three days, then skips a day.

The story is written to real event files and the cache is updated after every line, as the app
does. The expected numbers are counted by hand from the story (a list of answers), never from
the code under test. The cache is then deleted and rebuilt, and the numbers stay the same.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pytest
from _day_helpers import (
    C1,
    C2,
    C3,
    C4,
    C5,
    DAY_MS,
    DAYS,
    DECK_A,
    DECK_B,
    S1,
    T0,
    Learner,
    after,
    answer,
    bury,
    override,
)

from sunreeview import events as ev
from sunreeview.stats.learner import learner_stats
from sunreeview.store import cache as ca
from sunreeview.store import rebuild

D1, D2, D3, _ = DAYS
OFFSET = 540  # the learner is at UTC+9
C6 = "j4ajq7ngxz5k2mrw-t9f3a1c07"  # a card that is in the deck and never answered
UNIVERSE = [C1, C2, C3, C4, C5, C6, S1]


def due_epoch(day: int, minute: int, secs: int = 600) -> int:
    return (T0 + day * DAY_MS + minute * 60_000) // 1000 + secs


@dataclass(frozen=True)
class Step:
    day: int
    minute: int
    card: str
    deck: str
    fq: str
    rating: int
    state: ev.After
    ms: int
    undone: bool = False


# Final schedule of each card: C1 mature, C2 learning, C3 suspended, C4 relearning,
# C5 buried, S1 young, C6 new. The undone answer of C2 leaves its earlier learning state.
STORY = [
    Step(0, 0, C1, DECK_A, "new", 3, after(1, 1, due_epoch(0, 0), 0, 0, 1), 4000),
    Step(0, 1, C2, DECK_A, "new", 1, after(1, 1, due_epoch(0, 1), 0, 0, 2), 5000),
    Step(0, 2, C1, DECK_A, "learn", 3, after(2, 2, D2, 1, 2500, 0), 3000),
    Step(0, 3, C4, DECK_B, "new", 4, after(2, 2, "2026-12-21", 4, 2500, 0), 2000),
    Step(1, 0, C1, DECK_A, "review", 3, after(2, 2, "2026-12-21", 3, 2500, 0), 3500),
    Step(1, 1, C3, DECK_A, "new", 2, after(1, 1, due_epoch(1, 1), 0, 0, 2), 6000),
    Step(1, 2, C5, DECK_B, "new", 3, after(1, 1, due_epoch(1, 2), 0, 0, 1), 4500),
    Step(1, 3, S1, DECK_A, "review", 3, after(2, 2, "2026-12-23", 5, 2500, 0), 2500),
    Step(2, 0, C4, DECK_B, "review", 1, after(3, 1, due_epoch(2, 0), 1, 2300, 1), 7000),
    Step(2, 1, C1, DECK_A, "review", 3, after(2, 2, "2027-01-13", 25, 2500, 0), 3000),
    Step(2, 2, C5, DECK_B, "learn", 3, after(2, 2, "2026-12-20", 1, 2500, 0), 2500),
    Step(2, 3, C2, DECK_A, "learn", 3, after(2, 2, "2026-12-20", 1, 2500, 0), 9000, undone=True),
]


def write_story(me: Learner) -> None:
    seq = 0
    for step in STORY:
        seq += 1
        me.add(
            step.day,
            step.minute,
            answer(step.card, step.deck, DAYS[step.day], step.fq, step.rating, step.state, step.ms),
        )
        if step.undone:
            seq += 1
            me.add(
                step.day, step.minute + 1, lambda s, ts, tgt=seq - 1: ev.Undo(seq=s, ts=ts, tgt=tgt)
            )
    me.add(2, 5, override("susp", C3, True))
    me.add(2, 6, bury(C5, True, D3))
    # The deck checkout knows a card that was never answered. Pass the universe once.
    rebuild.update_cache(me.conn, me.events_root, deck_cards=UNIVERSE)


def stats_of(conn, today: str, deck: str | None = None) -> dict:
    return learner_stats(conn, today, OFFSET, deck=deck)


def effective() -> list[Step]:
    return [s for s in STORY if not s.undone]


@pytest.fixture
def me(tmp_path: Path):
    learner = Learner(tmp_path)
    write_story(learner)
    yield learner
    learner.close()


def test_stats_match_a_hand_count_and_survive_a_rebuild(me: Learner, tmp_path: Path) -> None:
    today = D3
    got = stats_of(me.conn, today)

    day_steps = [s for s in effective() if DAYS[s.day] == today]
    buckets = Counter({"new": "new", "learn": "learn", "review": "review"}[s.fq] for s in day_steps)
    assert got["today"]["answers"] == len(day_steps) == 3
    assert [got["today"][k] for k in ("new", "learn", "review")] == [
        buckets["new"],
        buckets["learn"],
        buckets["review"],
    ]
    assert got["today"]["accuracy"] == round(2 / 3, 4)  # Again, Good, Good
    assert got["today"]["ms_total"] == 7000 + 3000 + 2500
    assert got["today"]["ms_avg"] == round(12500 / 3)
    assert got["today"]["queue"] == {"new": 1, "learn": 2, "review": 0}

    assert got["streak"] == {"current": 3, "longest": 3, "last_day": D3}
    assert sum(d["n"] for d in got["daily"]) == len(effective()) == 11
    assert got["daily"][-1]["n"] == 3 and got["daily"][-2]["n"] == 4
    assert sum(n for n in got["heatmap"]["counts"] if n) == 11

    ratings = Counter(s.rating for s in effective())
    assert got["buttons"]["counts"] == {
        "again": ratings[1],
        "hard": ratings[2],
        "good": ratings[3],
        "easy": ratings[4],
    }
    reviews = [s for s in effective() if s.fq == "review"]
    assert got["retention"]["answers"] == len(reviews) == 4
    assert got["retention"]["rate"] == 0.75

    assert got["states"] == {
        "new": 1,
        "learning": 2,
        "young": 1,
        "mature": 1,
        "suspended": 1,
        "buried": 1,
        "total": 7,
    }
    due = {i: d["n"] for i, d in enumerate(got["forecast"]) if d["n"]}
    assert due == {0: 2, 1: 1, 4: 1, 25: 1}  # C2 and C4, C5, S1, C1

    deck_b = stats_of(me.conn, today, DECK_B)
    assert deck_b["today"]["answers"] == 2 and deck_b["streak"]["current"] == 3
    # Deck B holds C4 (relearning) and C5 (buried). C6 was never answered, so it is in no deck.
    assert (deck_b["states"]["learning"], deck_b["states"]["buried"]) == (1, 1)
    assert deck_b["states"]["total"] == 2

    # A day without an answer: the run is still alive that day, and broken after it.
    assert stats_of(me.conn, "2026-12-20")["streak"]["current"] == 3
    skipped = stats_of(me.conn, "2026-12-21")
    assert skipped["streak"]["current"] == 0 and skipped["streak"]["longest"] == 3
    assert skipped["today"]["answers"] == 0 and skipped["today"]["accuracy"] is None

    # The cache is disposable: delete it, read the files again, get the same numbers.
    me.conn.close()
    (tmp_path / "cache.sqlite").unlink()
    me.conn = ca.connect(tmp_path / "cache.sqlite")
    rebuild.update_cache(me.conn, me.events_root, deck_cards=UNIVERSE, full=True)
    assert stats_of(me.conn, today) == got
    assert stats_of(me.conn, today, DECK_B) == deck_b
