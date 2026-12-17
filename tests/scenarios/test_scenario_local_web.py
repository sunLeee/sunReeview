"""Scenario G with the real backend: upload a deck, study it and fetch media over HTTP.

The server calls the backend from worker threads, so this also checks that the cache
connection works across threads.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from _local_helpers import TZ, Clock, write_v11_apkg
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.app import create_app
from sunreeview.web.backend import StudyBackend

PORT = 49153
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN, "Content-Type": "application/json"}


def test_a_learner_uploads_a_deck_and_studies_it_through_the_server(tmp_path: Path) -> None:
    pkg = write_v11_apkg(tmp_path / "words.apkg", {"0": b"PNGDATA"})
    with zipfile.ZipFile(pkg) as z:
        members = {n: z.read(n) for n in z.namelist() if n != "media"}
    with zipfile.ZipFile(pkg, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
        z.writestr("media", '{"0": "cat.png"}')
    backend = LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)
    assert isinstance(backend, StudyBackend)
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        up = client.post(
            "/api/import/upload",
            params={"name": "words.apkg"},
            content=pkg.read_bytes(),
            headers={"Origin": ORIGIN, "Content-Type": "application/octet-stream"},
        )
        assert up.status_code == 200, up.text
        assert up.json()["notes_added"] == 6 and up.json()["media_added"] == 1
        decks = client.get("/api/decks").json()["decks"]
        assert [d["name"] for d in decks] == ["Lang", "Lang::Korean"]
        card = client.get("/api/study/next", params={"deck": decks[0]["deck_id"]}).json()["card"]
        assert card["queue"] == "new" and set(card["intervals"]) == {"1", "2", "3", "4"}
        body = {
            "card_id": card["card_id"],
            "rating": 3,
            "ms": 900,
            "card_token": card["card_token"],
        }
        done = client.post("/api/study/answer", json=body, headers=JSON)
        assert done.status_code == 200, done.text
        assert done.json()["event_id"].startswith("d-")
        assert done.json()["next"]["card"]["card_id"] != card["card_id"]
        stale = client.post("/api/study/answer", json=body, headers=JSON)
        assert stale.status_code == 409
        assert client.get("/media/cat.png").content == b"PNGDATA"
        assert client.get("/media/nothing.png").status_code == 404
    backend.close()
