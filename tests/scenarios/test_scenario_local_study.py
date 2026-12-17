"""Scenarios A and U of the local backend: import, study, restart, rebuild and undo.

They run the real ``LocalBackend`` on real files in ``tmp_path``: the importer reads a real
package, the writer appends real event lines and the cache is a real SQLite file.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from _local_helpers import (
    HAS_ZSTD,
    TZ,
    V18_FIXTURE,
    Clock,
    answer_all,
    write_csv_folder,
    write_v11_apkg,
)

from sunreeview.app.local_backend import LocalBackend
from sunreeview.store import rebuild
from sunreeview.web.backend import NothingToUndoError, StaleCardError

SOURCES = [
    pytest.param("v11", id="apkg-v11"),
    pytest.param(
        "v18",
        id="apkg-v18",
        marks=pytest.mark.skipif(not HAS_ZSTD, reason="no zstd (Python < 3.14, no zstandard)"),
    ),
]


def _source(kind: str, tmp_path: Path) -> Path:
    return write_v11_apkg(tmp_path / "in.apkg") if kind == "v11" else V18_FIXTURE


def _open(tmp_path: Path, clock: Clock) -> LocalBackend:
    return LocalBackend(tmp_path / "data", now=clock, tz_offset_minutes=TZ)


def _picture(backend: LocalBackend) -> dict:
    """What a learner can see: deck counts, the next card and the cache digest."""
    state = backend.next_card()
    return {
        "decks": [d.to_dict() for d in backend.list_decks()],
        "next": None if state.card is None else state.card.card_id,
        "counts": state.counts.to_dict(),
        "digest": backend.cache_digest(),
    }


@pytest.mark.parametrize("kind", SOURCES)
def test_study_survives_a_restart_and_a_deleted_cache(tmp_path: Path, kind: str) -> None:
    clock = Clock()
    backend = _open(tmp_path, clock)
    outcome = backend.import_file(_source(kind, tmp_path))
    assert outcome.notes_added > 0
    assert outcome.source_format == ("apkg-v11" if kind == "v11" else "apkg-v18")
    decks = backend.list_decks()
    assert sum(d.total_cards for d in decks if len(d.path) == 1) > 0
    # The learner answers a few cards; time moves on between the answers.
    first = backend.next_card().card
    assert first is not None and first.queue == "new"
    assert first.question_html and first.answer_html
    for rating in (3, 1, 4, 2, 3):
        clock.advance(30)
        answer_all(backend, [rating])
    before = _picture(backend)
    assert before["counts"]["new"] + before["counts"]["learn"] > 0
    backend.close()

    # A plain restart (cache kept) shows the same state.
    backend = _open(tmp_path, clock)
    assert _picture(backend) == before
    backend.close()

    # The cache is thrown away: the event files alone give the same state and digest.
    (tmp_path / "data" / "local" / "learners" / "1" / "cache.sqlite").unlink()
    backend = _open(tmp_path, clock)
    assert _picture(backend) == before
    events_root = backend.layout.events_root
    assert rebuild.rebuild_digest(events_root, deck_cards=backend._cards) == before["digest"]
    lines = [ln for p in events_root.rglob("*.jsonl") for ln in p.read_text().splitlines()]
    assert len(lines) == 5 and all(json.loads(ln)["k"] == "rev" for ln in lines)
    backend.close()


def test_three_answers_then_undo_return_to_the_earlier_state(tmp_path: Path) -> None:
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
    answer_all(backend, [3, 4])
    after_two = _picture(backend)
    third = backend.next_card().card
    assert third is not None
    stale_token = third.card_token
    answer_all(backend, [3])
    assert _picture(backend)["digest"] != after_two["digest"]

    # Undo takes back the third answer: same digest, same next card, the card is new again.
    backend.undo()
    state = backend.next_card()
    assert state.card is not None and state.card.card_id == third.card_id
    assert state.card.card_token == stale_token
    assert _picture(backend) == after_two
    assert backend.card_details(third.card_id)["state"]["reps"] == 0
    # An answer sent for a card that changed in the meantime is refused.
    answer_all(backend, [3])
    with pytest.raises(StaleCardError):
        backend.answer(third.card_id, 3, ms=10, card_token=stale_token)

    # Undo reaches back through the older answers and then runs out.
    for _ in range(3):
        backend.undo()
    with pytest.raises(NothingToUndoError):
        backend.undo()
    assert backend.card_details(third.card_id)["history"] == []
    # Nothing was erased: four answers, four undo lines.
    lines = [
        json.loads(ln)
        for p in backend.layout.events_root.rglob("*.jsonl")
        for ln in p.read_text().splitlines()
    ]
    assert [x["k"] for x in lines].count("rev") == 4
    assert [x["k"] for x in lines].count("undo") == 4
    backend.close()


def test_days_pass_cards_graduate_and_actions_change_the_queue(tmp_path: Path) -> None:
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_csv_folder(tmp_path / "in"))
    deck = next(d for d in backend.list_decks() if d.name == "Spanish::Verbs")
    assert deck.counts.new == 3

    # Suspend, flag and mark change what the queue shows; undo brings the card back.
    card = backend.next_card(deck.deck_id).card
    assert card is not None
    backend.suspend(card.card_id, scope="card")
    state = backend.next_card(deck.deck_id)
    assert state.counts.new == 2 and state.card.card_id != card.card_id
    assert backend.card_details(card.card_id)["suspended"] is True
    backend.undo()
    assert backend.next_card(deck.deck_id).counts.new == 3
    backend.set_flag(card.card_id, 3)
    backend.toggle_mark(card.card_id)
    info = backend.card_details(card.card_id)
    assert info["flag"] == 3 and info["marked"] is True
    backend.bury(card.card_id, scope="card")
    assert backend.next_card(deck.deck_id).counts.new == 2

    # A buried card comes back on the next day. Good, Good graduates a new card to review.
    clock.advance(3600 * 24)
    state = backend.next_card(deck.deck_id)
    assert state.counts.new == 3
    graduated = state.card
    assert graduated is not None
    for _ in range(2):
        backend.answer(
            graduated.card_id, 3, ms=900, card_token=backend.next_card(deck.deck_id).card.card_token
        )
        clock.advance(11 * 60)
        backend.next_card(deck.deck_id)
    info = backend.card_details(graduated.card_id)
    assert info["state"]["ty"] == 2 and info["state"]["ivl"] >= 1
    assert info["state"]["reps"] == 2

    # Two days later it is due as a review card.
    clock.advance(3600 * 24 * 2)
    state = backend.next_card(deck.deck_id)
    assert state.counts.review == 1  # the queue mixes it in among the new cards
    # set_due moves it out, forget makes it new and resets the counts.
    backend.set_due(graduated.card_id, "30")
    assert backend.next_card(deck.deck_id).counts.review == 0
    assert backend.card_details(graduated.card_id)["state"]["due"] > "2027"
    backend.forget(graduated.card_id)
    info = backend.card_details(graduated.card_id)
    assert info["state"]["ty"] == 0 and info["state"]["reps"] == 0

    # FSRS-6 is a setting: the next answer is written by the other scheduler.
    backend.set_option("fsrs", "all", True)
    shown = backend.next_card(deck.deck_id).card
    assert shown is not None
    backend.answer(shown.card_id, 3, ms=700, card_token=shown.card_token)
    lines = [
        json.loads(ln)
        for p in backend.layout.events_root.rglob("*.jsonl")
        for ln in p.read_text().splitlines()
    ]
    last = max(lines, key=lambda x: x["seq"])
    assert last["sched"] == "fsrs6" and last["after"]["s"] is not None
    digest = backend.cache_digest()
    backend.rebuild_cache()
    assert backend.cache_digest() == digest
    backend.close()
