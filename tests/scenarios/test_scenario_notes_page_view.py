"""Scenario N6: a notes page reads only its own cards, with the JSON of the full snapshot."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import Clock
from _notes_helpers import JSON, add_note, notetype_id, open_backend, signed_in_client


def test_n6_page_view_matches_the_whole_collection_snapshot(tmp_path: Path) -> None:
    backend = open_backend(tmp_path, Clock())
    client = signed_in_client(backend)
    basic = notetype_id(client, "Basic")
    reverse = notetype_id(client, "Basic (and reversed card)")
    notes = [
        add_note(client, basic if i % 2 else reverse, {"Front": f"w{i}", "Back": "b"}, tags=["t"])
        for i in range(6)
    ]
    # Mixed card states: one answered, one suspended, one flagged, one with a tag override.
    study = client.get("/api/study/next").json()["card"]
    body = {"card_id": study["card_id"], "rating": 3, "ms": 500, "card_token": study["card_token"]}
    assert client.post("/api/study/answer", json=body, headers=JSON).status_code == 200
    client.post(
        "/api/notes/bulk",
        json={"note_ids": [notes[1]["note_id"]], "op": "suspend", "value": None},
        headers=JSON,
    )
    client.post(
        "/api/notes/bulk",
        json={"note_ids": [notes[2]["note_id"]], "op": "add_tag", "value": "extra"},
        headers=JSON,
    )
    flagged = notes[3]["cards"][0]["card_id"]
    flag = client.post("/api/study/flag", json={"card_id": flagged, "flag": 2}, headers=JSON)
    assert flag.status_code == 200, flag.text
    listing = backend.list_notes(sort="field", limit=50)
    snap = backend._snapshot()
    by_note = backend._cards_by_note()
    offset = backend._offset_minutes(snap.now_epoch)
    register = backend._tag_register()
    expected = [
        backend._note_json(
            backend.store.notes[item["note_id"]],
            snap,
            by_note.get(item["note_id"], []),
            register.get(item["note_id"], {}),
            offset,
        )
        for item in listing["items"]
    ]
    assert listing["items"] == expected and listing["total"] == 6
    assert {c["flag"] for n in listing["items"] for c in n["cards"]} >= {0, 2}
    # A note added after the first listing shows up (the by-note index is not stale).
    fresh = add_note(client, basic, {"Front": "late", "Back": "b"})
    assert backend.list_notes(q="late")["items"][0]["cards"] == fresh["cards"]
