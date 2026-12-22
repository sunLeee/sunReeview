"""Scenario N5: a teacher makes empty decks from the notes screen and types notes into them."""

from __future__ import annotations

import secrets
from pathlib import Path

from _local_helpers import Clock
from _notes_helpers import JSON, add_note, notetype_id, open_backend, signed_in_client


def test_n5_create_empty_decks_then_type_notes_into_them(tmp_path: Path) -> None:
    backend = open_backend(tmp_path, Clock())
    client = signed_in_client(backend)
    basic = notetype_id(client, "Basic")
    unit = f"Unit {secrets.token_hex(3)}"

    made = client.post("/api/notes/decks", json={"name": f"{unit}::Part 1"}, headers=JSON)
    assert made.status_code == 201, made.text
    deck = made.json()
    assert deck["name"] == f"{unit}::Part 1" and deck["created"] is True
    names = {d["name"] for d in client.get("/api/decks").json()["decks"]}
    assert {unit, f"{unit}::Part 1"} <= names
    # The same name again (any case) is the same deck, not an error and not a second deck.
    again = client.post("/api/notes/decks", json={"name": f"{unit.lower()}::part 1"}, headers=JSON)
    assert again.status_code == 200 and again.json()["deck_id"] == deck["deck_id"]
    assert again.json()["created"] is False
    # The new deck takes a note, and the listing shows it there.
    note = add_note(client, basic, {"Front": "q", "Back": "a"}, deck_id=deck["deck_id"])
    assert note["deck_name"] == f"{unit}::Part 1"
    # Bad names are refused with a clear code and make nothing.
    for bad in ("", "  ", "A::::B", "x\x00y", 5):
        resp = client.post("/api/notes/decks", json={"name": bad}, headers=JSON)
        assert resp.status_code in (400, 422), (bad, resp.text)
    assert len(client.get("/api/decks").json()["decks"]) == len(names)
    # It is still there after a restart.
    backend.close()
    reopened = open_backend(tmp_path, Clock())
    assert {d.name for d in reopened.store.decks.values()} >= {unit, f"{unit}::Part 1"}
    reopened.close()
