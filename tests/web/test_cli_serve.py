"""``sunreeview serve`` is wired into the command line (Phase 1 exit check 10, console path)."""

from __future__ import annotations

import http.client
import os
import subprocess
import sys
import time
from pathlib import Path

from sunreeview import cli


def test_serve_is_a_subcommand(capsys) -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["serve", "--port", "0", "--print-port"])
    assert args.command == "serve"
    assert callable(args.handler)
    assert args.port == 0 and args.print_port is True


def test_verify_still_works_after_wiring(tmp_path: Path) -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["verify", "--level", "L0", str(tmp_path)])
    assert args.command == "verify"
    assert getattr(args, "handler", None) is None


def test_console_serve_prints_port_and_answers_health(tmp_path: Path) -> None:
    env = dict(os.environ, NO_WINDOW="1")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-m",
            "sunreeview",
            "serve",
            "--port",
            "0",
            "--print-port",
            "--data-dir",
            str(tmp_path / "data"),
        ],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        first = ""
        while time.monotonic() < deadline and not first:
            first = proc.stdout.readline().strip() if proc.stdout else ""
            if proc.poll() is not None and not first:
                break
        assert first.startswith("PORT="), (first, proc.stderr.read() if proc.stderr else "")
        port = int(first.split("=", 1)[1])
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/health")
        assert conn.getresponse().status == 200
        conn.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
