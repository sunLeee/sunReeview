"""Scenario: the teacher's private copy of the join code (2026-12-21 decision).

The ops CLI saves the plain code in the app data folder (mode 0600). The teacher-mode API shows
it only with a session, a machine without the file gets ``null``, and the value never appears
in the log, the records folder or any other answer. Codes are random: no fixed code is used.
"""

from __future__ import annotations

import functools
import logging
import secrets
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sunreeview.app.applog import setup_file_log
from sunreeview.app.join_code_store import JOIN_CODE_FILE, read_join_code
from sunreeview.cli import main as cli_main
from sunreeview.stats.teacher import OpsReader
from sunreeview.web.app import create_app

PORT = 49161
ORIGIN = f"http://127.0.0.1:{PORT}"
URL = "/api/ops/join-code"


def set_code(monkeypatch: pytest.MonkeyPatch, records: Path, code: str) -> int:
    monkeypatch.setattr("getpass.getpass", lambda prompt="": code)
    return cli_main(["ops", "set-join-code", str(records)])


def open_client(records: Path, data_dir: Path, *, login: bool = True) -> tuple[TestClient, object]:
    app = create_app(
        port=PORT,
        ops=OpsReader(records),
        ops_join_code=functools.partial(read_join_code, data_dir),
    )
    client = TestClient(app, base_url=ORIGIN)
    if login:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
    return client, app


def test_j1_the_cli_keeps_a_private_copy_and_only_a_session_can_read_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "teacher-data"
    monkeypatch.setenv("SUNREEVIEW_DATA_DIR", str(data_dir))
    records = tmp_path / "records"
    assert (
        cli_main(
            [
                "ops",
                "init-records-repo",
                str(records),
                "--records-repo",
                "teacher/records",
                "--enroll",
                "closed",
            ]
        )
        == 0
    )
    assert not (data_dir / JOIN_CODE_FILE).exists()
    first = "j1-" + secrets.token_urlsafe(18)
    assert set_code(monkeypatch, records, first) == 0

    stored = data_dir / JOIN_CODE_FILE
    assert stored.read_text("utf-8").strip() == first
    if sys.platform != "win32":  # Windows does not enforce the mode (the user profile guards it)
        assert stored.stat().st_mode & 0o777 == 0o600
        assert data_dir.stat().st_mode & 0o777 == 0o700

    log_file = setup_file_log(data_dir)
    client, app = open_client(records, data_dir)
    try:
        policy = app.state.policy
        shown = client.get(URL)
        assert shown.status_code == 200 and shown.json() == {"join_code": first}
        assert shown.headers["cache-control"] == "no-store"
        # Without the session cookie the route answers like every other protected route.
        anon, _ = open_client(records, data_dir, login=False)
        refused = anon.get(URL)
        assert refused.status_code in (401, 403) and first not in refused.text
        # A machine without the file (a learner computer) gets null.
        empty, _ = open_client(records, tmp_path / "learner-data")
        assert empty.get(URL).json() == {"join_code": None}

        # The server logger scrubs the stored code like a token.
        policy.logger.warning("something went wrong with %s", first)
        others = [client.get(path).text for path in ("/ops", "/api/ops/cohort", "/api/ops/metrics")]
        assert all(first not in text for text in others)

        # A second code replaces the first one; nothing of the first stays.
        second = "j1b-" + secrets.token_urlsafe(18)
        assert set_code(monkeypatch, records, second) == 0
        assert client.get(URL).json() == {"join_code": second}
        assert sorted(p.name for p in data_dir.iterdir() if p.is_file()) == [JOIN_CODE_FILE]
    finally:
        client.close()
        root = logging.getLogger("sunreeview")  # setup_file_log leaves its handler on the logger
        for handler in list(root.handlers):
            if getattr(handler, "baseFilename", None) == str(log_file):
                handler.close()
                root.removeHandler(handler)

    # Only the join-code file holds a code: not the log, not the records folder.
    assert log_file is not None and "[redacted]" in log_file.read_text("utf-8")
    for path in tmp_path.rglob("*"):
        if path.is_file() and path != stored:
            data = path.read_bytes()
            assert first.encode() not in data and second.encode() not in data, path
    assert stored.read_text("utf-8").strip() == second


def test_j2_a_failed_save_still_publishes_the_key_and_never_prints_the_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SUNREEVIEW_DATA_DIR", str(blocker))  # the data folder cannot be made
    records = tmp_path / "records"
    assert (
        cli_main(
            [
                "ops",
                "init-records-repo",
                str(records),
                "--records-repo",
                "teacher/records",
                "--enroll",
                "closed",
            ]
        )
        == 0
    )
    code = "j2-" + secrets.token_urlsafe(18)
    assert set_code(monkeypatch, records, code) == 0
    out = capsys.readouterr()
    assert "course.json" in out.out and "not saved" in out.out
    assert code not in out.out + out.err
    assert '"join_public_key": "' in (records / "course.json").read_text("utf-8")
