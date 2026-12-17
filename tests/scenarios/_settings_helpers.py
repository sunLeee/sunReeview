"""Helpers of the settings scenarios: a file-backed ``SettingsBackend`` made of real modules.

The backend writes ``cfg`` lines with the real event writer, keeps the real SQLite cache up to
date after each line, and keeps the teacher preset as a real JSON file of a deck repository.
It stands in for the collection backend that a later step writes.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from sunreeview import events as ev
from sunreeview.store import append, contentrepo, eventlog, rebuild
from sunreeview.store import cache as ca
from sunreeview.web.app import create_app
from sunreeview.web.backend import NotFoundError
from sunreeview.web.settings_api import SettingsInputs

PORT = 49152
ORIGIN = f"http://127.0.0.1:{PORT}"
DEV = "d-k3q7x2m6a4tb"
GITHUB_ID = "4242"
DECK = "m5xk2r7tq3ab"
PRESET = "p5xk2r7tq3ab"
T0 = 1797471000000
JSON_HEADERS = {"Origin": ORIGIN, "Content-Type": "application/json"}


class FileSettingsBackend:
    """Learner folder (event files and cache) plus a deck repository folder (presets)."""

    def __init__(self, root: Path) -> None:
        self.layout = eventlog.LocalLayout.for_user(root / "learner", GITHUB_ID)
        self.repo = root / "deckrepo"
        self.repo.mkdir(parents=True)
        self.cache_path = root / "cache.sqlite"
        self.now = T0
        self.writer = eventlog.EventLogWriter(
            self.layout, DEV, clock=lambda: self.now, durable=False
        ).open()

    def close(self) -> None:
        self.writer.close()

    # ----- the preset file ------------------------------------------------------------

    @property
    def preset_path(self) -> Path:
        return self.repo / contentrepo.preset_relpath(PRESET)

    def put_preset(self, values: Mapping[str, Any]) -> None:
        self.preset_path.parent.mkdir(parents=True, exist_ok=True)
        self.preset_path.write_text(json.dumps(values, sort_keys=True), encoding="utf-8")

    # ----- SettingsBackend ------------------------------------------------------------

    def cfg_state(self) -> dict[tuple[str, str], Any]:
        # One connection per call: the server runs backend calls in worker threads.
        conn = ca.connect(self.cache_path)
        try:
            rebuild.update_cache(conn, self.layout.events_root)  # also creates a new cache
            rows = conn.execute("SELECT key, scope, val FROM cfg").fetchall()
        finally:
            conn.close()
        return {(key, scope): json.loads(val) for key, scope, val in rows}

    def settings_inputs(self, deck_id: str) -> SettingsInputs:
        if deck_id != DECK:
            raise NotFoundError("There is no such deck.")
        preset = None
        if self.preset_path.is_file():
            preset = json.loads(self.preset_path.read_text(encoding="utf-8"))
        return SettingsInputs(
            deck_id=deck_id,
            deck_name="Test deck",
            preset_id=PRESET,
            preset=preset,
            cfg=self.cfg_state(),
        )

    def write_cfg(self, key: str, scope: str, val: Any) -> None:
        self.now += 1000
        conn = ca.connect(self.cache_path)
        try:
            out = append.append_new_and_update_cache(
                self.writer,
                lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key=key, scope=scope, val=val),
                conn,
            )
        finally:
            conn.close()
        assert out.cache_error is None

    def write_preset(self, preset_id: str, values: Mapping[str, Any]) -> None:
        assert preset_id == PRESET
        current = (
            json.loads(self.preset_path.read_text("utf-8")) if self.preset_path.is_file() else {}
        )
        for name, value in values.items():
            if value is None:
                current.pop(name, None)
            else:
                current[name] = value
        self.put_preset(current)

    # ----- what is on disk ------------------------------------------------------------

    def log_lines(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for path in sorted(self.layout.events_root.rglob("*.jsonl")):
            out += [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]
        return out


def web_client(backend: Any) -> Iterator[TestClient]:
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield client


def post(client: TestClient, changes: dict[str, Any], deck: str = DECK):
    return client.post(
        "/api/settings", json={"deck": deck, "changes": changes}, headers=JSON_HEADERS
    )
