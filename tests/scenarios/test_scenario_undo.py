"""Scenario E: a learner takes answers back (contract 6.6 and 7.3 step 2).

Every test writes real event files with the log writer, builds the cache from them and
checks what the learner would see: the card's schedule and reps, the cache digest and the
issue list. Clocks are fixed, so no test depends on the real time.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _undo_helpers import (
    DEV_A,
    DEV_B,
    T0,
    answer,
    card_state,
    issues,
    layout,
    log_lines,
    open_cache,
    undo,
    write,
)

from sunreeview import events as ev
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb


def test_undoing_the_last_of_three_answers_returns_the_card_to_the_answer_before(
    tmp_path: Path,
) -> None:
    root = layout(tmp_path).events_root
    conn = open_cache(tmp_path)
    # The learner answers the same card three times on one device (intervals 1, 3, 7).
    write(tmp_path, DEV_A, T0, answer(1), answer(3), answer(7))
    rb.update_cache(conn, root)
    assert card_state(conn) == (7, 3)
    # The third answer was a slip: the learner takes it back (seq 4 undoes seq 3).
    write(tmp_path, DEV_A, T0 + 5_000, undo(3))
    rb.update_cache(conn, root)
    # The card is back to the schedule of the second answer, and reps went down by one.
    assert card_state(conn) == (3, 2)
    # Nothing was erased: the log still holds the three answers and the undo line.
    assert len(log_lines(tmp_path, DEV_A)) == 4
    assert rb.rebuild_digest(root) == ca.cache_digest(conn)


def test_a_td_undo_from_the_laptop_takes_back_only_the_phones_answer(tmp_path: Path) -> None:
    root = layout(tmp_path).events_root
    # Both devices of one learner answered the same card; the laptop answered first.
    write(tmp_path, DEV_B, T0 + 100, answer(1), answer(2), answer(5))
    write(tmp_path, DEV_A, T0 + 200, answer(1), answer(3), answer(9))
    conn = open_cache(tmp_path)
    rb.update_cache(conn, root)
    assert card_state(conn) == (9, 6)  # the phone's last answer is the newest one
    # The laptop undoes the phone's seq 3 with td. The laptop's own seq 3 must stay.
    write(tmp_path, DEV_B, T0 + 300, undo(3, td=DEV_A))
    rb.update_cache(conn, root)
    # Only the phone's line is gone: schedule of the phone's seq 2, five answers left.
    assert card_state(conn) == (3, 5)
    # A range undo (seq 1 to 2 of the phone) is applied per device as well.
    write(tmp_path, DEV_B, T0 + 400, undo(1, td=DEV_A, to=2))
    rb.update_cache(conn, root)
    # What is left: the laptop's three answers; its last one (interval 5) is the newest.
    assert card_state(conn) == (5, 3)
    assert rb.rebuild_digest(root) == ca.cache_digest(conn)


def test_undos_that_cannot_apply_are_reported_and_leave_the_card_unpolluted(
    tmp_path: Path,
) -> None:
    root = layout(tmp_path).events_root
    # Two answers; the second is taken back (seq 3). The laptop took the same answer back.
    write(tmp_path, DEV_A, T0, answer(1), answer(4), undo(2))
    write(tmp_path, DEV_B, T0 + 50, undo(2, td=DEV_A))
    clean = rb.rebuild_digest(root)
    # The phone then tries to undo the undo line itself (seq 4 -> seq 3): a redo does not exist.
    write(tmp_path, DEV_A, T0 + 100, undo(3))
    # The laptop points a range at lines the phone never wrote.
    write(tmp_path, DEV_B, T0 + 150, undo(40, td=DEV_A, to=45))
    conn = open_cache(tmp_path)
    rb.update_cache(conn, root)
    # The visible card is as if neither bad line existed, and each problem has its own report.
    assert card_state(conn) == (1, 1)
    assert rb.rebuild_digest(root) == clean
    assert issues(conn) == {
        "double_undo": [f"{DEV_B}:1"],  # same target taken back twice: a warning only
        "invalid_undo": [f"{DEV_A}:4"],  # undo of an undo
        "dangling_undo": [f"{DEV_B}:2"],  # no line in that range
    }
    # The writer refuses to produce the same mistakes: a forward target and a backwards range.
    with pytest.raises(ev.EventError) as forward:
        write(tmp_path, DEV_A, T0 + 200, undo(99))
    assert forward.value.code == "E_SCHEMA"
    with pytest.raises(ev.EventError) as backwards:
        write(tmp_path, DEV_B, T0 + 250, undo(5, td=DEV_A, to=3))
    assert backwards.value.code == "E_SCHEMA"
    assert len(log_lines(tmp_path, DEV_A)) == 4  # the refused lines were not written


def test_cache_updated_step_by_step_after_undos_equals_a_full_rebuild(tmp_path: Path) -> None:
    root = layout(tmp_path).events_root
    conn = open_cache(tmp_path)
    # Day 1: both devices answer; the cache is built from scratch.
    write(tmp_path, DEV_A, T0, answer(1), answer(3), answer(7))
    write(tmp_path, DEV_B, T0 + 100, answer(2), answer(4))
    first = rb.update_cache(conn, root)
    assert first.mode == "full"
    # Step 1: the phone undoes its own last answer; only new lines are read.
    write(tmp_path, DEV_A, T0 + 1_000, undo(3))
    step1 = rb.update_cache(conn, root)
    assert step1.mode == "incremental" and not step1.fallback_full
    assert ca.cache_digest(conn) == rb.rebuild_digest(root)
    # Step 2: the laptop undoes an older phone answer with td, and answers again.
    write(tmp_path, DEV_B, T0 + 2_000, undo(1, td=DEV_A), answer(6))
    step2 = rb.update_cache(conn, root)
    assert step2.mode == "incremental" and not step2.fallback_full
    # The incremental cache and a rebuild from the files agree, and so does a fresh cache.
    assert ca.cache_digest(conn) == rb.rebuild_digest(root)
    (tmp_path / "other").mkdir()
    fresh = open_cache(tmp_path / "other")
    assert rb.update_cache(fresh, root, full=True).digest == step2.digest
    # Visible result: the laptop's newest answer decides the schedule, three of its answers
    # plus the phone's seq 2 count as reps.
    assert card_state(conn) == (6, 4) and card_state(fresh) == (6, 4)
