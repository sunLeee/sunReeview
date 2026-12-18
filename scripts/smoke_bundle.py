#!/usr/bin/env python3
"""First-run smoke check of a built sunReeview bundle (or of any ``sunreeview`` executable).

    uv run python scripts/smoke_bundle.py <path to the sunreeview executable>

The executable is a black box. Standard library only, so it also runs on a CI runner that has
no project environment. Steps, each printed as PASS or FAIL:

1. ``--version`` prints ``sunreeview <version>``.
2. ``serve --data-dir <empty> --launch-file <new> --print-port`` (``NO_WINDOW=1``) gives the
   port: ``PORT=<n>`` on stdout, or the port of the launch URL when the executable has no
   stdout (a windowed Windows exe); the launch URL is traded for a session cookie;
   ``GET /api/decks`` is empty.
3. A copy of ``tests/fixtures/v18/v18-small.apkg`` is imported by path: 4 notes are added.
4. Study: next card, both card frames (show answer), answer ``Good``, ``/api/stats`` says
   one answer today.
5. After a clean stop the same data folder is served again: decks and stats are unchanged.
6. Every exit code is 0 and no stderr holds a ``Traceback``.

Cookie and launch values are never printed. Everything runs in a temporary folder that is
removed at the end; the server process is always stopped. Exit code 0 means every check passed.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_APKG = REPO_ROOT / "tests" / "fixtures" / "v18" / "v18-small.apkg"
COOKIE_PREFIX = "sunreeview_session"  # the real name ends with _<port>
PORT_DEADLINE = 60.0  # a first start of a frozen bundle can be slow
STOP_DEADLINE = 20.0
EXPECTED_NOTES = 4
GOOD = 3


class SmokeError(Exception):
    """A check failed; the message says which one."""


def check(label: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + label + ("" if ok or not detail else f": {detail}"))
    if not ok:
        raise SmokeError(label)


class Server:
    """One running instance of the executable and a keep-nothing HTTP client for it."""

    def __init__(self, exe: Path, work: Path, data_dir: Path, tag: str) -> None:
        self.work = work
        self.out_path = work / f"stdout-{tag}.txt"
        self.err_path = work / f"stderr-{tag}.txt"
        self.launch_file = work / f"launch-{tag}.txt"  # must not exist: the server creates it
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        env["NO_WINDOW"] = "1"
        self.port = 0
        self.cookie_name = ""
        self.session = ""
        with self.out_path.open("wb") as out, self.err_path.open("wb") as err:
            self.proc = subprocess.Popen(
                [
                    str(exe),
                    "serve",
                    "--data-dir",
                    str(data_dir),
                    "--launch-file",
                    str(self.launch_file),
                    "--print-port",
                ],
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                # Windows: CTRL_BREAK_EVENT reaches only a child in its own process group.
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )

    def wait_for_port(self) -> None:
        """Read the port from ``PORT=<n>`` on stdout or from the launch file, whichever comes."""
        deadline = time.monotonic() + PORT_DEADLINE
        first = ""
        port: int | None = None
        while time.monotonic() < deadline:
            text = self.out_path.read_text(encoding="utf-8", errors="replace")
            if "\n" in text:
                first = text.split("\n", 1)[0].strip()
                match = re.fullmatch(r"PORT=(\d{1,5})", first)
                port = int(match.group(1)) if match else None
                break
            port = self._port_from_launch_file()
            if port is not None or self.proc.poll() is not None:
                break
            time.sleep(0.1)
        check("the port is on stdout (PORT=<n>) or in the launch file", port is not None, first)
        self.port = port  # type: ignore[assignment]

    def _port_from_launch_file(self) -> int | None:
        try:
            return urlsplit(self.launch_file.read_text(encoding="utf-8").strip()).port
        except (OSError, ValueError):
            return None

    def request(
        self, method: str, path: str, *, body: bytes | None = None, json_body: object = None
    ) -> tuple[int, dict[str, str], bytes]:
        headers: dict[str, str] = {}
        if self.session:
            headers["Cookie"] = f"{self.cookie_name}={self.session}"
        if json_body is not None:
            body = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
        if method != "GET":
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            return (
                response.status,
                {k.lower(): v for k, v in response.getheaders()},
                response.read(),
            )
        finally:
            conn.close()

    def get_json(self, path: str) -> dict:
        status, _, body = self.request("GET", path)
        check(f"GET {urlsplit(path).path} is 200", status == 200, f"status {status}")
        return json.loads(body)

    def sign_in(self) -> None:
        """Trade the one-time launch URL for the session cookie (kept in memory only)."""
        deadline = time.monotonic() + 10
        while not self.launch_file.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        check("launch file was written", self.launch_file.exists())
        split = urlsplit(self.launch_file.read_text(encoding="utf-8").strip())
        status, headers, _ = self.request("GET", f"{split.path or '/'}?{split.query}")
        match = re.match(rf"({COOKIE_PREFIX}_{self.port})=([^;]+)", headers.get("set-cookie", ""))
        check("launch URL is traded for a session cookie", status == 303 and bool(match))
        assert match is not None
        self.cookie_name, self.session = match.group(1), match.group(2)

    def stop(self) -> int | None:
        """Stop the server cleanly and return its exit code (``None`` if it had to be killed)."""
        if self.proc.poll() is None:
            if sys.platform == "win32":
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
            else:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=STOP_DEADLINE)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
                return None
        return self.proc.returncode

    def stderr_text(self) -> str:
        return self.err_path.read_text(encoding="utf-8", errors="replace")


def check_version(exe: Path, work: Path) -> None:
    done = subprocess.run(
        [str(exe), "--version"],
        capture_output=True,
        text=True,
        timeout=PORT_DEADLINE,
        cwd=work,
        check=False,
    )
    check(
        "--version prints 'sunreeview <version>'",
        re.fullmatch(r"sunreeview \S+", done.stdout.strip()) is not None,
        f"stdout {done.stdout.strip()!r}",
    )
    check("--version exits 0", done.returncode == 0, f"exit {done.returncode}")
    check("--version prints no Traceback", "Traceback" not in done.stderr)


def study_one_card(server: Server) -> None:
    state = server.get_json("/api/study/next")
    card = state["card"]
    check("a card is due after the import", card is not None)
    # "Show answer" is a page action: the page loads the question and the answer frame.
    for key in ("question_url", "answer_url"):
        status, _, body = server.request("GET", card[key])
        check(f"card {key[:-4]} frame is 200", status == 200 and len(body) > 0, f"status {status}")
    status, _, body = server.request(
        "POST",
        "/api/study/answer",
        json_body={
            "card_id": card["card_id"],
            "rating": GOOD,
            "ms": 1500,
            "card_token": card["card_token"],
        },
    )
    check("answer 'Good' is accepted", status == 200, f"status {status}")
    check("answer returns the next state", "next" in json.loads(body))


def run(exe: Path, work: Path, apkg: Path, servers: list[Server]) -> None:
    data_dir = work / "data"
    data_dir.mkdir()
    check_version(exe, work)

    first = Server(exe, work, data_dir, "first")
    servers.append(first)
    first.wait_for_port()
    first.sign_in()
    check("fresh data folder has no decks", first.get_json("/api/decks")["decks"] == [])

    copy = work / "import" / apkg.name  # the server reads a copy, never the fixture
    copy.parent.mkdir()
    shutil.copyfile(apkg, copy)
    status, _, body = first.request("POST", "/api/import", json_body={"path": str(copy)})
    check("import is 200", status == 200, f"status {status}")
    added = json.loads(body)["notes_added"]
    check(f"import adds {EXPECTED_NOTES} notes", added == EXPECTED_NOTES, f"added {added}")
    decks_before = first.get_json("/api/decks")["decks"]
    check("deck list has the imported deck", len(decks_before) > 0)

    study_one_card(first)
    stats = first.get_json("/api/stats?deck=all")
    check("stats count 1 answer today", stats["today"]["answers"] == 1)
    check("first server stops cleanly with exit 0", first.stop() == 0)

    second = Server(exe, work, data_dir, "second")
    servers.append(second)
    second.wait_for_port()
    second.sign_in()
    decks_after = second.get_json("/api/decks")["decks"]
    check(
        "decks survive a restart",
        [d["deck_id"] for d in decks_after] == [d["deck_id"] for d in decks_before],
    )
    check(
        "total cards survive a restart",
        [d["total_cards"] for d in decks_after] == [d["total_cards"] for d in decks_before],
    )
    stats = second.get_json("/api/stats?deck=all")
    check("stats survive a restart (1 answer)", stats["today"]["answers"] == 1)
    check("second server stops cleanly with exit 0", second.stop() == 0)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] in {"-h", "--help"}:
        print(__doc__)
        return 2
    exe = Path(args[0]).resolve()
    if sys.platform == "win32" and not exe.suffix:
        exe = exe.with_name(exe.name + ".exe")  # CI passes the same path on every OS
    if not exe.is_file():
        print(f"not a file: {exe}", file=sys.stderr)
        return 2
    if not DEFAULT_APKG.is_file():
        print(f"fixture missing: {DEFAULT_APKG}", file=sys.stderr)
        return 2
    work = Path(tempfile.mkdtemp(prefix="sunreeview-smoke-"))
    servers: list[Server] = []
    failed = False
    try:
        run(exe, work, DEFAULT_APKG, servers)
    except SmokeError:
        failed = True
    finally:
        for server in servers:
            server.stop()  # a no-op for a server that already stopped
    try:
        for server in servers:
            check("no Traceback in stderr", "Traceback" not in server.stderr_text())
    except SmokeError:
        failed = True
    shutil.rmtree(work, ignore_errors=True)
    print("FAILED" if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
