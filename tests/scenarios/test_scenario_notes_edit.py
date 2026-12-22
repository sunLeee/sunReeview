"""Scenarios N1 and N2: a learner adds a note, studies it, edits it, and edits a cloze note."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import Clock
from _notes_helpers import DEFAULT_DECK, JSON, add_note, notetype_id, open_backend, signed_in_client

from sunreeview.store import rebuild


def test_n1_add_study_edit_keeps_the_learning_record(tmp_path: Path) -> None:
    clock = Clock()
    backend = open_backend(tmp_path, clock)
    client = signed_in_client(backend)
    basic = notetype_id(client, "Basic")
    note = add_note(client, basic, {"Front": "<b>bonjour</b>", "Back": "hello"}, tags=["fr", "a b"])
    assert note["tags"] == ["a_b", "fr"] and note["deck_name"] == "Default"
    [card] = note["cards"]
    assert card["state"] == "new" and card["due"] is None and not card["suspended"]
    # The new card is in the study queue; the learner answers it.
    study = client.get("/api/study/next").json()["card"]
    assert study["card_id"] == card["card_id"] and "bonjour" in study["question_html"]
    answered = client.post(
        "/api/study/answer",
        json={
            "card_id": study["card_id"],
            "rating": 3,
            "ms": 800,
            "card_token": study["card_token"],
        },
        headers=JSON,
    )
    assert answered.status_code == 200, answered.text
    clock.advance(60)
    # The field is edited. The note id and the card id stay, the record stays, the render is new.
    edited = client.put(
        f"/api/notes/{note['note_id']}", json={"fields": {"Front": "salut"}}, headers=JSON
    )
    assert edited.status_code == 200, edited.text
    after = edited.json()
    assert after["note_id"] == note["note_id"] and after["fields"]["Front"] == "salut"
    assert after["fields"]["Back"] == "hello"
    assert [c["card_id"] for c in after["cards"]] == [card["card_id"]]
    assert after["cards"][0]["state"] != "new"
    info = backend.card_details(card["card_id"])
    assert [h["rating"] for h in info["history"]] == [3]
    preview = client.get(f"/api/notes/{note['note_id']}/preview", params={"card": 0}).json()
    assert "salut" in preview["question_html"] and "bonjour" not in preview["answer_html"]
    # The same first field twice is allowed but warned about.
    twin = client.post(
        "/api/notes",
        json={"deck_id": DEFAULT_DECK, "notetype_id": basic, "fields": {"Front": "salut"}},
        headers=JSON,
    )
    assert twin.status_code == 201 and twin.json()["warnings"] == ["duplicate_first_field"]
    # A restart shows the same notes and the same cache digest as a full rebuild.
    digest = backend.cache_digest()
    backend.close()
    reopened = open_backend(tmp_path, clock)
    assert reopened.get_note(note["note_id"])["fields"]["Front"] == "salut"
    reopened.rebuild_cache()
    assert reopened.cache_digest() == digest
    reopened.close()


def test_n2_cloze_numbers_add_cards_and_orphan_the_removed_one(tmp_path: Path) -> None:
    clock = Clock()
    backend = open_backend(tmp_path, clock)
    cloze = next(n["id"] for n in backend.notetypes() if n["name"] == "Cloze")
    note = backend.add_note(DEFAULT_DECK, cloze, {"Text": "{{c1::Seoul}} and {{c2::Busan}}"})
    c1, c2 = (c["card_id"] for c in note["cards"])
    state = backend.next_card()
    assert state.card is not None and state.card.card_id == c1
    backend.answer(c1, 3, ms=500, card_token=state.card.card_token)
    clock.advance(30)
    # c3 is added and c1 is removed in one edit.
    text = "{{c2::Busan}} and {{c3::Daegu}}"
    edited = backend.update_note(note["note_id"], fields={"Text": text})
    assert edited["note_id"] == note["note_id"]
    cards = {c["ord"]: c for c in edited["cards"]}
    assert sorted(cards) == [1, 2] and cards[1]["card_id"] == c2
    assert cards[2]["state"] == "new"
    queue = {backend.next_card().card.card_id}  # type: ignore[union-attr]  # a card is due in this test
    assert queue <= {c2, cards[2]["card_id"]}
    # c1 is an orphan: it is not a card of the deck, but its answer is still in the log.
    assert c1 not in {c["card_id"] for c in backend.get_note(note["note_id"])["cards"]}
    assert (
        backend._conn.execute("SELECT count(*) FROM cards WHERE card_key = ?", (c1,)).fetchone()[0]
        == 1
    )
    backend.rebuild_cache()
    digest = backend.cache_digest()
    rows = backend._conn.execute("SELECT count(*) FROM events WHERE k = 'rev'").fetchone()[0]
    assert rows == 1
    backend.close()
    reopened = open_backend(tmp_path, clock)
    assert reopened.cache_digest() == digest
    rebuild.update_cache(reopened._conn, reopened.layout.events_root, full=True)
    reopened.close()
