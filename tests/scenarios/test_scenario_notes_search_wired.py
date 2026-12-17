"""GET /api/notes runs the search engine: operators, E_SEARCH errors, edits and the demo."""

from __future__ import annotations

from pathlib import Path

from _notes_helpers import JSON, add_note, notetype_id, open_backend, signed_in_client
from starlette.testclient import TestClient

from sunreeview.web.app import create_app
from sunreeview.web.demo_backend import DemoBackend


def test_real_backend_search_operators_and_errors(tmp_path: Path) -> None:
    client = signed_in_client(open_backend(tmp_path))
    basic = notetype_id(client, "Basic")
    add_note(client, basic, {"Front": "apple", "Back": "fruit"}, tags=["food"])
    add_note(client, basic, {"Front": "bolt", "Back": "metal"})

    def ids(q: str) -> int:
        resp = client.get("/api/notes", params={"q": q})
        assert resp.status_code == 200, resp.text
        return resp.json()["total"]

    assert ids("") == 2
    assert ids("apple") == 1
    assert ids("tag:food") == 1
    assert ids("-tag:food") == 1
    assert ids("is:new") == 2
    assert ids("is:due") == 0
    assert ids("front:b*") == 1
    assert ids("deck:Default") == 2

    bad = client.get("/api/notes", params={"q": '"unclosed'})
    assert bad.status_code == 422
    body = bad.json()
    assert body["code"] == "E_SEARCH" and isinstance(body["pos"], int)


def test_edit_shows_in_next_search(tmp_path: Path) -> None:
    client = signed_in_client(open_backend(tmp_path))
    note = add_note(client, notetype_id(client, "Basic"), {"Front": "apple", "Back": "x"})
    assert client.get("/api/notes", params={"q": "pear"}).json()["total"] == 0
    resp = client.put(
        f"/api/notes/{note['note_id']}", json={"fields": {"Front": "pear"}}, headers=JSON
    )
    assert resp.status_code == 200, resp.text
    assert client.get("/api/notes", params={"q": "pear"}).json()["total"] == 1
    assert client.get("/api/notes", params={"q": "apple"}).json()["total"] == 0


def test_demo_search(tmp_path: Path) -> None:
    app = create_app(port=49154, backend=DemoBackend())
    client = TestClient(app, base_url="http://127.0.0.1:49154")
    client.get(f"/?launch={app.state.policy.tokens.launch_value}", follow_redirects=False)
    everything = client.get("/api/notes").json()["total"]
    assert everything > 0
    assert client.get("/api/notes", params={"q": "is:new"}).json()["total"] == everything
    assert client.get("/api/notes", params={"q": "tag:korean"}).json()["total"] > 0
    assert client.get("/api/notes", params={"q": "is:review"}).json()["total"] == 0
    assert client.get("/api/notes", params={"q": "(a"}).status_code == 422


def test_preview_has_card_frame_urls(tmp_path: Path) -> None:
    client = signed_in_client(open_backend(tmp_path))
    note = add_note(client, notetype_id(client, "Basic"), {"Front": "apple", "Back": "fruit"})
    body = client.get(f"/api/notes/{note['note_id']}/preview", params={"card": 0}).json()
    assert body["question_url"].startswith("/card/frame/")
    assert body["answer_url"].startswith("/card/frame/")
    frame = client.get(body["answer_url"])
    assert frame.status_code == 200 and "fruit" in frame.text
