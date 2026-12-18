"""A second start of a running app reopens it with a new launch link (no token in any file).

The app runs in a child process with a window runner and an open-request handler that stand in
for the browser-fallback window: they write the launch URL they were given to a file.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from _app_helpers import NEW_GROUP, RunningApp, ask_to_stop

from sunreeview.web.instance import OPEN_REQUEST_NAME

DRIVER = """
import os, sys
from pathlib import Path
from sunreeview.web import server

data, out = Path(sys.argv[1]), Path(sys.argv[2])

def publish(name, url):
    tmp = out / (name + ".tmp")
    tmp.write_text(url, encoding="utf-8")
    os.replace(tmp, out / name)

def runner(policy, data_dir, stop, thread):
    publish("first.url", policy.launch_url())
    server._wait_until_stopped(stop, thread)

def on_open(policy, data_dir):
    publish("second.url", policy.launch_url())

raise SystemExit(server.serve(
    port=0, data_dir=data, print_port=True, launch_file=None, no_window=False, demo=True,
    window_runner=runner, on_open_request=on_open,
))
"""


def _start(data: Path, out: Path) -> RunningApp:
    out.mkdir(exist_ok=True)
    proc = subprocess.Popen(
        [sys.executable, "-I", "-X", "utf8", "-c", DRIVER, str(data), str(out)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        **NEW_GROUP,
    )
    assert proc.stdout is not None
    line = proc.stdout.readline().strip()
    assert line.startswith("PORT="), (line, proc.stderr.read() if proc.stderr else "")
    return RunningApp(proc=proc, port=int(line.split("=", 1)[1]))


def _wait_for(path: Path, seconds: float = 10) -> str:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists():
            return path.read_text(encoding="utf-8")
        time.sleep(0.05)
    raise AssertionError(f"{path.name} did not appear")


def _stop(app: RunningApp) -> None:
    ask_to_stop(app.proc, interrupt=True)
    assert app.proc.wait(timeout=20) == 0


def test_second_start_gets_a_new_launch_link_that_signs_in(tmp_path: Path) -> None:
    """The second start exits 0, the app issues a new link, the old link is dead."""
    data, out = tmp_path / "data", tmp_path / "out"
    app = _start(data, out)
    try:
        first_url = _wait_for(out / "first.url")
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
        assert "launch" not in second.stderr and str(app.port) not in second.stderr
        second_url = _wait_for(out / "second.url")
        assert second_url != first_url
        status, _, _ = app.request("GET", f"/?{urlsplit(first_url).query}")
        assert status == 401  # the old value was replaced, not reused
        app.sign_in(second_url)
        assert app.json("GET", "/api/decks")["decks"]
        assert not (data / OPEN_REQUEST_NAME).exists()  # the watcher removed the marker
    finally:
        _stop(app)


def test_no_open_request_means_no_new_launch_value(tmp_path: Path) -> None:
    """Without a marker nothing is issued; a stale marker of a dead run is cleared at start."""
    data, out = tmp_path / "data", tmp_path / "out"
    data.mkdir()
    (data / OPEN_REQUEST_NAME).write_bytes(b"")
    app = _start(data, out)
    try:
        first_url = _wait_for(out / "first.url")
        time.sleep(1.2)  # several polls
        assert not (out / "second.url").exists()
        assert not (data / OPEN_REQUEST_NAME).exists()
        app.sign_in(first_url)  # the first value is still the valid one
        assert app.json("GET", "/api/decks")["decks"]
    finally:
        _stop(app)


@pytest.fixture(autouse=True)
def _no_inherited_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_WINDOW", raising=False)
