"""Scenarios N3 and N4: bulk work, the trash, hostile input and the demo."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import Clock
from _notes_helpers import (
    DEFAULT_DECK,
    JSON,
    ORIGIN,
    add_note,
    notetype_id,
    open_backend,
    signed_in_client,
)
from starlette.testclient import TestClient

from sunreeview.web.app import create_app
from sunreeview.web.demo_settings import DemoSettingsBackend


def test_n3_bulk_tags_move_suspend_delete_and_hostile_input(tmp_path: Path) -> None:
    backend = open_backend(tmp_path, Clock())
    client = signed_in_client(backend)
    basic = notetype_id(client, "Basic")
    notes = [add_note(client, basic, {"Front": f"word{i}", "Back": f"b{i}"}) for i in range(4)]
    ids = [n["note_id"] for n in notes]
    other = backend.store.ensure_deck(("Other", "Sub"))

    def bulk(op: str, value: str | None = None, note_ids: list[str] | None = None):
        body = {"note_ids": note_ids or ids, "op": op, "value": value}
        return client.post("/api/notes/bulk", json=body, headers=JSON)

    assert bulk("add_tag", "hard").json() == {"changed": 4}
    assert bulk("add_tag", "hard").json() == {"changed": 0}
    listing = client.get("/api/notes", params={"q": "word", "sort": "field", "dir": "desc"}).json()
    assert listing["total"] == 4 and listing["items"][0]["fields"]["Front"] == "word3"
    assert all(n["tags"] == ["hard"] for n in listing["items"])
    assert bulk("remove_tag", "hard", ids[:1]).json() == {"changed": 1}
    assert client.get(f"/api/notes/{ids[0]}").json()["tags"] == []
    assert bulk("move", other.deck_id).json() == {"changed": 4}
    moved = client.get("/api/notes", params={"deck": other.deck_id, "limit": 2, "offset": 1}).json()
    assert moved["total"] == 4 and len(moved["items"]) == 2
    assert moved["items"][0]["deck_name"] == "Other::Sub"
    assert bulk("suspend", None, ids[:2]).json() == {"changed": 2}
    got = client.get(f"/api/notes/{ids[0]}").json()
    assert got["cards"][0]["suspended"] is True
    assert client.get("/api/decks").json()["decks"]  # the deck list still works
    assert bulk("unsuspend", None, ids[:2]).json() == {"changed": 2}
    # Delete: the file goes to the trash, the card's answer stays in the log.
    study = backend.next_card().card
    assert study is not None
    backend.answer(study.card_id, 3, ms=10, card_token=study.card_token)
    gone = backend.card_details(study.card_id)["note_id"]
    assert client.delete(f"/api/notes/{gone}", headers={"Origin": ORIGIN}).status_code == 204
    assert client.get(f"/api/notes/{gone}").status_code == 404
    trash = list((tmp_path / "data" / "local" / "trash").glob(f"{gone}-*.json"))
    assert len(trash) == 1
    events = backend._conn.execute("SELECT count(*) FROM events WHERE k = 'rev'").fetchone()[0]
    assert events == 1
    assert bulk("delete", None, ids).json()["changed"] == 3
    assert client.get("/api/notes").json()["total"] == 0

    # Hostile input is refused and nothing is written.
    bad_id = client.get("/api/notes/..%2F..%2Fetc%2Fpasswd")
    assert bad_id.status_code in (404, 400) and bad_id.status_code != 200
    assert client.get("/api/notes/AAAAAAAAAAAAAAAA").status_code == 404
    huge = client.post(
        "/api/notes",
        json={"deck_id": DEFAULT_DECK, "notetype_id": basic, "fields": {"Front": "x" * 300_000}},
        headers=JSON,
    )
    assert huge.status_code == 422 and huge.json()["code"] == "E_TOO_LARGE"
    giant = client.post(
        "/api/notes",
        content=b'{"fields": {"Front": "' + b"x" * 2_000_000 + b'"}}',
        headers=JSON,
    )
    assert giant.status_code == 413
    unknown = client.post(
        "/api/notes",
        json={"deck_id": DEFAULT_DECK, "notetype_id": "zzzzzzzzzzzz", "fields": {"Front": "a"}},
        headers=JSON,
    )
    assert unknown.status_code == 422 and unknown.json()["code"] == "E_UNKNOWN_NOTETYPE"
    path_ids = bulk("delete", None, ["../../../etc/passwd"])
    assert path_ids.status_code == 422 and path_ids.json()["code"] == "E_NOTE_ID"
    no_origin = client.post(
        "/api/notes",
        json={"deck_id": DEFAULT_DECK, "notetype_id": basic, "fields": {"Front": "a"}},
    )
    assert no_origin.status_code == 403
    bad_search = client.get("/api/notes", params={"q": '"open'})
    assert bad_search.status_code == 422
    assert bad_search.json()["code"] == "E_SEARCH" and bad_search.json()["pos"] == 0
    assert client.get("/api/notes").json()["total"] == 0
    backend.close()


def test_n4_demo_serves_the_notes_api_in_memory() -> None:
    app = create_app(port=49155, backend=DemoSettingsBackend())
    origin = "http://127.0.0.1:49155"
    headers = {"Origin": origin, "Content-Type": "application/json"}
    with TestClient(app, base_url=origin) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        listing = client.get("/api/notes", params={"q": "water"}).json()
        assert listing["total"] == 2
        types = {n["name"]: n["id"] for n in client.get("/api/notetypes").json()}
        deck = listing["items"][0]["deck_id"]
        made = client.post(
            "/api/notes",
            json={
                "deck_id": deck,
                "notetype_id": types["Basic"],
                "fields": {"Front": "Moon", "Back": "달"},
            },
            headers=headers,
        )
        assert made.status_code == 201
        nid = made.json()["note_id"]
        assert client.get(f"/api/notes/{nid}/preview").json()["question_html"] == "Moon"
        assert client.delete(f"/api/notes/{nid}", headers={"Origin": origin}).status_code == 204
        assert client.get(f"/api/notes/{nid}").status_code == 404
