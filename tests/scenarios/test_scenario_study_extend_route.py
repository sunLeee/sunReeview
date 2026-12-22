"""Scenario: "Study more" over HTTP raises today's limit and the learner sees more cards."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import TZ, Clock, write_csv_folder
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.app import create_app

PORT = 49154
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN, "Content-Type": "application/json"}


def test_study_more_raises_the_limit_and_refuses_bad_counts(tmp_path: Path) -> None:
    backend = LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)
    backend.import_file(write_csv_folder(tmp_path / "in"))
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        before = client.get("/api/study/next").json()["counts"]
        ok = client.post("/api/study/extend", json={"new": 5}, headers=JSON)
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["action"] == "extend" and body["new"] == 5 and "next" in body
        after = body["next"]["counts"]
        assert after["new"] >= before["new"]
        for bad in ({}, {"new": 0, "review": 0}, {"new": -1}, {"new": "5"}, {"new": 10**6}):
            assert client.post("/api/study/extend", json=bad, headers=JSON).status_code == 400
        assert (
            client.post("/api/study/extend", json={"new": 1, "x": 1}, headers=JSON).status_code
            == 400
        )
    backend.close()
