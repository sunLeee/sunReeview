"""Scenario lane 'app': the app starts from nothing, serves the screen and stops cleanly.

Real process (``python -m sunreeview``, no window, port 0), a real data folder in tmp_path, real
HTTP. The window itself (pywebview) is not opened here.
"""

from __future__ import annotations

import json
import signal
from pathlib import Path

from _app_helpers import start_app

from sunreeview.web.instance import INFO_NAME, LOCK_NAME


def test_bare_start_makes_the_data_folder_and_answers_health(tmp_path: Path) -> None:
    data = tmp_path / "new" / "data"
    app = start_app(data, [], tmp_path)
    try:
        assert data.is_dir() and (data / LOCK_NAME).exists()
        status, _, body = app.request("GET", "/health")
        assert status == 200 and json.loads(body) == {"status": "ok"}
        assert (data / INFO_NAME).exists()  # a second run can find this one
        status, _, _ = app.request("GET", "/")  # the screen needs the launch value
        assert status == 401
    finally:
        code = app.stop()
    assert code == 0
    assert not (data / INFO_NAME).exists()  # clean shutdown removes the pointer


def test_signed_in_client_gets_screen_static_files_decks_and_first_run(tmp_path: Path) -> None:
    data = tmp_path / "data"
    launch = tmp_path / "launch.txt"
    app = start_app(data, ["--launch-file", str(launch)], tmp_path)
    try:
        app.sign_in(launch.read_text(encoding="utf-8").strip())
        status, headers, body = app.request("GET", "/")
        assert status == 200 and b"<html" in body.lower()
        status, headers, body = app.request("GET", "/static/app.js")
        assert status == 200 and "javascript" in headers["content-type"]
        decks = app.json("GET", "/api/decks")
        assert decks is not None
        # First-run hint comes from the server and ends when the user dismisses it.
        state = app.json("GET", "/api/state")
        assert state["first_run"] is True and state["highlight_import"] is True
        assert state["backend"] in {"local", "demo"}
        assert "~" in state["data_dir"] or str(tmp_path) in state["data_dir"]
        done = app.json("POST", "/api/state/first-run-done", {})
        assert done["first_run"] is False and done["hint"] is None
    finally:
        assert app.stop() == 0


def test_first_run_stays_dismissed_after_a_restart(tmp_path: Path) -> None:
    data = tmp_path / "data"
    for run in range(2):
        launch = tmp_path / f"launch{run}.txt"
        app = start_app(data, ["--launch-file", str(launch)], tmp_path)
        try:
            app.sign_in(launch.read_text(encoding="utf-8").strip())
            state = app.json("GET", "/api/state")
            assert state["first_run"] is (run == 0)
            if run == 0:
                app.json("POST", "/api/state/first-run-done", {})
        finally:
            assert app.stop() == 0


def test_second_instance_points_to_the_first_and_exits(tmp_path: Path) -> None:
    data = tmp_path / "data"
    first = start_app(data, [], tmp_path)
    try:
        import os
        import subprocess
        import sys

        env = dict(os.environ, NO_WINDOW="1", SUNREEVIEW_DATA_DIR=str(data))
        second = subprocess.run(
            [sys.executable, "-I", "-m", "sunreeview"],
            cwd=tmp_path,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert second.returncode == 3
        assert f"127.0.0.1:{first.port}" in second.stderr
        status, _, _ = first.request("GET", "/health")
        assert status == 200  # the first one is not disturbed
    finally:
        first.proc.send_signal(signal.SIGINT)
        assert first.proc.wait(timeout=20) == 0
