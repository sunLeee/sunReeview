"""Helpers of the deck management scenarios: log line counts and a small HTTP client."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import TZ, Clock, answer_all, write_v11_apkg
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.app import create_app

PORT = 49154
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN, "Content-Type": "application/json"}


def log_lines(backend: LocalBackend) -> int:
    """Number of lines in all event files (the log is append-only)."""
    return sum(
        len(p.read_bytes().splitlines()) for p in backend.layout.events_root.rglob("*.jsonl")
    )


def open_backend(tmp_path: Path, clock: Clock | None = None) -> LocalBackend:
    return LocalBackend(tmp_path / "data", now=clock or Clock(), tz_offset_minutes=TZ)


def imported_backend(tmp_path: Path, answers: int = 3) -> tuple[LocalBackend, Clock]:
    """A backend with the small package imported (decks ``Lang`` and ``Lang::Korean``)."""
    clock = Clock()
    backend = open_backend(tmp_path, clock)
    backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
    for _ in range(answers):
        clock.advance(30)
        answer_all(backend, [3])
    return backend, clock


def deck_ids(backend: LocalBackend) -> dict[str, str]:
    return {d.name: d.deck_id for d in backend.list_decks()}


def client_for(backend: LocalBackend) -> TestClient:
    app = create_app(port=PORT, backend=backend)
    client = TestClient(app, base_url=ORIGIN)
    launch = app.state.policy.tokens.launch_value
    assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
    return client
