"""Scenario lane 'day': one learner studies two decks for three days (contract 6.4, 7.2, 7.5).

The story is written to real event files, the cache is updated after every line as the app
does it, and the checks read what a screen would show: card rows, daily counters, limits,
tags, queues of a given day and the digest.
"""

from __future__ import annotations

import json
import random
from collections.abc import Iterator
from pathlib import Path

import pytest
from _day_helpers import (
    C1,
    C2,
    C3,
    C4,
    C5,
    DAYS,
    DECK_A,
    DECK_B,
    DEV,
    N1,
    N2,
    S1,
    SUFFIX_SIB,
    Learner,
    after,
    answer,
    bury,
    card_rows,
    extend,
    override,
    setting,
    tag,
)

from sunreeview import events as ev
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import rebuild
from sunreeview.store.lines import parse_stored_line

D1, D2, D3, D4 = DAYS
LEARN_STEP = after(1, 1, 1797471600, 0, 0, 1)  # learning, one step still to go
RELEARN_STEP = after(3, 1, 1797558600, 1, 2300, 1)  # lapsed, one step still to go


def study_three_days(me: Learner) -> None:
    """Day 0..2 of the story. Minutes are minutes after the first answer of the day 0."""
    # Day 1: settings, first answers in both decks, a sibling bury and a user bury.
    me.add(0, 0, setting("new_limit", f"d:{DECK_A}", 10))
    me.add(0, 1, setting("new_limit", f"d:{DECK_B}", 7))
    me.add(0, 2, answer(C1, DECK_A, D1, "new", 3, LEARN_STEP, 8000, bs=(SUFFIX_SIB,)))
    me.add(0, 3, answer(C2, DECK_A, D1, "new", 3, LEARN_STEP, 6000))
    me.add(0, 4, answer(C1, DECK_A, D1, "learn", 3, after(2, 2, D2, 1, 2500, 0), 4000))
    me.add(0, 5, answer(C2, DECK_A, D1, "learn", 3, after(2, 2, D2, 1, 2500, 0), 3000))
    me.add(0, 6, answer(C3, DECK_A, D1, "new", 3, LEARN_STEP, 5000))  # C3 stays in learning
    me.add(0, 7, answer(C4, DECK_B, D1, "new", 4, after(2, 2, "2026-12-21", 4, 2500, 0), 2000))
    me.add(0, 8, answer(C5, DECK_B, D1, "new", 3, LEARN_STEP, 7000))
    me.add(0, 9, answer(C5, DECK_B, D1, "learn", 3, after(2, 2, D2, 1, 2500, 0), 3000))
    me.add(0, 10, bury(C3, True, D1))  # the learner buries C3 by hand
    me.add(0, 11, extend(DECK_A, 2, 0, D1))  # extensions are cumulative: the second one wins
    me.add(0, 12, extend(DECK_A, 5, 0, D1))
    me.add(0, 13, tag(N2, "marked"))
    # Day 2: reviews, the first lapse of C2, a bury that is taken back, a smaller limit.
    me.add(1, 0, setting("new_limit", f"d:{DECK_A}", 5))
    me.add(1, 1, answer(C1, DECK_A, D2, "review", 3, after(2, 2, "2026-12-21", 3, 2500, 0), 6000))
    me.add(1, 2, bury(C1, True, D2))
    me.add(1, 3, bury(C1, False, D2))
    me.add(1, 4, answer(C2, DECK_A, D2, "review", 1, RELEARN_STEP, 9000))
    me.add(1, 5, answer(C2, DECK_A, D2, "learn", 3, after(2, 2, D3, 1, 2300, 0), 4000, rk=2))
    me.add(1, 6, answer(C3, DECK_A, D2, "learn", 3, after(2, 2, D3, 1, 2500, 0), 3500))
    me.add(1, 7, extend(DECK_A, 3, 1, D2))
    me.add(1, 8, tag(N1, "marked"))
    me.add(1, 9, override("flag", C1, 3))
    # Day 3: the second lapse of C2 is a leech (lk=2), a second lapse in deck B, a user bury.
    me.add(
        2, 0, answer(C2, DECK_A, D3, "review", 1, after(3, 1, 1797644400, 1, 2100, 1), 11000, lk=2)
    )
    me.add(2, 1, answer(C4, DECK_B, D3, "review", 3, after(2, 2, "2026-12-29", 10, 2500, 0), 5000))
    me.add(2, 2, answer(C5, DECK_B, D3, "review", 1, RELEARN_STEP, 4500))
    me.add(2, 3, answer(C5, DECK_B, D3, "learn", 3, after(2, 2, D4, 1, 2300, 0), 3000, rk=2))
    me.add(2, 4, bury(C5, True, D3))
    me.add(2, 5, extend(DECK_B, 1, 2, D3))


@pytest.fixture
def learner(tmp_path: Path) -> Iterator[Learner]:
    me = Learner(tmp_path)
    study_three_days(me)
    yield me
    me.close()


def queues(me: Learner, day: str) -> dict[str, int | str]:
    """The queue of every card on ``day``, as the queue builder of that morning would see it."""
    rows = [json.loads(x) for x in ca.today_dump(me.conn, day)]
    return {x[1]: x[2] for x in rows if x[0] == "queue"}


def test_after_three_days_each_card_shows_its_own_state(learner: Learner) -> None:
    rows = card_rows(learner.conn)
    # The sibling was only buried by C1's answer: no schedule, no answers.
    assert rows[S1]["state"] == (None,) * 6
    assert (rows[S1]["reps"], rows[S1]["bury"]) == (0, (D1, "sched"))
    # C1: learned on day 1 (two same-day answers), reviewed on day 2; the bury was taken back.
    assert rows[C1]["state"] == (2, 2, "2026-12-21", 3, 2500, 0)
    assert (rows[C1]["reps"], rows[C1]["lapses"], rows[C1]["flag"]) == (3, 0, 3)
    assert rows[C1]["bury"] is None
    # C2 lapsed twice: relearning, factor kept from the lapse, suspended by the leech.
    assert rows[C2]["state"] == (3, 1, 1797644400, 1, 2100, 1)
    assert (rows[C2]["reps"], rows[C2]["lapses"], rows[C2]["susp"]) == (5, 2, 1)
    # C3 never graduated on day 1 (left=1, fac=0), then graduated on day 2; bury is from day 1.
    assert rows[C3]["state"] == (2, 2, D3, 1, 2500, 0)
    assert rows[C3]["bury"] == (D1, "user")
    # Deck B: C4 graduated with Easy, C5 had one lapse and relearned.
    assert rows[C4]["state"] == (2, 2, "2026-12-29", 10, 2500, 0)
    assert (rows[C5]["state"], rows[C5]["reps"], rows[C5]["lapses"]) == (
        (2, 2, D4, 1, 2300, 0),
        4,
        1,
    )
    assert rows[C5]["bury"] == (D3, "user")
    # Tags are per note: the leech tag came with lk=2 and the marked tags came from ovr.
    tags = set(learner.conn.execute('SELECT note, name FROM tags WHERE "on" = 1'))
    assert tags == {(N1, "marked"), (N2, "marked"), (N2, "leech")}


def test_daily_counts_limits_and_settings_stay_per_deck_and_per_day(learner: Learner) -> None:
    conn = learner.conn
    counts = {(d, day, b): n for d, day, b, n in conn.execute("SELECT * FROM deck_day")}
    assert counts == {
        (DECK_A, D1, "new"): 3, (DECK_A, D1, "learn"): 2,
        (DECK_A, D2, "review"): 2, (DECK_A, D2, "learn"): 2,
        (DECK_A, D3, "review"): 1,
        (DECK_B, D1, "new"): 2, (DECK_B, D1, "learn"): 1,
        (DECK_B, D3, "review"): 2, (DECK_B, D3, "learn"): 1,
    }  # fmt: skip
    spent = {(d, day): ms for d, day, ms in conn.execute("SELECT * FROM deck_ms")}
    assert spent == {
        (DECK_A, D1): 26000, (DECK_A, D2): 22500, (DECK_A, D3): 11000,
        (DECK_B, D1): 12000, (DECK_B, D3): 12500,
    }  # fmt: skip
    # Extensions are totals of a day, not sums: day 1 holds the second value only.
    ext = {(d, day): (n, r) for d, day, n, r in conn.execute("SELECT * FROM ext")}
    assert ext == {(DECK_A, D1): (5, 0), (DECK_A, D2): (3, 1), (DECK_B, D3): (1, 2)}
    # The new-card limit of deck A was changed on day 2 (last writer wins); deck B is untouched.
    cfg = {(k, s): json.loads(v) for k, s, v in conn.execute("SELECT * FROM cfg")}
    assert cfg == {("new_limit", f"d:{DECK_A}"): 5, ("new_limit", f"d:{DECK_B}"): 7}


def test_when_the_day_changes_bury_ends_but_suspend_and_counts_stay(learner: Learner) -> None:
    day1, day2, day3, day4 = (queues(learner, d) for d in (D1, D2, D3, D4))
    # Day 1: the sibling bury of C1's answer and the user bury of C3 hold.
    assert (day1[S1], day1[C3], day1[C5]) == ("buried-sched", "buried-user", 2)
    # Day 2: both day-1 buries are gone, nothing is buried yet.
    assert (day2[S1], day2[C3], day2[C5]) == (0, 2, 2)
    # Day 3: only the bury written on day 3 holds. Day 4: it has ended too.
    assert (day3[S1], day3[C3], day3[C5]) == (0, 2, "buried-user")
    assert (day4[S1], day4[C3], day4[C5]) == (0, 2, 2)
    # The leech stays suspended on every day; bury never touches it.
    assert {q[C2] for q in (day1, day2, day3, day4)} == {"suspended"}
    # Counters and limits belong to their own day and vanish from "today" the next day.
    today = [json.loads(x) for x in ca.today_dump(learner.conn, D2)]
    assert ["studied", DECK_A, "review", 2] in today
    assert ["limit", DECK_A, {"new": 3, "rev": 1}] in today
    assert not [x for x in today if x[0] == "limit" and x[1] == DECK_B]
    assert not [x for x in map(json.loads, ca.today_dump(learner.conn, D4)) if x[0] != "queue"]


def test_folding_twice_or_in_any_line_order_gives_the_same_digest(learner: Learner) -> None:
    # Read the lines back from the real files, as a second device or a rebuild would.
    pairs = []
    for f in rebuild.list_event_files(learner.events_root):
        for raw in f.path.read_bytes().splitlines():
            pairs.append((f.device, parse_stored_line(raw, f.device)))
    assert len(pairs) == 30
    expected = fo.digest(fo.fold(pairs))
    # The cache that grew line by line, a rebuild from scratch and a second rebuild agree.
    assert ca.cache_digest(learner.conn) == expected
    assert rebuild.rebuild_digest(learner.events_root) == expected
    assert rebuild.rebuild_digest(learner.events_root) == expected
    # Shuffled lines, and every line twice, change nothing.
    shuffled = list(pairs) * 2
    random.Random(2026).shuffle(shuffled)
    assert fo.digest(fo.fold(shuffled)) == expected
    # The digest is not constant: a missing line (the leech answer) gives another one.
    leech = next(p for p in pairs if isinstance(p[1], ev.Rev) and p[1].lk == 2)
    assert fo.digest(fo.fold([p for p in pairs if p is not leech])) != expected
    assert {d for d, _ in pairs} == {DEV}


def test_a_new_day_after_restart_continues_the_files_and_the_same_digest(learner: Learner) -> None:
    # Day 4: the app is closed and opened again, then C5 (buried on day 3) is answered again.
    learner.restart()
    learner.add(
        3, 0, answer(C5, DECK_B, D4, "review", 3, after(2, 2, "2026-12-24", 4, 2300, 0), 4000)
    )
    rows = card_rows(learner.conn)
    assert (rows[C5]["reps"], rows[C5]["state"][2]) == (5, "2026-12-24")
    assert queues(learner, D4)[C5] == 2  # the day-3 bury is over
    counts = {(d, day, b): n for d, day, b, n in learner.conn.execute("SELECT * FROM deck_day")}
    assert counts[(DECK_B, D4, "review")] == 1 and counts[(DECK_B, D3, "review")] == 2
    # Seq numbers continued in the same month file, and a cache rebuilt from files is equal.
    assert learner.writer.last_seq == 31
    assert ca.cache_digest(learner.conn) == rebuild.rebuild_digest(learner.events_root)
