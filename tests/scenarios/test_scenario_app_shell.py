"""Scenario lane 'app': the app starts from nothing, serves the screen and stops cleanly.

Real process (``python -m sunreeview``, no window, port 0), a real data folder in tmp_path, real
HTTP. The window itself (pywebview) is not opened here.
"""

from __future__ import annotations

import json
import signal
import threading
from pathlib import Path

import _app_helpers
from _app_helpers import ask_to_stop, start_app

from sunreeview.web import server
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


def test_second_instance_exits_ok_and_leaves_an_open_request(tmp_path: Path) -> None:
    data = tmp_path / "data"
    first = start_app(data, [], tmp_path)
    try:
        import os
        import subprocess
        import sys

        env = dict(os.environ, NO_WINDOW="1", SUNREEVIEW_DATA_DIR=str(data))
        second = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-m", "sunreeview"],
            cwd=tmp_path,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        assert second.returncode == 0
        assert "already running" in second.stderr
        assert f"127.0.0.1:{first.port}" not in second.stderr
        status, _, _ = first.request("GET", "/health")
        assert status == 200  # the first one is not disturbed
    finally:
        ask_to_stop(first.proc, interrupt=True)
        assert first.proc.wait(timeout=20) == 0


def test_clean_stop_on_windows_is_ctrl_break_and_the_server_listens_for_it(monkeypatch) -> None:
    """The Windows branch (no SIGTERM there) sends Ctrl-Break and the server handles SIGBREAK."""
    sent: list[int] = []

    class FakeProc:
        def send_signal(self, number: int) -> None:
            sent.append(number)

    monkeypatch.setattr(_app_helpers, "IS_WINDOWS", True)
    monkeypatch.setattr(signal, "CTRL_BREAK_EVENT", 1234, raising=False)
    ask_to_stop(FakeProc())  # type: ignore[arg-type]  # fake proc has only the used methods
    monkeypatch.setattr(_app_helpers, "IS_WINDOWS", False)
    ask_to_stop(FakeProc(), interrupt=True)  # type: ignore[arg-type]  # fake proc has only the used methods
    assert sent == [1234, signal.SIGINT]

    handlers: dict[int, object] = {}
    monkeypatch.setattr(signal, "SIGBREAK", 21, raising=False)
    monkeypatch.setattr(signal, "signal", lambda number, fn: handlers.update({number: fn}))
    stop = threading.Event()
    server._install_signal_handlers(stop)
    assert {signal.SIGINT, signal.SIGTERM, 21} <= set(handlers)
    handlers[21](21, None)  # type: ignore[operator]  # handler is stored as object
    assert stop.is_set()
