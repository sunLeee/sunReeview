"""Take PNG screenshots of the demo app with a headless Chrome (or Edge), for the manual
``screens`` workflow. Standard library only.

    uv run python scripts/ci_screens.py --out screens-out

What it does:

1. Starts ``sunreeview.web serve --demo`` in a temporary folder (same start path as
   ``scripts/check_serve.py``), reads the one-time launch value from ``--launch-file`` and swaps
   it for the session cookie itself, with plain HTTP.
2. Starts a small loopback proxy that adds that cookie to every GET it forwards to the app.
3. Runs one headless browser per screenshot against the proxy, for each page, theme and size.
4. Stops the proxy and the server in a ``finally`` block and removes the temporary folder.

Why a proxy and not a shared ``--user-data-dir``: the session cookie has no expiry date, so a
browser drops it when the process exits. Checked on macOS with Chrome: a second headless call on
the same profile got the "launch needed" page. The proxy also keeps the launch value away from
the browser. Neither the launch value nor the cookie is ever printed or written to a file.

Theme: the app follows ``prefers-color-scheme`` while the ``sunreeview.theme`` choice in
localStorage is "auto" (the default in a fresh profile). Headless Chrome cannot write
localStorage without DevTools, so the script sets the media feature with
``--blink-settings=preferredColorScheme=<0|1>``. Language follows ``--lang`` (the app reads
``navigator.languages``).

Not captured: the open drop-down list of a select (a native popup, not part of the page).
"""

from __future__ import annotations

import argparse
import http.client
import http.server
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import SplitResult, parse_qs, quote, urlsplit

LOOPBACK = "127.0.0.1"
PORT_DEADLINE = 30.0
SHOT_TIMEOUT = 60.0
# The browser waits this long (virtual time) for the page scripts and fetches to finish.
VIRTUAL_TIME_MS = 5000
LANG = "ko"

# Path -> file name stem. The top bar of every page holds the language and theme selects; the
# notes page adds the deck, sort and limit selects.
PAGES = {"home": "/", "notes": "/static/notes.html", "stats": "/stats", "sync": "/sync"}
SIZES = {"desktop": (1100, 780), "mobile": (390, 844)}
# Value of Blink's preferredColorScheme setting. Checked on macOS Chrome 159 by looking at the
# pictures: 0 gives the dark look and 1 the light look (the opposite of what one would guess).
THEMES = {"light": 1, "dark": 0}
# A desktop browser window is never narrower than this, even headless (the layout width of a
# "--window-size=390,844" run was 500). A narrower size is shown as an iframe of that width.
MIN_WINDOW_WIDTH = 500
NARROW_PREFIX = "/__narrow"

WINDOWS_BROWSERS = (
    ("Chrome", "Google/Chrome/Application/chrome.exe"),
    ("Edge", "Microsoft/Edge/Application/msedge.exe"),
)
MAC_CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

# Headers a proxy must not copy from one connection to the other.
HOP_BY_HOP = frozenset(
    {"connection", "keep-alive", "transfer-encoding", "content-length", "set-cookie", "server"}
)


@dataclass(frozen=True)
class Browser:
    name: str
    path: Path


def find_browser() -> Browser | None:
    """Chrome first, then Edge (Windows only), in the standard install folders."""
    if sys.platform == "win32":
        roots = [
            os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
        ]
        for name, relative in WINDOWS_BROWSERS:
            for root in filter(None, roots):
                candidate = Path(root) / relative
                if candidate.is_file():
                    return Browser(name, candidate)
        return None
    if sys.platform == "darwin" and MAC_CHROME.is_file():
        return Browser("Chrome", MAC_CHROME)
    return None


def browser_version(browser: Browser) -> str:
    """The version text of the browser. On Windows ``--version`` prints nothing, so it may be
    empty; the caller treats that as unknown."""
    try:
        done = subprocess.run(
            [str(browser.path), "--version"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip()


def spawn_server(work: Path, launch_file: Path) -> subprocess.Popen:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["NO_WINDOW"] = "1"
    out = (work / "server-out.txt").open("wb")
    err = (work / "server-err.txt").open("wb")
    try:
        # -I: isolated mode, ignores PYTHON* variables and the user site folder.
        return subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-m",
                "sunreeview.web",
                "serve",
                "--demo",
                "--data-dir",
                str(work / "data"),
                "--port",
                "0",
                "--print-port",
                "--launch-file",
                str(launch_file),
            ],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            # Windows: CTRL_BREAK_EVENT reaches only a child in its own process group.
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    finally:
        out.close()
        err.close()


def stop_server(proc: subprocess.Popen | None) -> None:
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


def wait_for_port(out_file: Path, proc: subprocess.Popen) -> int:
    deadline = time.monotonic() + PORT_DEADLINE
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        try:
            first = out_file.read_text(encoding="utf-8", errors="replace").split("\n", 1)
        except OSError:
            first = [""]
        match = re.fullmatch(r"PORT=(\d{1,5})", first[0]) if len(first) == 2 else None
        if match:
            return int(match.group(1))
        time.sleep(0.1)
    raise RuntimeError("the server did not print PORT=<number> (see its stderr in the work folder)")


def read_launch_target(launch_file: Path, proc: subprocess.Popen) -> str:
    """Path and query of the launch URL. The query holds the launch value: never print it."""
    deadline = time.monotonic() + PORT_DEADLINE
    while time.monotonic() < deadline and proc.poll() is None:
        if launch_file.is_file() and launch_file.stat().st_size > 0:
            split = urlsplit(launch_file.read_text(encoding="utf-8").strip())
            if "launch" in parse_qs(split.query):
                return f"{split.path or '/'}?{split.query}"
        time.sleep(0.1)
    raise RuntimeError("the launch file did not appear")


def exchange_for_cookie(port: int, target: str) -> str:
    """Swap the launch value for the session cookie. Returns the ``Cookie`` header value."""
    conn = http.client.HTTPConnection(LOOPBACK, port, timeout=20)
    try:
        conn.request("GET", target)
        response = conn.getresponse()
        response.read()
        jar: SimpleCookie = SimpleCookie()
        for header in response.headers.get_all("Set-Cookie") or []:
            jar.load(header)
    finally:
        conn.close()
    pairs = [f"{name}={morsel.value}" for name, morsel in jar.items()]
    if response.status not in (200, 303) or not pairs:
        raise RuntimeError(f"the launch exchange gave no cookie (HTTP {response.status})")
    return "; ".join(pairs)


def make_proxy(app_port: int, cookie: str) -> http.server.ThreadingHTTPServer:
    """A loopback server that forwards GET and HEAD to the app with the session cookie added.

    The browser talks to the proxy port, the app sees its own Host header. Anything but GET and
    HEAD is refused: a screenshot never needs to change state.
    """

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _forward(self, *, with_body: bool) -> None:
            headers = {"Cookie": cookie}
            for name in ("Accept", "Accept-Language", "User-Agent"):
                if self.headers.get(name):
                    headers[name] = self.headers[name]
            conn = http.client.HTTPConnection(LOOPBACK, app_port, timeout=30)
            try:
                conn.request(self.command, self.path, headers=headers)
                response = conn.getresponse()
                body = response.read()
                self.send_response(response.status)
                for name, value in response.getheaders():
                    if name.lower() == "content-security-policy":
                        # Only the proxy lets the page sit in its own narrow iframe.
                        value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
                    if name.lower() not in HOP_BY_HOP:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                if with_body:
                    self.wfile.write(body)
            except OSError:
                self.send_error(502)
            finally:
                conn.close()

        def _send_narrow_page(self, split: SplitResult) -> None:
            """A page of this proxy that shows the real page in an iframe of ``?w=`` pixels."""
            width = int(parse_qs(split.query).get("w", [str(MIN_WINDOW_WIDTH)])[0])
            real_path = split.path[len(NARROW_PREFIX) :] or "/"
            body = (
                '<!doctype html><meta charset="utf-8"><style>:root{color-scheme:light dark}'
                "body{margin:0}iframe{display:block;border:0;height:100vh;"
                f'width:{width}px}}</style><iframe src="{quote(real_path)}"></iframe>'
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            split = urlsplit(self.path)
            if split.path.startswith(NARROW_PREFIX):
                self._send_narrow_page(split)
            else:
                self._forward(with_body=True)

        def do_HEAD(self) -> None:
            self._forward(with_body=False)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            """Silent: a request line could carry a query."""

    return http.server.ThreadingHTTPServer((LOOPBACK, 0), Handler)


def shoot(browser: Browser, url: str, dest: Path, *, size: tuple[int, int], theme: str) -> str:
    """One headless browser run. A fresh profile folder each time keeps the runs independent.

    Returns a short note (exit code and the end of stderr) for the caller to print when the
    screenshot did not come out. The note holds no launch value: the page URL is never in it.
    """
    note = ""
    profile = Path(tempfile.mkdtemp(prefix="sr-shot-profile-"))
    dest.unlink(missing_ok=True)
    try:
        done = subprocess.run(
            [
                str(browser.path),
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--force-device-scale-factor=1",
                f"--user-data-dir={profile}",
                f"--lang={LANG}",
                f"--blink-settings=preferredColorScheme={THEMES[theme]}",
                f"--window-size={size[0]},{size[1]}",
                f"--virtual-time-budget={VIRTUAL_TIME_MS}",
                f"--screenshot={dest}",
                url,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=SHOT_TIMEOUT,
            check=False,
        )
        tail = done.stderr.decode("utf-8", "replace").strip().replace(url, "<url>")[-300:]
        note = f"exit {done.returncode}: {tail}"
    except subprocess.TimeoutExpired:
        note = f"timed out after {SHOT_TIMEOUT} s"  # the missing file is reported by the caller
    finally:
        # On Windows a browser child can still hold the folder for a moment.
        shutil.rmtree(profile, ignore_errors=True)
    return note


def take_all(browser: Browser, base_url: str, out_dir: Path) -> list[str]:
    """Every page, size and theme. Returns the names of the shots that did not come out."""
    failed: list[str] = []
    for page, path in PAGES.items():
        for size_name, size in SIZES.items():
            for theme in THEMES:
                dest = out_dir / f"{page}-{size_name}-{theme}.png"
                if size[0] < MIN_WINDOW_WIDTH:
                    url = f"{base_url}{NARROW_PREFIX}{path}?w={size[0]}"
                    window = (MIN_WINDOW_WIDTH, size[1])
                else:
                    url, window = f"{base_url}{path}", size
                note = shoot(browser, url, dest, size=window, theme=theme)
                ok = dest.is_file() and dest.stat().st_size > 0
                print(f"{'ok  ' if ok else 'FAIL'} {dest.name}", flush=True)
                if not ok:
                    print(f"     {note}", flush=True)
                    failed.append(dest.name)
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--out", type=Path, required=True, help="folder for the PNG files")
    parser.add_argument(
        "--chrome", type=Path, default=None, help="browser executable (default: look it up)"
    )
    args = parser.parse_args(argv)

    browser = Browser("custom", args.chrome) if args.chrome else find_browser()
    if browser is None:
        message = "no Chrome or Edge found in the standard install folders"
        if sys.platform == "win32":
            print(f"error: {message}", file=sys.stderr)
            return 1
        print(f"skipped: {message} (only macOS Chrome and Windows Chrome/Edge are looked up)")
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    version = browser_version(browser)
    label = f"{browser.name} {version}".strip()
    print(f"browser: {label}")
    (args.out / "browser.txt").write_text(f"{label}\nplatform: {sys.platform}\n", encoding="utf-8")

    work = Path(tempfile.mkdtemp(prefix="sr-ci-screens-"))
    server: subprocess.Popen | None = None
    proxy: http.server.ThreadingHTTPServer | None = None
    try:
        launch_file = work / "launch.txt"
        server = spawn_server(work, launch_file)
        port = wait_for_port(work / "server-out.txt", server)
        cookie = exchange_for_cookie(port, read_launch_target(launch_file, server))
        proxy = make_proxy(port, cookie)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        failed = take_all(browser, f"http://{LOOPBACK}:{proxy.server_address[1]}", args.out)
    finally:
        if proxy is not None:
            proxy.shutdown()
            proxy.server_close()
        stop_server(server)
        shutil.rmtree(work, ignore_errors=True)

    if failed:
        print(f"error: {len(failed)} screenshot(s) missing: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
