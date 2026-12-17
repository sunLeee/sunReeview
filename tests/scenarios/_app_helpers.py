"""Helpers of the app-shell scenarios: start ``python -m sunreeview`` headless and talk to it."""

from __future__ import annotations

import http.client
import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit


@dataclass
class RunningApp:
    proc: subprocess.Popen[str]
    port: int
    cookie: str | None = None
    stderr_lines: list[str] = field(default_factory=list)

    def request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers: dict[str, str] = {}
        if self.cookie:
            headers["Cookie"] = self.cookie
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if method == "POST":
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        try:
            conn.request(method, path, body=payload, headers=headers)
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    def json(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        status, _headers, data = self.request(method, path, body)
        assert status == 200, (path, status, data[:200])
        return json.loads(data)

    def sign_in(self, launch_url: str) -> None:
        """Swap the one-time launch value for the session cookie."""
        parts = urlsplit(launch_url)
        query = parse_qs(parts.query)
        assert "launch" in query
        status, headers, _ = self.request("GET", f"{parts.path or '/'}?{parts.query}")
        assert status in {200, 302, 303, 307}, status  # redirect that sets the cookie
        self.cookie = headers["set-cookie"].split(";")[0]

    def stop(self) -> int:
        """Send SIGTERM and return the exit code (kills after 20 seconds)."""
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
        try:
            return self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:  # pragma: no cover
            self.proc.kill()
            raise


def start_app(data_dir: Path, args: list[str], cwd: Path) -> RunningApp:
    """Start ``python -m sunreeview <args>`` with no window and wait for ``PORT=<n>``."""
    env = dict(os.environ, NO_WINDOW="1", SUNREEVIEW_DATA_DIR=str(data_dir))
    proc = subprocess.Popen(
        [sys.executable, "-I", "-m", "sunreeview", *args],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    deadline = time.monotonic() + 20
    line = ""
    while time.monotonic() < deadline:
        line = proc.stdout.readline().strip()
        if line or proc.poll() is not None:
            break
    if not line.startswith("PORT="):
        err = proc.stderr.read() if proc.stderr else ""
        proc.kill()
        raise AssertionError(f"no PORT line: {line!r} stderr={err!r}")
    if "--launch-file" in args:
        # The server prints PORT first and writes the launch file right after.
        target = Path(args[args.index("--launch-file") + 1])
        wait_until = time.monotonic() + 10
        while not target.exists() and time.monotonic() < wait_until:
            time.sleep(0.05)
    return RunningApp(proc=proc, port=int(line.split("=", 1)[1]))
