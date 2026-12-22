"""Helpers of the app-shell scenarios: start ``python -m sunreeview`` headless and talk to it."""

from __future__ import annotations

import http.client
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

# Windows cannot deliver SIGTERM or SIGINT to a child: terminate() is a hard kill. A graceful
# stop is CTRL_BREAK_EVENT, which only reaches a child that has its own process group.
IS_WINDOWS = sys.platform == "win32"  # tests replace this to run the Windows branch on POSIX
NEW_GROUP = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}


def ask_to_stop(proc: subprocess.Popen[str], *, interrupt: bool = False) -> None:
    """Ask the app to shut down cleanly: Ctrl-Break on Windows, else SIGINT or SIGTERM."""
    if IS_WINDOWS:
        proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]  # win32 only
    else:
        proc.send_signal(signal.SIGINT if interrupt else signal.SIGTERM)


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
        """Ask for a clean stop and return the exit code (kills after 20 seconds)."""
        if self.proc.poll() is None:
            ask_to_stop(self.proc)
        try:
            return self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:  # pragma: no cover
            self.proc.kill()
            raise


def read_first_line(proc: subprocess.Popen[str], *, timeout: float) -> str:
    """First non-empty stdout line of ``proc``, or "" if none arrives within ``timeout`` seconds.

    ``readline()`` blocks, so it runs on a daemon thread and the wait has a deadline. A child
    that hangs before it prints (a lock, an import stall) then fails with a message instead of
    holding the test until the CI job times out. The thread ends when the child is killed.
    """
    assert proc.stdout is not None
    found: queue.Queue[str] = queue.Queue(maxsize=1)

    def read() -> None:
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, ""):
            if raw.strip():
                found.put(raw.strip())
                return
        found.put("")  # end of output: the child exited without printing

    threading.Thread(target=read, daemon=True).start()
    try:
        return found.get(timeout=timeout)
    except queue.Empty:
        return ""


def start_app(data_dir: Path, args: list[str], cwd: Path) -> RunningApp:
    """Start ``python -m sunreeview <args>`` with no window and wait for ``PORT=<n>``."""
    env = dict(os.environ, NO_WINDOW="1", SUNREEVIEW_DATA_DIR=str(data_dir))
    proc = subprocess.Popen(
        # -X utf8: with -I the PYTHON* variables are ignored, and a Windows pipe would use the
        # ANSI code page for the app's messages.
        [sys.executable, "-I", "-X", "utf8", "-m", "sunreeview", *args],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        **NEW_GROUP,
    )
    line = read_first_line(proc, timeout=20)
    if not line.startswith("PORT="):
        proc.kill()
        err = proc.stderr.read() if proc.stderr else ""
        raise AssertionError(f"no PORT line: {line!r} stderr={err!r}")
    if "--launch-file" in args:
        # The server prints PORT first and writes the launch file right after.
        target = Path(args[args.index("--launch-file") + 1])
        wait_until = time.monotonic() + 10
        while not target.exists() and time.monotonic() < wait_until:
            time.sleep(0.05)
    return RunningApp(proc=proc, port=int(line.split("=", 1)[1]))
