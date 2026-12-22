"""Scenarios for the windowed app: no stdout, and a window that cannot open."""

from __future__ import annotations

import http.client
import os
import signal
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from sunreeview.app import shell

NO_STDOUT_RUNNER = """
import sys
sys.stdout = None  # what a windowed PyInstaller exe on Windows has
sys.stderr = None
from sunreeview.web.launcher import main
sys.exit(main(["serve", "--data-dir", sys.argv[1], "--launch-file", sys.argv[2]]))
"""


def test_serve_starts_and_stops_when_stdout_and_stderr_are_none(tmp_path: Path) -> None:
    """A process without stdout serves /health, writes logs/app.log and exits 0 on SIGTERM."""
    data_dir, launch_file = tmp_path / "data", tmp_path / "launch.url"
    env = {**os.environ, "NO_WINDOW": "1"}
    proc = subprocess.Popen(
        [sys.executable, "-c", NO_STDOUT_RUNNER, str(data_dir), str(launch_file)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    try:
        deadline = time.monotonic() + 60
        port = None
        while port is None and time.monotonic() < deadline and proc.poll() is None:
            try:
                port = urlsplit(launch_file.read_text(encoding="utf-8").strip()).port
            except (OSError, ValueError):
                time.sleep(0.1)
        assert port is not None, proc.stderr.read().decode() if proc.poll() is not None else ""
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/health")
        assert conn.getresponse().status == 200
        conn.close()
    finally:
        if proc.poll() is None:
            if sys.platform == "win32":
                proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]  # win32-only attribute
            else:
                proc.terminate()
        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise
    assert code == 0
    assert "Traceback" not in proc.stderr.read().decode()
    assert (data_dir / "logs" / "app.log").is_file()


def test_window_failure_falls_back_to_the_browser_and_logs_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """When pywebview cannot start, the system browser path runs and the failure is logged."""

    class Policy:
        def launch_url(self) -> str:
            return "http://127.0.0.1:1/?launch=x"

    def broken_create_window(*args: object, **kwargs: object) -> None:
        raise RuntimeError("no GUI backend")

    fake_webview = types.SimpleNamespace(create_window=broken_create_window)
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    opened: list[Path] = []
    monkeypatch.setattr(
        shell.server, "_run_browser", lambda policy, data_dir, *a: opened.append(data_dir)
    )
    monkeypatch.setenv("SUNREEVIEW_WINDOW", "webview")  # no Chrome or Edge window in this test
    # A Windows runner may have no registered WebView2 runtime; then create_window is never tried.
    monkeypatch.setattr(shell, "webview2_installed", lambda: True)
    caplog.set_level("ERROR", logger="sunreeview.app.shell")
    stop, thread = threading.Event(), threading.Thread(target=lambda: None)

    shell.run_window(Policy(), tmp_path, stop, thread)  # type: ignore[arg-type]  # fake policy has only the used attributes

    assert opened == [tmp_path]
    assert "the pywebview window failed" in caplog.text


def test_stderr_warning_before_the_file_log_does_not_recurse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With sys.stderr None, a warning logged before setup_file_log must not loop forever.

    logging.lastResort writes to sys.stderr; that is the log stream, which logs again.
    """
    import logging

    from sunreeview.app import applog

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    root = logging.getLogger("sunreeview")
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(logging.getLogger(), "handlers", [])  # pytest's capture handlers
    monkeypatch.setattr(logging, "lastResort", logging._StderrHandler(logging.WARNING))
    try:
        applog.ensure_std_streams()
        logging.getLogger("sunreeview.web.trust").warning("truststore failed")
        logging.getLogger("not.sunreeview").warning("from another library")
        print("to stderr", file=sys.stderr)
    finally:
        monkeypatch.undo()  # put back the real streams before pytest prints anything


def test_log_stream_drops_a_write_made_while_it_is_logging() -> None:
    """A handler that prints its own failure to this stream must not loop."""
    import logging

    from sunreeview.app import applog

    logger = logging.getLogger("sunreeview.test_reentrant")
    stream = applog.LogStream(logger, logging.WARNING)
    seen: list[str] = []

    class Echo(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())
            stream.write("handler failed\n")  # what Handler.handleError does to sys.stderr

    handler = Echo()
    logger.addHandler(handler)
    try:
        stream.write("one line\n")
    finally:
        logger.removeHandler(handler)

    assert seen == ["one line"]
