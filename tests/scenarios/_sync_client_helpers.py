"""Helpers of the sync client scenarios: a local fake GitHub device flow and a fake relay.

One ``ThreadingHTTPServer`` on ``127.0.0.1`` plays both. Paths below ``/gh`` are the GitHub
device flow, everything else is the relay (contract 11.4). ``World`` holds the server's
state and the switches a scenario turns (relay down, 429, a lost response, a revoked token).

The fake relay is deliberately small. It compares prefixes the way the real one must (base size
and sha256), appends, answers 200/202/409 and the rejection codes of V13, and counts requests.
It does not re-implement the validator (V01-V16): that is the relay lane's.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from sunreeview import events as ev
from sunreeview.app.devflow import urllib_http
from sunreeview.app.sync import SyncManager
from sunreeview.app.syncstate import DeviceInfo
from sunreeview.store.eventlog import EventLogWriter, LocalLayout

GITHUB_ID = 4242
DEV_A = "d-aaaaaaaaaaaa"
NOTE = "e4ajq7ngxz5k2mrw"
CARD = NOTE + "-t9f3a1c07"
DECK = "m5xk2r7tq3ab"
T0 = 1_797_471_000_000  # a fixed morning of 2026-12-17 (UTC ms)
CLOCK0 = 1_797_471_000.0

PATH_RE = re.compile(r"events/(d-[a-z2-7]{12})/(\d{4}-\d{2}(\.p\d+)?\.jsonl)")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# The fake server
# ---------------------------------------------------------------------------


@dataclass
class World:
    """State of the fake GitHub and relay, and the switches a scenario flips."""

    github_id: int = GITHUB_ID
    login: str = "octocat"
    roster: str = "active"
    files: dict[str, bytes] = field(default_factory=dict)
    profile: dict[str, Any] | None = None
    # device flow
    approved: bool = False
    slow_down_once: bool = False
    token_polls: int = 0
    refreshes: int = 0
    generation: int = 0
    access_token: str = ""
    refresh_token: str = ""
    # switches
    down: bool = False
    revoked: bool = False
    sync_failures: list[int] = field(default_factory=list)
    retry_after: str | None = None
    apply_then_fail: int = 0
    force_409: int = 0
    # logs
    relay_log: list[tuple[str, str]] = field(default_factory=list)
    sync_bodies: list[dict[str, Any]] = field(default_factory=list)
    erasures: int = 0

    def issue_tokens(self) -> dict[str, Any]:
        self.generation += 1
        self.access_token = f"ghu_access_{self.generation}"
        self.refresh_token = f"ghr_refresh_{self.generation}"
        return {
            "access_token": self.access_token,
            "token_type": "bearer",
            "expires_in": 28800,
            "refresh_token": self.refresh_token,
            "refresh_token_expires_in": 15811200,
        }

    def state_body(self) -> dict[str, Any]:
        return {
            "github_id": self.github_id,
            "login": self.login,
            "roster": self.roster,
            "profile": self.profile,
            "files": [
                {"path": p, "size": len(b), "sha256": sha(b)} for p, b in sorted(self.files.items())
            ],
            "last_merge_at": None,
        }

    def posts(self) -> list[str]:
        return [path for method, path in self.relay_log if method == "POST"]


def _handler(world: World) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:  # no access log, no IP, no token
            return

        def reply(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(body).encode() if not isinstance(body, bytes) else body
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(raw)

        def read_body(self) -> bytes:
            return self.rfile.read(int(self.headers.get("Content-Length", "0")))

        def do_GET(self) -> None:
            self.route("GET")

        def do_POST(self) -> None:
            self.route("POST")

        def route(self, method: str) -> None:
            url = urlparse(self.path)
            body = self.read_body()
            if url.path.startswith("/gh/"):
                self.github(url.path[3:], body)
            else:
                self.relay(method, url.path, parse_qs(url.query), body)

        # -- GitHub device flow ------------------------------------------------

        def github(self, path: str, body: bytes) -> None:
            form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            if path == "/login/device/code":
                self.reply(
                    200,
                    {
                        "device_code": "device-code-secret",
                        "user_code": "WDJB-MJHT",
                        "verification_uri": "https://github.com/login/device",
                        "expires_in": 900,
                        "interval": 5,
                    },
                )
            elif path == "/login/oauth/access_token":
                if form.get("grant_type") == "refresh_token":
                    world.refreshes += 1
                    if world.revoked or form.get("refresh_token") != world.refresh_token:
                        self.reply(200, {"error": "bad_refresh_token"})
                    else:
                        self.reply(200, world.issue_tokens())
                    return
                world.token_polls += 1
                if world.slow_down_once:
                    world.slow_down_once = False
                    self.reply(200, {"error": "slow_down", "interval": 10})
                elif not world.approved:
                    self.reply(200, {"error": "authorization_pending"})
                else:
                    self.reply(200, world.issue_tokens())
            else:
                self.reply(404, {})

        # -- relay -------------------------------------------------------------

        def relay(self, method: str, path: str, query: dict[str, list[str]], body: bytes) -> None:
            world.relay_log.append((method, path))
            if world.down:
                self.reply(503, {"code": "E_BUSY"})
                return
            auth = self.headers.get("Authorization", "")
            if world.revoked or auth != f"Bearer {world.access_token}":
                self.reply(401, {"code": "E_AUTH", "detail": "bad token"})
                return
            if method == "GET" and path == "/v1/state":
                self.reply(200, world.state_body())
            elif method == "GET" and path == "/v1/file":
                data = world.files.get(query["path"][0])
                start = int(query.get("from", ["0"])[0])
                if data is None:
                    self.reply(404, {"code": "E_PATH"})
                else:
                    self.reply(200, data[start:])
            elif method == "POST" and path == "/v1/sync":
                self.sync(json.loads(body))
            elif method == "POST" and path == "/v1/erasure":
                world.erasures += 1
                self.reply(202, {"requested": True})
            else:
                self.reply(404, {"code": "E_PATH"})

        def sync(self, req: dict[str, Any]) -> None:
            world.sync_bodies.append(req)
            if world.sync_failures:
                status = world.sync_failures.pop(0)
                headers = {"Retry-After": world.retry_after} if world.retry_after else {}
                code = {403: "E_SYNC_OFF", 422: "E_SCHEMA", 426: "E_CONSENT"}.get(status, "E_BUSY")
                body = {"code": code, "path": "events/x", "line": 12, "detail": "unknown key"}
                self.reply(status, body, headers)
                return
            if world.force_409:
                world.force_409 -= 1
                self.reply(409, {"code": "E_STALE", **world.state_body()})
                return
            prof = req.get("profile")
            if prof is not None:
                stored = world.profile
                if stored is not None and prof["rev"] <= stored["rev"]:
                    self.reply(409, {"code": "E_STALE", "detail": "profile rev"})
                    return
                if prof["sync"]["epoch"] < 1:
                    self.reply(422, {"code": "E_SCHEMA", "path": "profile.json", "line": 0})
                    return
                world.profile = prof
            accepted: dict[str, Any] = {}
            for entry in req["files"]:
                code = self.apply(entry, accepted)
                if code is not None:
                    self.reply(*code)
                    return
            if world.apply_then_fail:  # applied, but the answer is lost
                world.apply_then_fail -= 1
                self.reply(503, {"code": "E_BUSY"})
                return
            self.reply(202 if world.roster == "pending" else 200, {
                "accepted": accepted,
                "merged": "pending" if world.roster == "pending" else "queued",
            })  # fmt: skip

        def apply(self, entry: dict[str, Any], accepted: dict[str, Any]) -> tuple[int, Any] | None:
            path = entry["path"]
            if world.profile is None:
                return 426, {"code": "E_CONSENT", "path": path, "line": 0, "detail": "no profile"}
            if not world.profile["sync"]["enabled"]:
                return 403, {"code": "E_SYNC_OFF", "path": path, "line": 0, "detail": "off"}
            if PATH_RE.fullmatch(path) is None:
                return 422, {"code": "E_PATH", "path": path, "line": 0, "detail": "path"}
            have = world.files.get(path, b"")
            base = entry["base"]
            tail = entry["append"].encode("utf-8")
            if len(have) == base["size"] and sha(have) == base["sha256"]:
                for number, raw in enumerate(tail.split(b"\n")[:-1], start=1):
                    try:
                        json.loads(raw)
                    except ValueError:
                        return 422, {"code": "E_SCHEMA", "path": path, "line": number}
                world.files[path] = have + tail
            elif not (
                len(have) == base["size"] + len(tail)
                and have[base["size"] :] == tail
                and sha(have[: base["size"]]) == base["sha256"]
            ):  # not the same request again (step 9 of 9.4): the server moved on
                return 409, {"code": "E_STALE", "path": path, **world.state_body()}
            accepted[path] = {"size": len(world.files[path])}
            return None

    return Handler


class FakeServer:
    """Runs the fake in a thread. ``url`` is the base of both fakes."""

    def __init__(self, world: World) -> None:
        self.world = world
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler(world))
        self.url = f"http://127.0.0.1:{self._httpd.server_address[1]}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self) -> FakeServer:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


# ---------------------------------------------------------------------------
# The learner's side
# ---------------------------------------------------------------------------


class Clock:
    """A fake clock. ``sleep`` only advances it and records the wait."""

    def __init__(self) -> None:
        self.t = CLOCK0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def make_rev(seq: int, ts: int, ivl: int) -> ev.Rev:
    """A valid review line; the visible schedule is told apart by ``ivl``."""
    after = ev.After(ty=2, qu=2, due="2026-12-30", ivl=ivl, fac=0, left=0, s=2.0, d=3.0)
    return ev.Rev(
        seq=seq, ts=ts, card=CARD, rating=3, rk=1, ms=1000, ivl=ivl, lastivl=0, fac=0,
        sched="fsrs6", fq="review", did=DECK, day="2026-12-17", off=540, cv="a1b2c3d4e5f6",
        after=after,
    )  # fmt: skip


class Learner:
    """One install: the study code (the writer) and a ``SyncManager`` on the same data folder.

    The study code behaves as the sync lane documents: it writes ``device.json`` with the own
    device id and reads it again before each writer is opened (a fork or a switch-on changes it).
    """

    def __init__(self, tmp_path: Path, server: FakeServer, device: str = DEV_A) -> None:
        self.layout = LocalLayout.for_user(tmp_path, str(GITHUB_ID))
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        self.clock = Clock()
        self._ms = T0
        info_path = self.layout.data_dir / "device.json"
        if not info_path.exists():
            DeviceInfo(device_id=device).save(info_path)
        self.world = server.world

        def http(method: str, url: str, headers: Any, body: bytes | None) -> Any:
            url = url.replace("https://github.com", server.url + "/gh", 1)
            return urllib_http(method, url, headers, body)

        self.mgr = SyncManager(
            tmp_path,
            relay_url=server.url,
            client_id="Iv1.testclient",
            http=http,
            now=self.clock.now,
            sleep=self.clock.sleep,
        )
        self.tmp_path = tmp_path

    @property
    def device(self) -> str:
        info = DeviceInfo.load(self.layout.data_dir / "device.json")
        assert info.device_id is not None
        return info.device_id

    def study(self, *ivls: int) -> None:
        """Answer cards offline: one line per ``ivl``, appended to the own device's file."""
        with EventLogWriter(
            self.layout, self.device, clock=lambda: self._tick(), durable=False
        ) as w:
            for ivl in ivls:
                w.append_new(lambda seq, ts, ivl=ivl: make_rev(seq, ts, ivl))

    def _tick(self) -> int:
        self._ms += 1000
        return self._ms

    def login(self) -> None:
        """Device flow to the end: start, one pending poll, approve, poll."""
        self.world.approved = False
        start = self.mgr.login_start()
        assert start["user_code"] == "WDJB-MJHT"
        self.clock.advance(start["interval"])
        assert self.mgr.login_poll()["status"] == "pending"
        self.world.approved = True
        self.clock.advance(start["interval"])
        assert self.mgr.login_poll()["status"] == "ok"

    def consent(self) -> None:
        from sunreeview.store.profile import CONSENT_ITEMS

        assert self.mgr.grant_consent(list(CONSENT_ITEMS))["ok"]

    def own_files(self, device: str | None = None) -> dict[str, bytes]:
        """Local bytes of one device folder, by server path."""
        dev = device or self.device
        folder = self.layout.events_dir(dev)
        if not folder.is_dir():
            return {}
        return {f"events/{dev}/{p.name}": p.read_bytes() for p in sorted(folder.glob("*.jsonl"))}


def seqs_and_ivls(data: bytes, device: str) -> list[tuple[int, int]]:
    """``(seq, ivl)`` of every line of a file."""
    out = []
    for raw in data.split(b"\n")[:-1]:
        line = ev.parse_line(raw, device_id=device)
        assert isinstance(line, ev.Rev)
        out.append((line.seq, line.ivl))
    return out
