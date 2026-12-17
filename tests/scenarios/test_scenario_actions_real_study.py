"""Scenario: the reviewer actions on the real LocalBackend (undo, suspend, bury).

They run on real files in ``tmp_path`` with a fixed clock. The checks read what a learner
sees (the next card, the counts, the statistics, the cache digest) and the verifier's report.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _local_helpers import TZ, Clock, answer_all, write_csv_folder

from sunreeview.app.local_backend import LocalBackend
from sunreeview.verify import verify
from sunreeview.web.backend import NothingToUndoError, StudyActions

NOW_MS = 4_000_000_000_000  # far after the fixed clock: the verifier's ts bound


def _open(tmp_path: Path, clock: Clock) -> LocalBackend:
    return LocalBackend(tmp_path / "data", now=clock, tz_offset_minutes=TZ)


def _picture(backend: LocalBackend) -> dict:
    state = backend.next_card()
    return {
        "next": None if state.card is None else state.card.card_id,
        "counts": state.counts.to_dict(),
        "stats": backend.stats(None),
        "digest": backend.cache_digest(),
    }


def _verified(backend: LocalBackend) -> None:
    report = verify(backend.layout.records_dir, "L1", now_ms=NOW_MS)
    assert report.ok, report.errors


def test_undo_takes_back_an_answer_and_the_learner_sees_the_same_card(tmp_path: Path) -> None:
    """Answer, undo: same card, same numbers, same after a cache rebuild."""
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_csv_folder(tmp_path / "in"))
    assert isinstance(backend, StudyActions)
    with pytest.raises(NothingToUndoError):
        backend.undo()
    before = _picture(backend)
    card = backend.next_card().card
    assert card is not None

    answer_all(backend, [3])
    assert _picture(backend)["digest"] != before["digest"]
    outcome = backend.undo()
    assert outcome.undone == "answer" and outcome.card_id == card.card_id
    assert _picture(backend) == before
    assert backend.card_info(card.card_id).reps == 0
    backend.rebuild_cache()
    assert _picture(backend) == before

    # A change of the card (flag, mark) is taken back by the same undo, not only an answer.
    backend.set_flag(card.card_id, 4)
    assert backend.toggle_mark(card.card_id).marked is True
    assert backend.undo().undone == "mark"
    info = backend.card_info(card.card_id)
    assert info.flag == 4 and info.marked is False
    assert backend.undo().undone == "flag"
    assert backend.card_info(card.card_id).flag == 0
    _verified(backend)
    backend.close()


def test_suspended_and_buried_cards_leave_the_queue_and_stay_out_after_a_rebuild(
    tmp_path: Path,
) -> None:
    """Suspend and bury hide cards; a restart on a rebuilt cache keeps it; undo restores."""
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_csv_folder(tmp_path / "in"))
    first = backend.next_card().card
    assert first is not None
    total = backend.next_card().counts.new
    assert total >= 4

    backend.suspend(first.card_id, scope="card")
    second = backend.next_card().card
    assert second is not None and second.card_id != first.card_id
    backend.bury(second.card_id, scope="note")
    state = backend.next_card()
    assert state.counts.new == total - 2 and state.card is not None
    assert state.card.card_id not in (first.card_id, second.card_id)
    assert backend.card_info(first.card_id).state == "suspended"
    assert backend.card_info(second.card_id).state == "buried"
    backend.close()

    # Restart with the cache thrown away: the event files alone give the same queue.
    (tmp_path / "data" / "local" / "learners" / "1" / "cache.sqlite").unlink()
    backend = _open(tmp_path, clock)
    assert backend.next_card().counts.new == total - 2
    assert backend.card_info(first.card_id).state == "suspended"
    # A bury ends with the day, a suspend does not.
    clock.advance(24 * 3600)
    assert backend.next_card().counts.new == total - 1
    assert backend.undo().undone == "bury"
    assert backend.undo().undone == "suspend"
    assert backend.next_card().counts.new == total
    _verified(backend)
    backend.close()
