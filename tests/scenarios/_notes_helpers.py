"""Helpers of the note scenarios: a real LocalBackend behind the real app, over HTTP."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from _local_helpers import TZ, Clock
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.ids import derived_base32_id
from sunreeview.web.app import create_app

PORT = 49154
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN, "Content-Type": "application/json"}
DEFAULT_DECK = derived_base32_id("deck", "Default")


def open_backend(tmp_path: Path, clock: Clock | None = None) -> LocalBackend:
    return LocalBackend(tmp_path / "data", now=clock or Clock(), tz_offset_minutes=TZ)


def signed_in_client(backend: Any) -> TestClient:
    app = create_app(port=PORT, backend=backend)
    client = TestClient(app, base_url=ORIGIN)
    launch = app.state.policy.tokens.launch_value
    assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
    return client


def notetype_id(client: TestClient, name: str) -> str:
    kinds = client.get("/api/notetypes").json()
    return next(n["id"] for n in kinds if n["name"] == name)


def add_note(client: TestClient, ntid: str, fields: dict[str, str], **extra: Any) -> dict[str, Any]:
    body = {"deck_id": DEFAULT_DECK, "notetype_id": ntid, "fields": fields, **extra}
    resp = client.post("/api/notes", json=body, headers=JSON)
    assert resp.status_code == 201, resp.text
    return resp.json()
