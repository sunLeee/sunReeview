"""Scenario: the study screen edits, copies and deletes the card under review.

The screen derives the note id from the card id and calls the routes of the notes screen. The
first test walks the same calls over HTTP on a real LocalBackend. The second one checks that
the screen files carry the wiring (live region, dialogs, frame messages, extend call).
"""

from __future__ import annotations

import secrets
from pathlib import Path

from _local_helpers import Clock
from _notes_helpers import JSON, add_note, notetype_id, open_backend, signed_in_client

from sunreeview.web.study_api import STATIC_DIR


def test_review_edit_copy_and_delete_use_the_note_routes(tmp_path: Path) -> None:
    """The note of the shown card can be read, edited, copied and deleted by the screen's calls."""
    backend = open_backend(tmp_path, Clock())
    client = signed_in_client(backend)
    basic = notetype_id(client, "Basic")
    front = f"front-{secrets.token_hex(4)}"
    fixed = f"fixed-{secrets.token_hex(4)}"
    note = add_note(client, basic, {"Front": front, "Back": "back"})

    card = client.get("/api/study/next").json()["card"]
    note_id = card["card_id"].split("-")[0]  # what app.js does
    assert note_id == note["note_id"]

    loaded = client.get(f"/api/notes/{note_id}").json()
    assert loaded["fields"]["Front"] == front

    edited = client.put(
        f"/api/notes/{note_id}", json={"fields": {**loaded["fields"], "Front": fixed}}, headers=JSON
    )
    assert edited.status_code == 200, edited.text
    assert fixed in client.get("/api/study/next").json()["card"]["question_html"]

    copy = client.post(
        "/api/notes",
        json={
            "deck_id": loaded["deck_id"],
            "notetype_id": loaded["notetype_id"],
            "fields": loaded["fields"],
            "tags": loaded["tags"],
        },
        headers=JSON,
    )
    assert copy.status_code == 201, copy.text
    assert copy.json()["note_id"] != note_id

    assert client.delete(f"/api/notes/{note_id}", headers=JSON).status_code == 204
    remaining = client.get("/api/study/next").json()["card"]
    assert remaining["card_id"].split("-")[0] == copy.json()["note_id"]


def test_study_screen_files_carry_focus_typed_answer_and_extend_wiring() -> None:
    """The page announces card changes, shows the answer on a typed Enter and has the dialogs."""
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for needle in ('id="study-live"', 'id="edit-dialog"', 'id="delete-dialog"'):
        assert needle in html
    assert html.index("/static/editor/editor.js") < html.index("/static/app.js")
    for needle in (
        '"sunreeview-card-typed"',
        '"sunreeview-card-input"',
        "frameTyping",
        "/api/study/extend",
        'rate-btn[data-rating="3"]',
    ):
        assert needle in js
    assert "edit: withCard(plannedToast)" not in js
