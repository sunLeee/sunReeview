"""Exit check 10: start the real server in a subprocess and check its security over HTTP.

    uv run python scripts/check_serve.py

Exit code 0 means every check passed. The script treats the server as a black box: it starts
``python -I -m sunreeview.web serve --port 0 --print-port`` (the launcher that the frozen app
and ``sunreeview serve`` share) with ``NO_WINDOW=1``, reads the one-time
launch value from a ``--launch-file``, and talks plain HTTP on 127.0.0.1. Everything runs in a
fresh temporary folder that is removed at the end, and the server process is always stopped.

Not checked here (needs a real browser, plan v2 section 1.13 requirement 8): that a card
script cannot reach its parent page or the network. Only the headers and the iframe attributes
that cause this are checked. Unverified.
"""

from __future__ import annotations

import http.client
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PORT_DEADLINE = 10.0
COOKIE_NAME = "sunreeview_session"  # the real name has the port: sunreeview_session_<port>
# The server's default body cap is 1 MiB; this is well above it.
OVERSIZE = 2 * 1024 * 1024


class Report:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.passed = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        if ok:
            self.passed += 1
            print(f"PASS {name}")
        else:
            self.failures.append(name)
            print(f"FAIL {name}" + (f": {detail}" if detail else ""))
        return ok

    def note(self, text: str) -> None:
        print(f"NOTE {text}")


def request(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    host: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """One raw HTTP request. The path is sent exactly as given (no normalisation)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host if host is not None else f"127.0.0.1:{port}")
        for key, value in (headers or {}).items():
            conn.putheader(key, value)
        if body is not None:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        response = conn.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        conn.close()


def oversize_post(port: int, cookie: str, origin: str) -> int:
    """POST a body above the cap. The server may answer and close before it reads it all."""
    head = (
        f"POST /api/probe HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
        f"Cookie: {COOKIE_NAME}_{port}={cookie}\r\nOrigin: {origin}\r\n"
        f"Content-Type: application/json\r\nContent-Length: {OVERSIZE}\r\n\r\n"
    ).encode()
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(head)
        try:
            sent = 0
            chunk = b" " * 65536
            while sent < OVERSIZE:
                sock.sendall(chunk)
                sent += len(chunk)
        except OSError:
            pass  # the server already refused and closed
        data = b""
        try:
            while b"\r\n" not in data:
                part = sock.recv(4096)
                if not part:
                    break
                data += part
        except OSError:
            pass
    match = re.match(rb"HTTP/1\.[01] (\d{3})", data)
    return int(match.group(1)) if match else 0


def raw_post(port: int, cookie: str, origin: str, extra_headers: str, chunks: bytes) -> int:
    """POST with hand-written headers (http.client would not send a contradicting pair)."""
    head = (
        f"POST /api/probe HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
        f"Cookie: {COOKIE_NAME}_{port}={cookie}\r\nOrigin: {origin}\r\n{extra_headers}\r\n"
    ).encode()
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(head + chunks)
        data = b""
        try:
            while b"\r\n" not in data:
                part = sock.recv(4096)
                if not part:
                    break
                data += part
        except OSError:
            pass
    match = re.match(rb"HTTP/1\.[01] (\d{3})", data)
    return int(match.group(1)) if match else 0


def cli_serve_available() -> bool:
    """True when ``sunreeview.cli`` already has the ``serve`` command (``--help`` exits 0)."""
    code = "import sys; from sunreeview.cli import main; sys.exit(main(['serve', '--help']))"
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", code], capture_output=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def wait_for_first_line(path: Path, deadline: float) -> str | None:
    """Poll the stdout file until its first full line appears or the deadline passes."""
    while time.monotonic() < deadline:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if "\n" in text:
            return text.split("\n", 1)[0]
        time.sleep(0.05)
    return None


def non_loopback_address() -> str | None:
    """An IPv4 address of this machine that is not 127.x, or None when there is none."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # no packet is sent for a UDP connect
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith("127.") or address == "0.0.0.0" else address


def spawn(args: list[str], work: Path, env: dict[str, str], out: Path, err: Path):
    # -I: isolated mode, ignores PYTHON* variables and the user site folder.
    with out.open("wb") as out_file, err.open("wb") as err_file:
        return subprocess.Popen(
            [sys.executable, "-I", "-m", "sunreeview.web", "serve", *args],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out_file,
            stderr=err_file,
            # Windows: CTRL_BREAK_EVENT reaches only a child in its own process group.
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )


def stop(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if sys.platform == "win32":
        # terminate() is a hard kill on Windows: no cleanup. Ctrl-Break is the clean stop.
        proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
    else:
        proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def run_checks(work: Path, report: Report) -> None:
    data_dir = work / "data"
    media = work / "media"
    media.mkdir()
    (media / "a.txt").write_text("hello", encoding="utf-8")
    (work / "secret.txt").write_text("secret", encoding="utf-8")
    symlink_ok = True
    try:
        (media / "link.txt").symlink_to(work / "secret.txt")
    except OSError:
        symlink_ok = False  # Windows without the privilege
    launch_file = work / "launch.txt"
    out, err = work / "stdout.txt", work / "stderr.txt"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["NO_WINDOW"] = "1"
    env["SUNREEVIEW_DATA_DIR"] = str(data_dir)

    server: subprocess.Popen | None = None
    secrets_seen: list[str] = []
    try:
        started = time.monotonic()
        server = spawn(
            [
                "--port",
                "0",
                "--print-port",
                "--media-dir",
                str(media),
                "--launch-file",
                str(launch_file),
            ],
            work,
            env,
            out,
            err,
        )
        first = wait_for_first_line(out, started + PORT_DEADLINE)
        match = re.fullmatch(r"PORT=(\d{1,5})", first or "")
        if not report.check(
            "first stdout line is PORT=<number> within 10 s",
            match is not None,
            f"first line: {first!r}",
        ):
            return
        port = int(match.group(1))  # type: ignore[union-attr]
        report.note(f"port {port}, {time.monotonic() - started:.2f} s after start")
        origin = f"http://127.0.0.1:{port}"

        status, _, body = request(port, "GET", "/health")
        report.check("/health 200 without token", status == 200 and b"ok" in body, f"{status}")
        report.check(
            "/health body is one status value",
            re.fullmatch(rb'\{\s*"status"\s*:\s*"[a-z]+"\s*\}', body) is not None,
            repr(body),
        )

        # requirement 1: loopback only
        lan = non_loopback_address()
        if lan is None:
            report.note("no non-loopback address on this machine; LAN connect check skipped")
        else:
            try:
                socket.create_connection((lan, port), timeout=3).close()
                refused = False
            except OSError:
                refused = True
            report.check(f"connect to {lan}:{port} (non-loopback) is refused", refused)
        status, _, _ = request(port, "GET", "/health", host=f"0.0.0.0:{port}")
        report.check("Host 0.0.0.0:<port> is 403", status == 403, f"{status}")
        bad = subprocess.run(
            [sys.executable, "-I", "-m", "sunreeview.web", "serve", "--host", "0.0.0.0"],
            cwd=work,
            env=env,
            capture_output=True,
            timeout=30,
        )
        report.check(
            "no option can change the bind address (--host 0.0.0.0 is a usage error)",
            bad.returncode == 2,
            f"exit {bad.returncode}",
        )

        # requirement 4: Host
        for host in ("evil.example", f"evil.example:{port}", "127.0.0.1"):
            status, _, _ = request(port, "GET", "/health", host=host)
            report.check(f"wrong Host {host!r} is 403", status == 403, f"{status}")
        status, _, _ = request(port, "GET", "/health", host=f"localhost:{port}")
        report.check("Host localhost:<port> is allowed", status == 200, f"{status}")

        # requirement 3: tokens
        for path in ("/", "/card", "/media/a.txt"):
            status, _, _ = request(port, "GET", path)
            report.check(f"no token: GET {path} is 401", status == 401, f"{status}")
        status, _, _ = request(
            port,
            "POST",
            "/api/probe",
            headers={"Origin": origin, "Content-Type": "application/json"},
            body=b"{}",
        )
        report.check("no token: POST /api/probe is 401", status == 401, f"{status}")

        try:
            launch_url = launch_file.read_text(encoding="utf-8").strip()
            launch = parse_qs(urlsplit(launch_url).query)["launch"][0]
        except (OSError, KeyError, IndexError):
            report.check("launch value was written to --launch-file", False)
            return
        secrets_seen.append(launch)
        split = urlsplit(launch_url)
        status, headers, _ = request(port, "GET", f"{split.path or '/'}?{split.query}")
        cookie_header = headers.get("set-cookie", "")
        cookie_match = re.match(rf"{COOKIE_NAME}_{port}=([^;]+)", cookie_header)
        report.check(
            "launch value is traded for a cookie (303)", status == 303 and bool(cookie_match)
        )
        report.check(
            "cookie is HttpOnly and SameSite=Strict",
            "httponly" in cookie_header.lower() and "samesite=strict" in cookie_header.lower(),
            cookie_header.split("=")[0],
        )
        if not cookie_match:
            return
        session = cookie_match.group(1)
        secrets_seen.append(session)
        report.check("session cookie differs from launch value", session != launch)
        status, _, _ = request(port, "GET", f"/?launch={launch}")
        report.check("reusing the launch value is refused (401)", status == 401, f"{status}")
        auth = {"Cookie": f"{COOKIE_NAME}_{port}={session}"}
        status, _, _ = request(port, "GET", "/", headers=auth)
        report.check("session cookie is accepted", status == 200, f"{status}")
        status, _, _ = request(port, "GET", "/", headers={"Cookie": f"{COOKIE_NAME}_{port}=wrong"})
        report.check("wrong cookie is 401", status == 401, f"{status}")

        # requirement 5: Origin
        post = {**auth, "Content-Type": "application/json"}
        for origin_value in ("http://evil.example", "null", f"http://localhost:{port}"):
            status, _, _ = request(
                port, "POST", "/api/probe", headers={**post, "Origin": origin_value}, body=b"{}"
            )
            report.check(f"foreign Origin {origin_value!r} is 403", status == 403, f"{status}")
        status, _, _ = request(port, "POST", "/api/probe", headers=post, body=b"{}")
        report.check("missing Origin on POST is 403", status == 403, f"{status}")
        status, _, _ = request(
            port, "POST", "/api/probe", headers={**post, "Origin": origin}, body=b"{}"
        )
        report.check("own Origin on POST is 200", status == 200, f"{status}")

        # requirement 9: size cap
        status = oversize_post(port, session, origin)
        report.check("body above the cap is 413", status == 413, f"{status}")
        status, _, _ = request(port, "GET", "/health")
        report.check("server still answers after the oversize request", status == 200, f"{status}")

        # requirement 7: path safety
        status, _, body = request(port, "GET", "/media/a.txt", headers=auth)
        report.check("media file is served", status == 200 and body == b"hello", f"{status}")
        unsafe = {
            "'..' segment": "/media/../secret.txt",
            "encoded '..'": "/media/%2e%2e/secret.txt",
            "deep '..'": "/media/a.txt/../../secret.txt",
            "absolute path": "/media//etc/passwd",
            "encoded absolute path": "/media/%2Fetc%2Fpasswd",
            "backslash": "/media/..%5Csecret.txt",
        }
        if symlink_ok:
            unsafe["symbolic link"] = "/media/link.txt"
        for label, path in unsafe.items():
            status, _, body = request(port, "GET", path, headers=auth)
            report.check(
                f"unsafe media path ({label}) is 403 or 404, no leak",
                status in (403, 404) and b"secret" not in body,
                f"{status}",
            )
        status, _, _ = request(port, "GET", "/media/../secret.txt", headers=auth)
        report.check("'..' is 403", status == 403, f"{status}")

        # requirement 8 (headers only): card CSP and sandboxed iframe
        status, headers, _ = request(port, "GET", "/card/content/sample", headers=auth)
        csp = headers.get("content-security-policy", "")
        directives = {d.split()[0]: d.split()[1:] for d in csp.split(";") if d.strip()}
        report.check(
            "card response has a strict CSP",
            status == 200
            and directives.get("default-src") == ["'none'"]
            and directives.get("connect-src") == ["'none'"]
            and directives.get("frame-src") == ["'none'"]
            and directives.get("form-action") == ["'none'"]
            and "sandbox" in directives
            and "allow-same-origin" not in directives.get("sandbox", [])
            and "*" not in csp,
            csp,
        )
        status, headers, body = request(port, "GET", "/card", headers=auth)
        frame = re.search(rb"<iframe[^>]*>", body)
        sandbox = re.search(rb'sandbox="([^"]*)"', frame.group(0)) if frame else None
        report.check(
            "card page uses a sandboxed iframe without allow-same-origin",
            status == 200 and sandbox is not None and b"allow-same-origin" not in sandbox.group(1),
        )

        # body framing (Content-Length and Transfer-Encoding must not disagree)
        framing = "Content-Type: text/plain\r\nContent-Length: 0\r\nTransfer-Encoding: chunked\r\n"
        status = raw_post(port, session, origin, framing, b"a\r\n0123456789\r\n0\r\n\r\n")
        report.check("Content-Length plus Transfer-Encoding is 400", status == 400, f"{status}")
        chunked = "Content-Type: text/plain\r\nTransfer-Encoding: chunked\r\n"
        status = raw_post(port, session, origin, chunked, b"a\r\n0123456789\r\n0\r\n\r\n")
        report.check("chunked text/plain body is 415", status == 415, f"{status}")

        # requirement 6: single instance
        began = time.monotonic()
        second = spawn(
            ["--port", "0", "--print-port"], work, env, work / "out2.txt", work / "err2.txt"
        )
        try:
            code = second.wait(timeout=PORT_DEADLINE)
        except subprocess.TimeoutExpired:
            code = None
            stop(second)
        text = (work / "err2.txt").read_text(encoding="utf-8", errors="replace")
        report.check(
            "second run asks the first instance to reopen and exits with 0",
            code == 0 and "already running" in text and f"127.0.0.1:{port}" not in text,
            f"exit {code}, {text.strip()!r}, {time.monotonic() - began:.1f} s",
        )
        report.check(
            "second run prints no PORT line",
            "PORT=" not in (work / "out2.txt").read_text(encoding="utf-8", errors="replace"),
        )
        status, _, _ = request(port, "GET", "/health")
        report.check("first instance still runs after the second one", status == 200)
    finally:
        stop(server)

    # requirement 10: no token in the logs (read after the server stopped)
    logs = ""
    for name in ("stdout.txt", "stderr.txt", "out2.txt", "err2.txt"):
        path = work / name
        if path.exists():
            logs += path.read_text(encoding="utf-8", errors="replace")
    report.check("server stopped on SIGTERM", server is not None and server.poll() is not None)
    report.check("log grep: no secret in stdout or stderr", bool(secrets_seen))
    for value in secrets_seen:
        report.check("log grep: secret not in logs (0 hits)", value not in logs)
    report.check("log grep: no 'launch=' in logs", "launch=" not in logs)
    report.check("launch file is removed on exit", not launch_file.exists())
    report.check("instance info is removed on exit", not (data_dir / "instance.json").exists())
    report.check("open request is removed on exit", not (data_dir / "open-request").exists())


def check_study_actions(port: int, report: Report, jar: dict[str, str], post: dict[str, str]):
    """The reviewer action routes of the demo backend: token, Origin, bury, undo, card info."""
    import json

    status, _, body = request(port, "GET", "/api/study/next", headers=jar)
    card = json.loads(body)["card"]
    info_path = f"/api/study/card_info?card_id={card['card_id']}"
    status, _, _ = request(port, "GET", info_path)
    report.check("actions: no token: GET card_info is 401", status == 401, f"{status}")
    status, _, body = request(port, "GET", info_path, headers=jar)
    info = json.loads(body) if status == 200 else {}
    report.check(
        "actions: GET card_info is 200 with the card state",
        status == 200 and info.get("card_id") == card["card_id"] and "reviews" in info,
        f"{status}",
    )
    bury = json.dumps({"card_id": card["card_id"], "scope": "card"}).encode()
    status, _, _ = request(
        port,
        "POST",
        "/api/study/bury",
        headers={**jar, "Content-Type": "application/json"},
        body=bury,
    )
    report.check("actions: bury without Origin is 403", status == 403, f"{status}")
    status, _, body = request(port, "POST", "/api/study/bury", headers=post, body=bury)
    moved = json.loads(body)["next"]["card"] if status == 200 else None
    report.check(
        "actions: bury is 200 and the next card differs",
        status == 200 and moved is not None and moved["card_id"] != card["card_id"],
        f"{status}",
    )
    status, _, body = request(port, "POST", "/api/study/undo", headers=post, body=b"{}")
    back = json.loads(body) if status == 200 else {}
    report.check(
        "actions: undo is 200 and the buried card is back",
        status == 200 and back.get("next", {}).get("card", {}).get("card_id") == card["card_id"],
        f"{status}",
    )
    status, _, body = request(
        port, "POST", "/api/study/flag", headers=post, body=b'{"card_id": "x", "flag": 9}'
    )
    report.check("actions: a bad flag body is 400", status == 400, f"{status}")


def run_study_checks(work: Path, report: Report) -> None:
    """Start ``serve --demo`` in its own data folder and check the study routes over HTTP."""
    import json

    folder = work / "study"
    folder.mkdir()
    launch_file = folder / "launch.txt"
    out, err = folder / "stdout.txt", folder / "stderr.txt"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["NO_WINDOW"] = "1"
    env["SUNREEVIEW_DATA_DIR"] = str(folder / "data")
    server: subprocess.Popen | None = None
    try:
        started = time.monotonic()
        server = spawn(
            ["--port", "0", "--print-port", "--demo", "--launch-file", str(launch_file)],
            folder,
            env,
            out,
            err,
        )
        first = wait_for_first_line(out, started + PORT_DEADLINE)
        match = re.fullmatch(r"PORT=(\d{1,5})", first or "")
        if not report.check(
            "study: serve --demo prints PORT=<number>", match is not None, repr(first)
        ):
            return
        port = int(match.group(1))  # type: ignore[union-attr]
        origin = f"http://127.0.0.1:{port}"
        launch_url = launch_file.read_text(encoding="utf-8").strip()
        split = urlsplit(launch_url)
        status, headers, _ = request(port, "GET", f"{split.path or '/'}?{split.query}")
        cookie = re.search(rf"{COOKIE_NAME}_{port}=([^;]+)", headers.get("set-cookie", ""))
        if not report.check("study: launch exchange gives a cookie", status == 303 and cookie):
            return
        jar = {"Cookie": f"{COOKIE_NAME}_{port}={cookie.group(1)}"}  # type: ignore[union-attr]

        for path in ("/api/decks", "/api/study/next", "/api/stats", "/stats"):
            status, _, _ = request(port, "GET", path)
            report.check(f"study: no token: GET {path} is 401", status == 401, f"{status}")

        for path, kind in (
            ("/", b"/static/app.js"),
            ("/static/app.js", b"sunReeview study screen"),
            ("/static/style.css", b"--accent"),
            ("/static/i18n.js", b"srI18n"),
            ("/static/shortcuts.js", b"srShortcuts"),
            ("/static/favicon.svg", b"<svg"),
            ("/stats", b"/static/stats.js"),
            ("/static/stats.js", b"sunReeview stats page"),
            ("/static/stats.css", b"--accent"),
            ("/health", b"ok"),
        ):
            status, _, body = request(port, "GET", path, headers=jar)
            report.check(f"study: GET {path} is 200", status == 200 and kind in body, f"{status}")
        status, _, _ = request(port, "GET", "/static/%2e%2e/server.py", headers=jar)
        report.check("study: static path escape is refused", status in (403, 404), f"{status}")

        status, _, body = request(port, "GET", "/api/decks", headers=jar)
        decks = json.loads(body)["decks"] if status == 200 else []
        report.check("study: GET /api/decks is 200 with 2 decks", status == 200 and len(decks) == 2)
        status, hdrs, body = request(port, "GET", "/api/stats", headers=jar)
        keys = set(json.loads(body)) if status == 200 else set()
        report.check(
            "study: GET /api/stats is 200 with the chart keys",
            status == 200 and {"today", "daily", "heatmap", "states", "forecast"} <= keys,
            f"{status}",
        )
        status, hdrs, _ = request(port, "GET", "/stats", headers=jar)
        csp = hdrs.get("content-security-policy", "")
        report.check(
            "study: /stats page has the strict CSP (no inline script or style)",
            status == 200 and "script-src 'self'" in csp and "'unsafe-inline'" not in csp,
            csp,
        )
        status, _, body = request(port, "GET", "/api/study/next", headers=jar)
        card = json.loads(body).get("card") if status == 200 else None
        report.check("study: GET /api/study/next gives a card", status == 200 and bool(card))
        if not card:
            return
        status, headers, body = request(port, "GET", card["question_url"], headers=jar)
        csp = headers.get("content-security-policy", "")
        report.check(
            "study: card frame is 200 with the card CSP",
            status == 200 and "connect-src 'none'" in csp and "sandbox allow-scripts" in csp,
            f"{status} {csp[:60]}",
        )
        answer = json.dumps(
            {
                "card_id": card["card_id"],
                "rating": 3,
                "ms": 900,
                "card_token": card["card_token"],
            }
        ).encode()
        post = {**jar, "Origin": origin, "Content-Type": "application/json"}
        status, _, _ = request(port, "POST", "/api/study/answer", headers=post, body=answer)
        report.check("study: POST /api/study/answer is 200", status == 200, f"{status}")
        status, _, _ = request(port, "POST", "/api/study/answer", headers=post, body=answer)
        report.check("study: a second answer to the same card is 409", status == 409, f"{status}")
        status, _, _ = request(
            port,
            "POST",
            "/api/study/answer",
            headers={**jar, "Content-Type": "application/json"},
            body=answer,
        )
        report.check("study: answer without Origin is 403", status == 403, f"{status}")

        check_study_actions(port, report, jar, post)

        upload = {**jar, "Origin": origin, "Content-Type": "application/octet-stream"}
        status, _, body = request(
            port, "POST", "/api/import/upload?name=check.csv", headers=upload, body=b"a,b\nc,d\n"
        )
        report.check(
            "study: POST /api/import/upload is 200",
            status == 200 and json.loads(body).get("notes_added") == 2,
            f"{status}",
        )
        status, _, _ = request(
            port, "POST", "/api/import/upload?name=x.csv", headers=jar, body=b"a,b\n"
        )
        report.check("study: upload without Origin is 403", status == 403, f"{status}")
    finally:
        stop(server)


def main() -> int:
    report = Report()
    if cli_serve_available():
        report.check("sunreeview.cli has the serve command", True)
    else:
        report.note(
            "NOT VERIFIED: sunreeview.cli has no 'serve' command yet (it must call "
            "sunreeview.web.register); the server was started through sunreeview.web.launcher"
        )
    work = Path(tempfile.mkdtemp(prefix="sunreeview-check-serve-"))
    try:
        run_checks(work, report)
        run_study_checks(work, report)
    except Exception as exc:  # a crash of the script is a failure, not a pass
        report.check("script ran to the end", False, f"{type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    total = report.passed + len(report.failures)
    print(f"{report.passed}/{total} checks passed")
    if report.failures:
        print("FAILED: " + "; ".join(report.failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
