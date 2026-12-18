"""Scenario lane 'defaults': a learner opens a fresh app and the course is already set.

No environment variable and no ``course.json``: the bundled ``course_defaults.json`` gives the
records repository and the OAuth client id, the sync status asks for the login (fake GitHub,
no call leaves the machine), and the settings dialog keeps both inputs folded.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _app_helpers import start_app  # noqa: E402
from _fake_github import start_fake_github  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC = REPO_ROOT / "src" / "sunreeview" / "web" / "static"
COURSE_REPO = "sunLeee/sunreeview-records"
COURSE_CLIENT_ID = "Ov23livWjLa2kAP27MfS"


def test_d1_fresh_app_uses_the_shipped_course_and_asks_for_the_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Defaults file alone: status is logged_out, the login uses the shipped client id."""
    base, state, stop = start_fake_github(with_keys=False)
    state.client_id = COURSE_CLIENT_ID  # the fake accepts only the id the app should send
    for name in ("SUNREEVIEW_GITHUB_CLIENT_ID", "SUNREEVIEW_OPERATOR_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUNREEVIEW_GITHUB_API_BASE", base)
    monkeypatch.setenv("SUNREEVIEW_GITHUB_BASE", base)
    data = tmp_path / "data"
    launch = tmp_path / "launch.txt"
    app = start_app(data, ["--launch-file", str(launch)], tmp_path)
    try:
        app.sign_in(launch.read_text(encoding="utf-8").strip())
        assert not (data / "course.json").exists()
        sync = app.json("GET", "/api/course")["sync"]
        assert sync["ready"] is True and sync["locked"] is None
        assert sync["operator_repo"] == COURSE_REPO
        assert sync["client_id"] == COURSE_CLIENT_ID
        assert sync["repo_source"] == sync["client_id_source"] == "defaults"
        assert app.json("GET", "/api/sync/status")["state"] == "logged_out"
        login = app.json("POST", "/api/sync/login/start", {})
        assert login["user_code"] and state.count("device_code") == 1
    finally:
        app.stop()
        stop()


def test_d2_settings_keep_the_course_inputs_folded() -> None:
    """The inputs sit in a closed 'Advanced' block; the page has no inline script or style."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    block = re.search(r'<details[^>]*id="course-advanced"[^>]*>(.*?)</details>', page, re.S)
    assert block is not None
    opening = page[block.start() : block.start() + page[block.start() :].index(">")]
    assert " open" not in opening  # folded until the script finds the course missing
    for field_id in ("course-repo", "course-client"):
        assert f'id="{field_id}"' in block.group(1)
    assert " style=" not in page
    sync_script = (STATIC / "sync.js").read_text(encoding="utf-8")
    assert "login.course" in sync_script and '"/api/course"' in sync_script


def test_d3_defaults_file_has_only_valid_public_values() -> None:
    """The shipped file holds exactly the two public values and both pass the checks."""
    from sunreeview.app.course_config import DEFAULTS_PATH, parse_client_id, parse_repo

    shipped = json.loads(DEFAULTS_PATH.read_text(encoding="utf-8"))
    assert shipped == {"client_id": COURSE_CLIENT_ID, "operator_repo": COURSE_REPO}
    assert parse_repo(shipped["operator_repo"]) == COURSE_REPO
    assert parse_client_id(shipped["client_id"]) == COURSE_CLIENT_ID
