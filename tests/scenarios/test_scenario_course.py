"""Scenario lane 'course': connect a course and turn on the teacher mode inside the app.

Two stories, both with a fake GitHub (no call leaves the machine):

* C1 a learner of the real app (own process, no restart) is local only, a bad repository name
  is refused and writes nothing, a good one makes the sync screen ask for the login,
* C2 a teacher turns the mode on: ``/ops`` opens, the token file is private, the token is in no
  answer and no log line, and turning the mode off closes the screen again.
"""

from __future__ import annotations

import json
import logging
import os
import stat
import sys
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _app_helpers import start_app  # noqa: E402
from _fake_github import start_fake_github  # noqa: E402

from sunreeview.app.course_runtime import CourseRuntime  # noqa: E402
from sunreeview.web.app import create_app  # noqa: E402
from sunreeview.web.course_api import course_routes  # noqa: E402
from sunreeview.web.demo_ops import build_demo_records  # noqa: E402

PORT = 49161
ORIGIN = f"http://127.0.0.1:{PORT}"
TOKEN = "ghp_secretTOKENvalue0123456789"
BAD_REPOS = ["https://github.com/course-ops/records", "/etc/passwd", "a/b/c", "owner/..", "x"]


def test_c1_saving_the_course_turns_sync_on_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bad name is refused with no file; a good one changes the sync status at once."""
    base, state, stop = start_fake_github(with_keys=False)
    for name in ("SUNREEVIEW_GITHUB_CLIENT_ID", "SUNREEVIEW_OPERATOR_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUNREEVIEW_GITHUB_API_BASE", base)
    monkeypatch.setenv("SUNREEVIEW_GITHUB_BASE", base)
    data = tmp_path / "data"
    launch = tmp_path / "launch.txt"
    app = start_app(data, ["--launch-file", str(launch)], tmp_path)
    try:
        app.sign_in(launch.read_text(encoding="utf-8").strip())
        status, _, body = app.request("GET", "/api/sync/status")
        assert status == 501 and json.loads(body)["error"] == "sync_unavailable"
        view = app.json("GET", "/api/course")
        assert view["sync"]["ready"] is False and view["sync"]["needs_client_id"] is True

        for bad in BAD_REPOS:
            status, _, body = app.request("POST", "/api/course/sync", {"operator_repo": bad})
            assert status == 400 and json.loads(body)["error"] == "bad_repo", bad
        status, _, body = app.request(
            "POST", "/api/course/sync", {"operator_repo": "a/b", "client_id": "not valid!"}
        )
        assert status == 400 and json.loads(body)["error"] == "bad_client_id"
        assert not (data / "course.json").exists()

        # No client id anywhere (no bundled default): the repository alone is not enough.
        view = app.json("POST", "/api/course/sync", {"operator_repo": "course-ops/records"})
        assert view["sync"]["ready"] is False and view["sync"]["needs_client_id"] is True
        assert app.request("GET", "/api/sync/status")[0] == 501

        view = app.json(
            "POST",
            "/api/course/sync",
            {"operator_repo": "course-ops/records", "client_id": state.client_id},
        )
        assert view["sync"]["ready"] is True and view["sync"]["locked"] is None
        assert json.loads((data / "course.json").read_text("utf-8")) == {
            "operator_repo": "course-ops/records",
            "client_id": state.client_id,
        }
        sync = app.json("GET", "/api/sync/status")  # same process: no restart
        assert sync["state"] == "logged_out"
        login = app.json("POST", "/api/sync/login/start", {})
        assert login["user_code"] and state.count("device_code") == 1
    finally:
        app.stop()
        stop()


def test_c2_teacher_mode_opens_the_operator_screen_and_keeps_the_token_private(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """On: /ops answers, the token file is 0600, no answer or log has the token; off closes it."""

    class StubLoop:
        """Stands for the mirror loop: a folder of demo records, no network."""

        def __init__(self, folder: Path) -> None:
            self.folder = folder
            self.started = self.stopped = False

        def attach(self, invalidate: object) -> None:
            return None

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

        def status(self) -> dict[str, object]:
            return {"refreshing": False, "error": None}

        def trigger(self) -> None:
            return None

    loops: list[StubLoop] = []

    def build(repo: str, data_dir: Path, token: str | None) -> StubLoop:
        assert repo == "course-ops/records" and token in (TOKEN, None)
        loops.append(StubLoop(build_demo_records(tmp_path / "records", date(2026, 12, 17))))
        return loops[-1]

    data = tmp_path / "data"
    data.mkdir()
    runtime = CourseRuntime(
        data, env={}, defaults_path=tmp_path / "none.json", mirror_builder=build
    )
    sync, _on_close = runtime.wire(None)
    app = create_app(
        port=PORT,
        extra_routes=course_routes(runtime, logger=logging.getLogger("sunreeview.web")),
        ops=runtime.ops,
        ops_mirror=runtime.ops,
        ops_dispatch=runtime.ops,
        sync_backend=sync,
    )
    origin = {"Origin": ORIGIN}
    with TestClient(app, base_url=ORIGIN) as api, caplog.at_level(logging.DEBUG):
        launch = app.state.policy.tokens.launch_value
        assert api.get(f"/?launch={launch}", follow_redirects=False).status_code == 303

        assert api.get("/ops").status_code == 200  # the page is always there
        off = api.get("/api/ops/learners")
        assert off.status_code == 409 and off.json()["error"] == "ops_not_enabled"

        url = "/api/course/ops"
        assert api.post(url, json={"records_repo": "course-ops/records"}).status_code == 403
        for body in (
            {"records_repo": "https://github.com/course-ops/records", "token": TOKEN},
            {"records_repo": "course-ops/records", "token": "bad token!"},
        ):
            assert api.post(url, json=body, headers=origin).status_code == 400
        assert sorted(p.name for p in data.iterdir()) == []  # nothing was written

        on = api.post(
            url, json={"records_repo": "course-ops/records", "token": TOKEN}, headers=origin
        )
        assert on.status_code == 200 and TOKEN not in on.text
        assert on.json()["ops"] == {
            "enabled": True,
            "records_repo": "course-ops/records",
            "has_token": True,
            "token_from_env": False,
        }
        token_file = data / "ops-token"
        assert token_file.read_text("ascii").strip() == TOKEN
        if os.name != "nt":
            assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
        assert json.loads((data / "ops.json").read_text("utf-8")) == {
            "records_repo": "course-ops/records"
        }

        learners = api.get("/api/ops/learners")  # no restart
        assert learners.status_code == 200 and learners.json()["learners"]
        assert api.get("/api/ops/dispatch").json()["available"] is True
        for path in ("/api/course", "/api/ops/records", "/api/ops/learners"):
            assert TOKEN not in api.get(path).text, path
        assert loops[0].started

        # A later start of the app reads the saved mode by itself.
        again = CourseRuntime(
            data, env={}, defaults_path=tmp_path / "none.json", mirror_builder=build
        )
        again.wire(None)
        assert again.ops.enabled
        again.on_close()

        cleared = api.post(
            url, json={"records_repo": "course-ops/records", "token": ""}, headers=origin
        )
        assert cleared.json()["ops"]["has_token"] is False and not token_file.exists()
        assert api.get("/api/ops/dispatch").json()["available"] is False

        off = api.post(f"{url}/off", json={}, headers=origin).json()
        assert off["ops"]["enabled"] is False and not (data / "ops.json").exists()
        assert api.get("/api/ops/learners").json()["error"] == "ops_not_enabled"
        assert loops[0].stopped
    assert TOKEN not in caplog.text
