"""Closing the app while a GitHub login poll is waiting on the network exits within seconds.

The fake GitHub answers the device code at once and then never answers the token poll, as a
stalled connection would. A SIGINT must still end the process quickly and leave one log line
that names the signal.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _app_helpers import IS_WINDOWS, ask_to_stop, start_app  # noqa: E402

# A normal exit takes about 2.3 s (uvicorn's 2 s drain). The margin keeps a loaded machine
# from failing the test; a hang on the stalled poll would still run past it.
EXIT_BUDGET_S = 9.0
STALL_LIMIT_S = 60.0


class _StalledGitHub(ThreadingHTTPServer):
    """Answers the device code, then holds every token poll open until ``release`` is set."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.release = threading.Event()
        self.poll_seen = threading.Event()


class _Handler(BaseHTTPRequestHandler):
    server: _StalledGitHub

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/login/device/code":
            body = {
                "device_code": "dc",
                "user_code": "ABCD-1234",
                "verification_uri": "https://example.invalid/device",
                "interval": 1,
                "expires_in": 900,
            }
        else:
            self.server.poll_seen.set()
            self.server.release.wait(STALL_LIMIT_S)
            body = {"error": "authorization_pending"}
        data = json.dumps(body).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:  # the app went away first
            return

    def log_message(self, format: str, *args: object) -> None:
        return None


@pytest.mark.skipif(IS_WINDOWS, reason="SIGINT is delivered as Ctrl-Break there, no signal name")
def test_exit_is_fast_with_a_login_poll_pending_and_names_the_signal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SIGINT while the token poll hangs: the process exits in seconds and logs SIGINT."""
    github = _StalledGitHub()
    threading.Thread(target=github.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{github.server_address[1]}"
    for name in ("SUNREEVIEW_GITHUB_CLIENT_ID", "SUNREEVIEW_OPERATOR_REPO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUNREEVIEW_GITHUB_API_BASE", base)
    monkeypatch.setenv("SUNREEVIEW_GITHUB_BASE", base)
    data, launch = tmp_path / "data", tmp_path / "launch.txt"
    app = start_app(data, ["--launch-file", str(launch)], tmp_path)
    try:
        app.sign_in(launch.read_text(encoding="utf-8").strip())
        assert app.json("POST", "/api/sync/login/start", {})["user_code"] == "ABCD-1234"
        time.sleep(1.2)  # the poll interval; an earlier poll is answered without the network
        poll = threading.Thread(
            target=lambda: app.request("GET", "/api/sync/login/poll"), daemon=True
        )
        poll.start()
        assert github.poll_seen.wait(10), "the token poll never reached the fake GitHub"

        started = time.monotonic()
        ask_to_stop(app.proc, interrupt=True)
        code = app.proc.wait(timeout=STALL_LIMIT_S)
        elapsed = time.monotonic() - started
    finally:
        github.release.set()
        if app.proc.poll() is None:
            app.proc.kill()
        github.shutdown()
    assert code == 0
    assert elapsed < EXIT_BUDGET_S, f"exit took {elapsed:.1f} s with a login poll pending"
    log = (data / "logs" / "app.log").read_text(encoding="utf-8")
    assert log.count("stop requested by signal SIGINT") == 1
