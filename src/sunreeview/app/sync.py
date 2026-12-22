"""The sync engine of the learner app (contract 9.3, 9.4, 9.6, 10.1 to 10.3, 11.2, 11.3, 11.5).

``SyncManager`` is what the web UI calls. It owns no event writing: the event files of the own
device are written by the study code (the one writer, 6.10). The manager reads them, sends the
tail the other side does not have, receives the files of other devices and keeps the bookkeeping
(``sync-state.json``, ``device.json``). The local files are the source of truth: a line is never
removed or changed here, and a failed send leaves everything as it was (R9: outbox until ack).

The wire is a ``Transport``. The default is profile P (contract 11.5): ``ForkPrTransport`` in
``gh_transport.py`` commits to the learner's own fork and opens a pull request; there is no
server. There the offset is acknowledged when the pull request is merged and ``main`` of the
operator shows the bytes (9.4 step 7). ``RelayTransport`` (profile R, an old design kept for
tests and for an operator who runs a relay) sends the tail to a relay and is acknowledged at once.

Where things live (``data_dir`` is the app data folder; the layout is ``LocalLayout.for_user``)::

    <data_dir>/sunreeview/sync-auth.json          tokens, 0600 (see devflow.py)
    <data_dir>/sunreeview/<github id>/records/profile.json
    <data_dir>/sunreeview/<github id>/sync-state.json, device.json

Network failures never raise out of a public method: the result dict has ``ok`` False and an
``error`` with a ``code``. Assumptions about GitHub are marked ``ASSUMPTION(S<n>)``: the device
flow ones are in ``devflow.py``, the REST ones in ``gh_transport.py`` (the relay answer shapes
are here, marked R-api).

Only the standard library is used.
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from sunreeview import events as ev
from sunreeview.app import adopt
from sunreeview.app.deckstore import DeckStore
from sunreeview.app.devflow import (
    GITHUB_BASE,
    DeviceCode,
    DeviceFlow,
    Http,
    HttpResponse,
    NetworkError,
    ReloginRequired,
    TokenStore,
    urllib_http,
)
from sunreeview.app.gh_transport import (
    GITHUB_API_BASE,
    LABEL_PENDING,
    ForkGone,
    ForkPrTransport,
    TransportAbort,
)
from sunreeview.app.syncstate import DeviceInfo, FileOffset, SyncState, atomic_write
from sunreeview.ids import DEVICE_ID_RE, Aliases, new_device_id
from sunreeview.store import cache as ca
from sunreeview.store import profile as pf
from sunreeview.store import rebuild as rb
from sunreeview.store.eventlog import (
    LocalLayout,
    WriterLockError,
    list_devices,
    resolve_device_fork,
)
from sunreeview.validator import join

__all__ = ["CONSENT_VERSION", "SyncManager"]

CONSENT_VERSION = "2026-12-a"
"""The consent text version this app shows. ``course.json`` ``min_consent`` must not exceed it."""

MAX_RETRIES = 5
"""Retries after the first try (9.3: 1, 2, 4, 8, 16 seconds with +-50% jitter)."""
RETRY_AFTER_CAP_S = 300.0
CHUNK_LINES = 2000
CHUNK_BYTES = 512 * 1024
"""One request carries at most 2,000 lines or 512 KiB, whichever is smaller (9.3)."""
MAX_ROUNDS = 6

CONSENT_TEXT: Mapping[str, tuple[str, str]] = {
    "card_id": ("카드 id", "Card id"),
    "rating": ("복습 평가", "Review rating"),
    "timestamp": ("시각", "Time of the review"),
    "duration": ("소요 시간", "Time spent"),
    "sched_state": ("스케줄러 상태", "Scheduler state"),
    "device_id": ("장치 id", "Device id"),
    "utc_offset": ("UTC 오프셋", "UTC offset"),
    "app_version": ("앱 버전", "App version"),
    "deck_version": ("덱 버전", "Deck version"),
}

NOT_COLLECTED_TEXT: Mapping[str, tuple[str, str]] = {
    "card_body_edits": ("카드 본문 수정", "Card body edits"),
    "free_text": ("자유 입력 텍스트", "Free text"),
    "ip_address": ("IP 주소", "IP address"),
    "device_name": ("장치 이름", "Device name"),
    "location": ("위치", "Location"),
    "iana_timezone_name": ("시간대 이름", "Time zone name"),
}

PUBLIC_WARNING = (
    "공개 경고: 학습 기록은 공개 저장소의 git 이력에 영구히 남고 누구나 읽을 수 있습니다."
    " 삭제를 요청해도 이력에서 완전히 지울 수 없습니다.",
    "PUBLIC: your learning records stay forever in the git history of a public repository."
    " Anyone can read them. A deletion request cannot remove them from the history completely.",
)
"""The first line of the consent screen in profile P (contract 10.6, 11.5)."""

AUDIENCE = (
    "수집한 기록은 인터넷의 누구나 읽습니다. 다른 학습자의 기록도 읽을 수 있습니다."
    " 로그인 권한(public_repo)은 당신의 모든 공개 저장소에 쓰기를 허용합니다."
    " 이 앱은 자기 fork 의 학습 브랜치에만 씁니다.",
    "Anyone on the internet can read the data, and you can read other learners' data."
    " The login scope (public_repo) allows writing to all your public repositories."
    " This app writes only to the learner branch of your own fork.",
)


_Abort = TransportAbort
"""Stop the sync run with an error dict (it ends up in ``result['error']``)."""


class JoinCodeError(Exception):
    """The join code cannot be used now. ``code`` and ``message`` reach the screen."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"code": code, "detail": detail, **extra}


@dataclass(frozen=True, slots=True)
class _Server:
    """What the other side has (the answer of ``Transport.get_state``).

    ``files`` maps ``events/<device>/<name>`` to ``(size, sha256)`` of the copy the next
    commit builds on. ``acked`` (profile P only) is the same for what ``main`` of the operator
    shows: the merged bytes. R-api ASSUMPTION for the relay: the body of ``GET /v1/state`` is
    ``{"github_id", "login", "roster", "profile", "files": [{"path", "size", "sha256"}],
    "last_merge_at"}``. Contract 11.4 lists the contents but not the key names.
    """

    github_id: int | None
    login: str | None
    roster: str | None
    profile: pf.Profile | None
    files: Mapping[str, tuple[int, str]]
    last_merge_at: str | None
    acked: Mapping[str, tuple[int, str]] | None = None


@dataclass(frozen=True, slots=True)
class _Upload:
    """One event file to send. ``data`` is the whole local file (complete lines only)."""

    path: str
    """``events/<device>/<name>``."""
    base_size: int
    """The size of the other side's copy, a byte prefix of ``data``."""
    data: bytes


AckFn = Callable[[str, int, str], None]


class Transport(Protocol):
    """The wire of the sync engine. Two exist: ``PrTransport`` (default) and ``RelayTransport``."""

    kind: str

    def whoami(self) -> tuple[int, str | None] | None: ...

    def forget_identity(self) -> None: ...

    def prepare(self, hint: dict[str, Any] | None, res: dict[str, Any]) -> dict[str, Any] | None:
        """Make the fork and branch, read the pull request of the last run (profile P)."""

    def get_state(self) -> _Server: ...

    def submit(
        self,
        uploads: Sequence[_Upload],
        profile_bytes: bytes | None,
        res: dict[str, Any],
        on_ack: AckFn,
    ) -> str:
        """Send. ``done``, or ``stale`` when the state must be read again."""

    def fetch(self, path: str) -> bytes: ...

    def erase(self, res: dict[str, Any]) -> None: ...

    def finish(self, res: dict[str, Any]) -> dict[str, Any] | None:
        """After the push: open the pull request when needed (profile P)."""


def _now_stamp(moment: float) -> str:
    return pf.format_timestamp(datetime.fromtimestamp(moment, UTC))


def _chunks(data: bytes) -> list[bytes]:
    """Cut complete lines into pieces of at most 2,000 lines and 512 KiB (9.3)."""
    out: list[bytes] = []
    start = 0
    lines = 0
    pos = 0
    while pos < len(data):
        end = data.index(b"\n", pos) + 1
        if lines and (lines + 1 > CHUNK_LINES or end - start > CHUNK_BYTES):
            out.append(data[start:pos])
            start, lines = pos, 0
        lines += 1
        pos = end
    if pos > start:
        out.append(data[start:pos])
    return out


class RelayTransport:
    """Profile R: send the tail of the files to a relay and get the ack at once (contract 11.4)."""

    kind = "relay"

    def __init__(
        self,
        relay_url: str,
        http: Http,
        token_provider: Callable[[], str],
        on_relogin: Callable[[], None],
        sleep: Callable[[float], None],
        rng: random.Random,
    ) -> None:
        self._relay = relay_url.rstrip("/")
        self._http = http
        self._token = token_provider
        self._on_relogin = on_relogin
        self._sleep = sleep
        self._rng = rng

    def forget_identity(self) -> None:
        return None

    def prepare(self, hint: dict[str, Any] | None, res: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def finish(self, res: dict[str, Any]) -> dict[str, Any] | None:
        return None

    def _send(self, method: str, path: str, token: str, body: Any) -> HttpResponse:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        return self._http(method, self._relay + path, headers, data)

    def _call(self, method: str, path: str, body: Any = None) -> HttpResponse:
        """One authenticated call. A 401 ends the login (revoked or expired token): no refresh."""
        response = self._send(method, path, self._token(), body)
        if response.status == 401:
            self._on_relogin()
            raise ReloginRequired
        return response

    def _delay(self, attempt: int, response: HttpResponse | None) -> float:
        if response is not None:
            wait = response.headers.get("retry-after", "")
            if wait.strip().isdigit():
                return min(float(wait), RETRY_AFTER_CAP_S)
        return float(2**attempt) * self._rng.uniform(0.5, 1.5)

    def _call_retry(self, method: str, path: str, body: Any = None) -> HttpResponse:
        """``_call`` with the retry rule of 9.3: 429, 503, 5xx and no answer wait and try again."""
        response: HttpResponse | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self._call(method, path, body)
            except NetworkError:
                response = None
            if response is not None and not (response.status == 429 or response.status >= 500):
                return response
            if attempt < MAX_RETRIES:
                self._sleep(self._delay(attempt, response))
        status = response.status if response is not None else None
        raise _Abort(
            _err("E_BUSY", "the relay did not answer; the lines stay local", status=status)
        )

    @staticmethod
    def _reject(response: HttpResponse) -> _Abort:
        """Turn a 4xx answer into an error with the relay's code (11.3, no retry)."""
        try:
            data = response.json()
        except ValueError:
            data = None
        body = data if isinstance(data, dict) else {}
        return _Abort(
            _err(
                str(body.get("code") or f"HTTP_{response.status}"),
                str(body.get("detail") or ""),
                status=response.status,
                path=body.get("path"),
                line=body.get("line"),
            )
        )

    def get_state(self) -> _Server:
        response = self._call_retry("GET", "/v1/state")
        if response.status != 200:
            raise self._reject(response)
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            files: dict[str, tuple[int, str]] = {}
            for entry in data.get("files") or []:
                files[str(entry["path"])] = (int(entry["size"]), str(entry["sha256"]))
            profile = None
            if isinstance(data.get("profile"), dict):
                profile = pf.Profile.from_dict(data["profile"], strict=False)
            gid = data.get("github_id")
            return _Server(
                gid if isinstance(gid, int) and not isinstance(gid, bool) else None,
                data.get("login") if isinstance(data.get("login"), str) else None,
                data.get("roster") if isinstance(data.get("roster"), str) else None,
                profile,
                files,
                data.get("last_merge_at") if isinstance(data.get("last_merge_at"), str) else None,
            )
        except (ValueError, KeyError, TypeError, pf.ProfileError):
            raise _Abort(_err("E_PROTOCOL", "unreadable state answer from the relay")) from None

    def whoami(self) -> tuple[int, str | None] | None:
        """Learn the numeric GitHub id from the relay (ASSUMPTION(S7), plan 1.15)."""
        server = self.get_state()
        return (server.github_id, server.login) if server.github_id is not None else None

    def _post_sync(self, body: dict[str, Any], res: dict[str, Any]) -> dict[str, Any] | None:
        """POST one request. ``None`` means 409: read the state again and plan again (9.5)."""
        response = self._call_retry("POST", "/v1/sync", body)
        res["requests"] += 1
        if response.status == 409:
            return None
        if response.status not in (200, 202):
            raise self._reject(response)  # 403, 422, 426 and the rest: shown, never retried
        try:
            data = response.json()
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        if isinstance(data.get("merged"), str):
            res["merged"] = data["merged"]
        return data

    def submit(
        self,
        uploads: Sequence[_Upload],
        profile_bytes: bytes | None,
        res: dict[str, Any],
        on_ack: AckFn,
    ) -> str:
        profile_obj = json.loads(profile_bytes) if profile_bytes is not None else None
        first = True
        for up in uploads:
            hasher = hashlib.sha256(up.data[: up.base_size])
            pos = up.base_size
            for chunk in _chunks(up.data[up.base_size :]):
                body = {
                    "format_version": 1,
                    "files": [
                        {
                            "path": up.path,
                            "base": {"size": pos, "sha256": hasher.hexdigest()},
                            "append": chunk.decode("utf-8"),
                        }
                    ],
                    "profile": profile_obj if first else None,
                }
                answer = self._post_sync(body, res)
                if answer is None:
                    return "stale"
                accepted = (answer.get("accepted") or {}).get(up.path)
                acked = accepted.get("size") if isinstance(accepted, dict) else None
                hasher.update(chunk)
                pos += len(chunk)
                res["sent_lines"] += chunk.count(b"\n")
                res["sent_bytes"] += len(chunk)
                if isinstance(acked, int) and acked != pos:
                    return "stale"
                on_ack(up.path, pos, hasher.hexdigest())
                if first and profile_obj is not None:
                    res["profile_sent"] = True
                first = False
        if first and profile_obj is not None:
            body = {"format_version": 1, "files": [], "profile": profile_obj}
            if self._post_sync(body, res) is None:
                return "stale"
            res["profile_sent"] = True
        return "done"

    def fetch(self, path: str) -> bytes:
        query = urllib.parse.urlencode({"path": path, "from": 0})
        response = self._call_retry("GET", f"/v1/file?{query}")
        if response.status != 200:
            raise self._reject(response)
        return response.body

    def erase(self, res: dict[str, Any]) -> None:
        """10.5: ``POST /v1/erasure``."""
        response = self._call_retry("POST", "/v1/erasure", {"format_version": 1})
        if response.status not in (200, 202):
            raise self._reject(response)


class PrTransport:
    """Profile P: the engine's view of ``ForkPrTransport`` (contract 11.5).

    The state is the learner folder on the fork branch (what the next commit builds on) and on
    ``main`` of the operator (what is merged, so acknowledged). A submit is one commit with the
    complete new files; the tail test (9.4 step 4) is done by the engine against the branch.
    """

    kind = "pr"

    def __init__(self, inner: ForkPrTransport) -> None:
        self._t = inner
        self._bytes: dict[str, bytes] = {}
        self._review: dict[str, Any] | None = None
        self._join: bytes | None = None

    def offer_join(self, data: bytes | None) -> None:
        """Put ``join.json`` into the next commit (a learner who is not on the roster yet)."""
        self._join = data

    def forget_identity(self) -> None:
        self._t.forget_identity()

    def whoami(self) -> tuple[int, str | None] | None:
        return self._t.whoami()

    def prepare(self, hint: dict[str, Any] | None, res: dict[str, Any]) -> dict[str, Any] | None:
        try:
            self._review = self._t.prepare(hint, res)
        except NetworkError:
            raise _Abort(_err("E_NETWORK", "GitHub did not answer")) from None
        return self._review

    def get_state(self) -> _Server:
        gid, login = self._t.whoami()
        state = self._t.get_state()
        merged_view = state.main.files
        branch_view = state.branch.files
        combined = {**merged_view, **branch_view}
        self._bytes = combined
        raw_profile = combined.get("profile.json")
        profile = None
        if raw_profile is not None:
            try:
                data = json.loads(raw_profile)
                profile = pf.Profile.from_dict(data, strict=False)
            except (ValueError, TypeError, pf.ProfileError):
                profile = None

        def digest(view: Mapping[str, bytes]) -> dict[str, tuple[int, str]]:
            return {p: (len(b), _sha(b)) for p, b in view.items() if p != "profile.json"}

        roster = None
        review = self._review
        if review is not None and LABEL_PENDING in review.get("labels", []):
            roster = "pending"
        elif merged_view:
            roster = "active"
        return _Server(
            gid, login, roster, profile, digest(combined), None, acked=digest(merged_view)
        )

    def submit(
        self,
        uploads: Sequence[_Upload],
        profile_bytes: bytes | None,
        res: dict[str, Any],
        on_ack: AckFn,
    ) -> str:
        files = {up.path: up.data for up in uploads}
        if profile_bytes is not None:
            files["profile.json"] = profile_bytes
        if self._join is not None:
            files[join.JOIN_FILE] = self._join
        if not files:
            return "done"
        try:
            self._t.commit_files(files, "Add learning records")
        except NetworkError:
            raise _Abort(_err("E_NETWORK", "GitHub did not answer")) from None
        res["requests"] += 1
        res["committed"] = True
        for up in uploads:
            tail = up.data[up.base_size :]
            res["sent_lines"] += tail.count(b"\n")
            res["sent_bytes"] += len(tail)
        res["profile_sent"] = res["profile_sent"] or profile_bytes is not None
        return "done"  # the offsets are acknowledged when the PR is merged (9.4 step 7)

    def fetch(self, path: str) -> bytes:
        try:
            return self._bytes[path]
        except KeyError:
            raise _Abort(_err("E_PROTOCOL", "file is not in the fork or in main")) from None

    def erase(self, res: dict[str, Any]) -> None:
        """10.5 in profile P: an issue in the operator repository asks for the erasure."""
        gid, login = self._t.whoami()
        self._t.open_issue(
            f"Erasure request of learner {gid}",
            f"The learner {login} (GitHub id {gid}) asks to erase learners/{gid}/.",
        )

    def finish(self, res: dict[str, Any]) -> dict[str, Any] | None:
        try:
            pr = self._t.finish()
        except NetworkError:
            raise _Abort(_err("E_NETWORK", "GitHub did not answer")) from None
        if pr is not None:
            self._review = pr
            res["pr_number"] = pr["number"]
        return pr


class LocalBinder(Protocol):
    """What the study backend offers so the learner folder can move under it."""

    def detach(self) -> None: ...

    def attach(self, layout: LocalLayout, device_id: str | None) -> None: ...


class SyncManager:
    """Sync engine of one learner on this machine. Thread safe: one sync at a time."""

    def __init__(
        self,
        data_dir: Path,
        *,
        client_id: str,
        operator_repo: str | None = None,
        api_base: str = GITHUB_API_BASE,
        github_base: str = GITHUB_BASE,
        relay_url: str | None = None,
        transport: Transport | None = None,
        http: Http | None = None,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """``operator_repo`` ('owner/name') selects profile P, the default. ``relay_url`` selects
        the old relay transport. ``transport`` replaces both. ``api_base`` and ``github_base``
        are injected so that a test never reaches the real GitHub."""
        self._data_dir = Path(data_dir)
        self._http: Http = http if http is not None else urllib_http
        self._now = now
        self._sleep = sleep
        self._rng = random.Random()
        self._root = self._data_dir / "sunreeview"
        self._store = TokenStore(self._root / "sync-auth.json")
        self._flow = DeviceFlow(client_id, self._http, now=now, base_url=github_base)
        self._lock = threading.RLock()
        self._syncing = 0
        self._last_status: dict[str, Any] | None = None
        self.local_binder: LocalBinder | None = None
        """The study backend, told to close and reopen its folder when the learner folder moves
        (first consent) or the own device id changes. Without it the files are moved only."""
        self._pending_login: DeviceCode | None = None
        self._poll_interval = 5
        self._next_poll_at = 0.0
        self.on_remote_changed: Callable[[], None] | None = None
        """Called after files of other devices changed. The study code updates its cache with
        its own deck and aliases there. Without it the manager updates the cache by itself."""
        self._tr: Transport
        if transport is not None:
            self._tr = transport
        elif relay_url is not None:
            self._tr = RelayTransport(
                relay_url,
                self._http,
                self._access_token,
                self._store.drop_tokens,
                sleep,
                self._rng,
            )
        elif operator_repo is not None:
            self._tr = PrTransport(
                ForkPrTransport(
                    api_base,
                    operator_repo,
                    self._access_token,
                    self._http,
                    on_relogin=self._store.drop_tokens,
                    sleep=sleep,
                )
            )
        else:
            raise ValueError("give operator_repo (profile P), relay_url or a transport")

    def _access_token(self) -> str:
        """The stored token; ``ReloginRequired`` when it is missing or past its ``expires_at``."""
        return self._store.usable_access_token(self._now())

    # ------------------------------------------------------------------ paths and files

    def _layout(self, github_id: int) -> LocalLayout:
        return LocalLayout.for_user(self._data_dir, str(github_id))

    @staticmethod
    def _profile_path(layout: LocalLayout) -> Path:
        return layout.records_dir / "profile.json"

    @staticmethod
    def _device_path(layout: LocalLayout) -> Path:
        return layout.data_dir / "device.json"

    def _github_id(self) -> int | None:
        value = self._store.read_raw().get("github_id")
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def _read_profile(self, layout: LocalLayout) -> pf.Profile | None:
        try:
            return pf.Profile.loads(self._profile_path(layout).read_bytes())
        except (OSError, pf.ProfileError):
            return None

    def _write_profile(self, layout: LocalLayout, profile: pf.Profile) -> None:
        atomic_write(self._profile_path(layout), profile.to_bytes())

    def _ensure_device(self, layout: LocalLayout, info: DeviceInfo, sstate: SyncState) -> str:
        """Return the own device id. The study code normally wrote ``device.json`` already.

        Without that file a single own device folder is adopted (the most recent one when there
        are several), otherwise a new id is made.
        """
        if info.device_id is not None:
            return info.device_id
        own = [
            d
            for d in list_devices(layout.events_root)
            if DEVICE_ID_RE.fullmatch(d) and d not in sstate.sealed_devices
        ]
        if own:

            def newest(dev: str) -> float:
                files = list(layout.events_dir(dev).glob("*.jsonl"))
                return max((f.stat().st_mtime for f in files), default=0.0)

            info.device_id = max(own, key=lambda d: (newest(d), d))
        else:
            info.device_id = new_device_id()
        info.save(self._device_path(layout))
        return info.device_id

    # ------------------------------------------------------------------ login (device flow)

    def login_start(self) -> dict[str, Any]:
        """Start the device flow. The learner opens ``verification_uri`` and types ``user_code``."""
        with self._lock:
            try:
                code = self._flow.start()
            except NetworkError:
                return {"ok": False, "error": _err("E_NETWORK", "GitHub did not answer")}
            self._pending_login = code
            self._poll_interval = code.interval
            self._next_poll_at = self._now() + code.interval
            return {
                "ok": True,
                "verification_uri": code.verification_uri,
                "user_code": code.user_code,
                "interval": code.interval,
                "expires_in": code.expires_in,
            }

    def login_poll(self) -> dict[str, Any]:
        """Ask whether the learner approved. Respects ``interval`` and ``slow_down``."""
        with self._lock:
            code = self._pending_login
            if code is None:
                return {"status": "expired"}
            if self._now() >= code.deadline:
                self._pending_login = None
                return {"status": "expired"}
            wait = self._next_poll_at - self._now()
            if wait > 0:
                return {"status": "pending", "wait": wait}
            try:
                result = self._flow.poll(code, self._poll_interval)
            except NetworkError:
                self._next_poll_at = self._now() + self._poll_interval
                return {"status": "pending", "error": "network"}
            if result.interval:
                self._poll_interval = result.interval
            self._next_poll_at = self._now() + self._poll_interval
            if result.status in ("expired", "denied"):
                self._pending_login = None
                return {"status": result.status}
            if result.status == "pending" or result.tokens is None:
                return {"status": "pending", "interval": self._poll_interval}
            self._pending_login = None
            self._store.update(github_id=None, login=None)  # a new login may be another account
            self._tr.forget_identity()
            self._store.save_tokens(result.tokens)
            identified = self._identify()
            return {"status": "ok", "identified": identified, "github_id": self._github_id()}

    def _identify(self) -> bool:
        """Learn the numeric GitHub id (``GET /user``, or the relay's state, ASSUMPTION(S7))."""
        try:
            who = self._tr.whoami()
        except (_Abort, ReloginRequired, NetworkError):
            return False
        if who is None:
            return False
        github_id, name = who
        login = name if name and pf.LOGIN_ALIAS_RE.fullmatch(name) else None
        self._store.update(github_id=github_id, login=login)
        return True

    def logout(self) -> None:
        """Forget the token and the identity. Local learning records stay."""
        with self._lock:
            self._pending_login = None
            self._tr.forget_identity()
            self._store.clear()

    # ------------------------------------------------------------------ join code

    def set_join_code(self, code: str) -> dict[str, Any]:
        """Sign the learner's id with the join code and keep only the signature (open enrollment).

        The code is used for this one calculation and is not stored or logged. The signature
        fits this id alone and goes into the next commit as ``join.json``. The file is 0600.
        """
        with self._lock:
            gid = self._github_id()
            if gid is None:
                raise JoinCodeError("E_AUTH", "Log in before you enter the join code.")
            data = join.join_file_bytes(join.sign_join(code, gid))
            atomic_write(self._layout(gid).data_dir / join.JOIN_FILE, data, 0o600)
            return {"ok": True, "join_code_set": True}

    # ------------------------------------------------------------------ status and consent

    def _unsent(self, layout: LocalLayout, info: DeviceInfo, sstate: SyncState) -> tuple[int, int]:
        """Lines and bytes of the own device after the confirmed offsets (the next send)."""
        device = info.device_id
        if device is None:
            return 0, 0
        lines = size = 0
        directory = layout.events_dir(device)
        if directory.is_dir():
            for path in sorted(directory.glob("*.jsonl")):
                tail = _unsent_tail(path, sstate.confirmed(f"events/{device}/{path.name}"))
                size += len(tail)
                lines += tail.count(b"\n")
        return lines, size

    def _share_state(self, layout: LocalLayout, info: DeviceInfo, sstate: SyncState) -> str:
        profile = self._read_profile(layout)
        min_consent = profile.consent.version if profile is not None else CONSENT_VERSION
        state = pf.derive_state(
            profile,
            min_consent=min_consent,
            erasure_requested=info.erasure_requested_at is not None,
            roster_status=sstate.roster,
        )
        return state.value

    def sync_status(self) -> dict[str, Any]:
        """The state for the UI. Local only: no network call.

        While a sync holds the lock the answer is the last one with ``syncing`` true, so the
        screen can show progress instead of waiting.
        """
        if not self._lock.acquire(timeout=0.05):
            last = self._last_status or {"state": "K0", "logged_in": False}
            return {**last, "syncing": True}
        try:
            status = self._status_locked()
        finally:
            self._lock.release()
        self._last_status = status
        return status

    def _status_locked(self) -> dict[str, Any]:
        with self._lock:
            raw = self._store.read_raw()
            gid = self._github_id()
            status: dict[str, Any] = {
                "logged_in": self._store.load() is not None,
                "relogin_required": raw.get("relogin_required") is True,
                "github_id": gid,
                "login": raw.get("login"),
                "login_pending": self._pending_login is not None,
                "syncing": self._syncing > 0,
            }
            if gid is None:
                return {**status, "state": "K0", "sync_enabled": False, "consented": False}
            layout = self._layout(gid)
            info = DeviceInfo.load(self._device_path(layout))
            sstate = SyncState.load(layout.sync_state_path)
            profile = self._read_profile(layout)
            lines, size = self._unsent(layout, info, sstate)
            return {
                **status,
                "state": self._share_state(layout, info, sstate),
                "consented": profile is not None,
                "sync_enabled": profile is not None and profile.sync.enabled,
                "epoch": profile.sync.epoch if profile is not None else None,
                "device_id": info.device_id,
                "unsent_lines": lines,
                "unsent_bytes": size,
                "sealed_devices": list(sstate.sealed_devices),
                "last_sync_at": sstate.last_sync_at,
                "last_error": sstate.last_error,
                "roster": sstate.roster,
                "join_code_set": (layout.data_dir / join.JOIN_FILE).is_file(),
                "erasure_requested": info.erasure_requested_at is not None,
                **self._review_status(sstate),
            }

    def _review_status(self, sstate: SyncState) -> dict[str, Any]:
        """Profile P values for the sync screen: waiting PR, merged, rejection codes."""
        pr = sstate.pr or {}
        labels = pr.get("labels") if isinstance(pr.get("labels"), list) else []
        codes = pr.get("codes") if isinstance(pr.get("codes"), list) else []
        is_open = pr.get("state") == "open"
        return {
            "transport": self._tr.kind,
            "pr_number": pr.get("number"),
            "pr_url": pr.get("url"),
            "pr_pending": is_open,
            "pr_merged": pr.get("state") == "merged",
            "merged_prs": sstate.merged_prs,
            "pending_approval": is_open and LABEL_PENDING in labels,
            "rejected": is_open and "rejected" in labels,
            "reject_codes": list(codes) if is_open else [],
        }

    def _sealed_lines(self, layout: LocalLayout, sstate: SyncState) -> int:
        """Lines of sealed devices that were never confirmed (they are never sent)."""
        total = 0
        for device in sstate.sealed_devices:
            directory = layout.events_dir(device)
            if directory.is_dir():
                for path in directory.glob("*.jsonl"):
                    offset = sstate.confirmed(f"events/{device}/{path.name}")
                    total += _unsent_tail(path, offset).count(b"\n")
        return total

    def screen_status(self) -> dict[str, Any]:
        """The status in the shape of the sync screen (``web/sync_api.py``): one state name,
        the counts, the pull request and the last error. Local only: no network call."""
        raw = self.sync_status()
        gid = raw.get("github_id")
        share = raw.get("state")
        if raw.get("relogin_required"):
            state = "relogin_required"
        elif gid is None or not raw.get("logged_in"):
            state = "logged_out"
        elif share == "K5":
            state = "erased"
        elif share == "K4":
            state = "erasure_requested"
        elif not raw.get("consented"):
            state = "needs_consent"
        elif share == "K3":
            state = "consent_outdated"
        else:
            state = "sync_on" if raw.get("sync_enabled") else "sync_off"
        error = raw.get("last_error")
        code = error.get("code") if isinstance(error, dict) else None
        sealed = 0
        if gid is not None:
            layout = self._layout(gid)
            sealed = self._sealed_lines(layout, SyncState.load(layout.sync_state_path))
        out = {
            "state": state,
            "login": raw.get("login"),
            "enabled": bool(raw.get("sync_enabled")),
            "epoch": raw.get("epoch"),
            "last_sync_at": raw.get("last_sync_at"),
            "pending_lines": raw.get("unsent_lines", 0) if state == "sync_on" else 0,
            "sealed_lines": sealed,
            "error": {"code": code, "message": str(error.get("detail", ""))} if code else None,
            "online": code != "E_NETWORK",
            "syncing": bool(raw.get("syncing")),
            "transport": raw.get("transport"),
        }
        if "join_code_set" in raw and raw.get("transport") == "pr":
            out["roster"] = raw.get("roster")
            out["join_code_set"] = raw["join_code_set"]
        for key in (
            "pr_number",
            "pr_url",
            "pr_pending",
            "pr_merged",
            "merged_prs",
            "pending_approval",
            "rejected",
            "reject_codes",
        ):
            if key in raw:
                out[key] = raw[key]
        return out

    def _sample_line(self, device_id: str) -> str:
        """A real event line, made now and shown as it would be sent (10.1 item 2)."""
        moment = self._now()
        sample = ev.Rev(
            seq=1,
            ts=int(moment * 1000),
            card="e4ajq7ngxz5k2mrw-t9f3a1c07",
            rating=3,
            rk=1,
            ms=4200,
            ivl=3,
            lastivl=1,
            fac=0,
            sched="fsrs6",
            fq="review",
            did="m5xk2r7tq3ab",
            day=datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%d"),
            off=540,
            cv="a1b2c3d4e5f6",
            after=ev.After(ty=2, qu=2, due="2026-12-20", ivl=3, fac=0, left=0, s=4.5, d=5.1),
        )
        return ev.serialize_line(sample, device_id=device_id).decode("utf-8").rstrip("\n")

    def consent_text(self) -> dict[str, Any]:
        """The consent screen: nine items, a real sample line, who sees it, the bytes to send."""
        with self._lock:
            items = [
                {"id": item, "ko": CONSENT_TEXT[item][0], "en": CONSENT_TEXT[item][1]}
                for item in pf.CONSENT_ITEMS
            ]
            preview: dict[str, Any] = {"unsent_lines": 0, "unsent_bytes": 0, "head": []}
            gid = self._github_id()
            sample_device = "d-aaaaaaaaaaaa"
            if gid is not None:
                layout = self._layout(gid)
                info = DeviceInfo.load(self._device_path(layout))
                sstate = SyncState.load(layout.sync_state_path)
                lines, size = self._unsent(layout, info, sstate)
                preview.update(unsent_lines=lines, unsent_bytes=size)
                preview["head"] = self._preview_head(layout, info, sstate)
                sample_device = info.device_id or sample_device
            return {
                "public_warning": {"ko": PUBLIC_WARNING[0], "en": PUBLIC_WARNING[1]},
                "version": CONSENT_VERSION,
                "items": items,
                "sample_line": self._sample_line(sample_device),
                "audience": {"ko": AUDIENCE[0], "en": AUDIENCE[1]},
                "not_collected": [
                    {"id": key, "ko": ko, "en": en} for key, (ko, en) in NOT_COLLECTED_TEXT.items()
                ],
                "preview": preview,
            }

    def _preview_head(
        self, layout: LocalLayout, info: DeviceInfo, sstate: SyncState, limit: int = 5
    ) -> list[str]:
        """The first unsent lines as they would be sent (10.1 item 8)."""
        device = info.device_id
        out: list[str] = []
        if device is None or not layout.events_dir(device).is_dir():
            return out
        for path in sorted(layout.events_dir(device).glob("*.jsonl")):
            data = ev.truncate_to_last_lf(path.read_bytes())
            tail = data[sstate.confirmed(f"events/{device}/{path.name}") :]
            out.extend(part.decode("utf-8", "replace") for part in tail.split(b"\n")[:-1])
            if len(out) >= limit:
                break
        return out[:limit]

    # ------------------------------------------------------------------ consent, on and off

    def _fail(self, code: str, detail: str) -> dict[str, Any]:
        return {"ok": False, "error": _err(code, detail)}

    def grant_consent(self, items: list[str], *, history: str = "all") -> dict[str, Any]:
        """The learner agrees to all nine items (T1, T5, or T3 with a fresh consent).

        Writes ``records/profile.json`` and nothing else. No byte leaves the machine here.
        At the first consent the local learner folder moves to the id folder (``adopt``).
        ``history`` is ``all`` (default: the lines made so far are sent too) or ``from_now``
        (the lines made so far are sealed like those of a time with sync off, 2026-12-17).
        """
        with self._lock:
            gid = self._github_id()
            if gid is None:
                return self._fail("E_AUTH", "log in first")
            if sorted(items) != sorted(pf.CONSENT_ITEMS):
                return self._fail("E_CONSENT", "a consent must list all nine items once")
            if history not in ("all", "from_now"):
                return self._fail("E_CONSENT", "history must be all or from_now")
            layout = self._layout(gid)
            first = self._read_profile(layout) is None
            if first:
                self._adopt_local(gid)
            info = DeviceInfo.load(self._device_path(layout))
            sstate = SyncState.load(layout.sync_state_path)
            at = _now_stamp(self._now())
            stored = self._read_profile(layout)
            try:
                if stored is None:
                    login = self._store.read_raw().get("login")
                    alias = login if isinstance(login, str) else f"user-{gid}"
                    new = pf.grant_consent(
                        gid, alias, at, version=CONSENT_VERSION, items=items, min_consent=None
                    )
                    new_device = False
                else:
                    state = pf.derive_state(stored, min_consent=CONSENT_VERSION)
                    if state is pf.K3:
                        new = pf.reconsent(
                            stored, at, min_consent=CONSENT_VERSION,
                            version=CONSENT_VERSION, items=items,
                        )  # fmt: skip
                    elif state is pf.K2:
                        consent = pf.Consent(CONSENT_VERSION, at, tuple(items))
                        new = pf.turn_sync_on(
                            stored, at, min_consent=CONSENT_VERSION, new_consent=consent
                        )
                    else:
                        return {"ok": True, "state": self._share_state(layout, info, sstate)}
                    new_device = new.sync.enabled and not stored.sync.enabled
                pf.check_write(stored, new, folder_id=gid)
            except (pf.ProfileError, pf.TransitionError) as exc:
                return self._fail(getattr(exc, "code", "E_CONSENT"), str(exc))
            if new_device or (first and history == "from_now" and self._has_lines(layout)):
                if first:
                    self._ensure_device(layout, info, sstate)  # the device that holds the lines
                self._start_new_device(layout, info, sstate)
            elif first:
                self._bind(layout, self._ensure_device(layout, info, sstate))
            self._write_profile(layout, new)
            return {
                "ok": True,
                "state": self._share_state(layout, info, sstate),
                "epoch": new.sync.epoch,
            }

    @staticmethod
    def _has_lines(layout: LocalLayout) -> bool:
        root = layout.events_root
        return root.is_dir() and any(root.glob("d-*/*.jsonl"))

    def _adopt_local(self, gid: int) -> None:
        """Move the local learner folder to the id folder; the study backend lets go first."""
        binder = self.local_binder
        if binder is not None:
            binder.detach()
        try:
            adopt.adopt_local(self._data_dir, gid)
        finally:
            if binder is not None:
                binder.attach(self._layout(gid), None)

    def _bind(self, layout: LocalLayout, device_id: str | None) -> None:
        """Tell the study backend which folder and device id to write to."""
        if self.local_binder is not None:
            self.local_binder.detach()
            self.local_binder.attach(layout, device_id)

    def _start_new_device(self, layout: LocalLayout, info: DeviceInfo, sstate: SyncState) -> None:
        """Seal the current device and write on a new id from now on (10.3 turn-on steps 2, 3)."""
        if info.device_id is not None:
            sstate.seal(info.device_id)
            sstate.save(layout.sync_state_path)
        info.device_id = new_device_id()
        info.save(self._device_path(layout))
        self._bind(layout, info.device_id)

    def set_sync(self, enabled: bool, *, send_first: bool = False) -> dict[str, Any]:
        """Switch sync off (T2, unsent lines sealed forever) or on again (T3, epoch + 1).

        ``send_first`` is the "send now, then switch off" choice of 10.3: one sync runs first.
        """
        with self._lock:
            gid = self._github_id()
            if gid is None:
                return self._fail("E_AUTH", "log in first")
            if enabled is False and send_first:
                self.sync_now()
            layout = self._layout(gid)
            info = DeviceInfo.load(self._device_path(layout))
            sstate = SyncState.load(layout.sync_state_path)
            profile = self._read_profile(layout)
            if profile is None:
                if not enabled:
                    return {"ok": True, "state": "K0"}
                return self._fail("E_CONSENT", "give a consent first")
            if info.erasure_requested_at is not None:
                return self._fail("E_ERASURE_PENDING", "an erasure request is pending")
            at = _now_stamp(self._now())
            try:
                if enabled and not profile.sync.enabled:
                    new = pf.turn_sync_on(profile, at, min_consent=profile.consent.version)
                    self._start_new_device(layout, info, sstate)
                elif not enabled and profile.sync.enabled:
                    new = pf.turn_sync_off(profile, at, min_consent=profile.consent.version)
                    sstate.seal(self._ensure_device(layout, info, sstate))
                    sstate.save(layout.sync_state_path)
                else:
                    return {"ok": True, "state": self._share_state(layout, info, sstate)}
            except pf.TransitionError as exc:
                return self._fail("E_CONSENT", str(exc))
            self._write_profile(layout, new)
            return {
                "ok": True,
                "state": self._share_state(layout, info, sstate),
                "epoch": new.sync.epoch,
            }

    def request_erasure(self) -> dict[str, Any]:
        """T7 or T8: switch sync off, seal, and ask the relay to erase the learner (10.5)."""
        with self._lock:
            gid = self._github_id()
            if gid is None:
                return self._fail("E_AUTH", "log in first")
            layout = self._layout(gid)
            info = DeviceInfo.load(self._device_path(layout))
            sstate = SyncState.load(layout.sync_state_path)
            at = _now_stamp(self._now())
            profile = self._read_profile(layout)
            if profile is not None and profile.sync.enabled:
                new = pf.request_erasure(profile, at, min_consent=profile.consent.version)
                if info.device_id is not None:
                    sstate.seal(info.device_id)
                    sstate.save(layout.sync_state_path)
                self._write_profile(layout, new)
            info.erasure_requested_at = at
            info.erasure_sent = False
            info.save(self._device_path(layout))
            result = self.sync_now()
            return {**result, "erasure_requested": True}

    # ------------------------------------------------------------------ sync_now (9.4)

    def sync_now(self) -> dict[str, Any]:
        """Run the nine steps of 9.4 once. The result says what happened and never raises."""
        with self._lock:
            self._syncing += 1
            try:
                return self._sync_locked()
            finally:
                self._syncing -= 1

    def _sync_locked(self) -> dict[str, Any]:
        with self._lock:
            res: dict[str, Any] = {
                "ok": False,
                "state": None,
                "skipped": None,
                "sent_lines": 0,
                "sent_bytes": 0,
                "requests": 0,
                "received_files": 0,
                "merged": None,
                "forked": False,
                "profile_sent": False,
                "erasure_sent": False,
                "relogin_required": False,
                "committed": False,
                "review": None,
                "error": None,
            }
            layout: LocalLayout | None = None
            try:
                gid = self._github_id()
                if gid is None:
                    raise ReloginRequired
                layout = self._layout(gid)
                self._run(layout, res)
            except ReloginRequired:
                res["relogin_required"] = True
                res["error"] = _err("E_AUTH", "log in again")
            except _Abort as exc:
                res["error"] = exc.error
            res["ok"] = res["error"] is None
            if layout is not None:
                sstate = SyncState.load(layout.sync_state_path)
                if res["ok"] and not res["skipped"]:
                    sstate.last_sync_at = self._now()
                sstate.last_error = res["error"]
                sstate.save(layout.sync_state_path)
                res["state"] = self._share_state(
                    layout, DeviceInfo.load(self._device_path(layout)), sstate
                )
            return res

    def _run(self, layout: LocalLayout, res: dict[str, Any]) -> None:
        info = DeviceInfo.load(self._device_path(layout))
        sstate = SyncState.load(layout.sync_state_path)
        profile = self._read_profile(layout)
        erasure_open = info.erasure_requested_at is not None and not info.erasure_sent
        if profile is None and not erasure_open:
            # Before a consent nothing is created and nothing is sent (10.1 item 5).
            res["skipped"] = "no_consent"
            return
        try:
            changed = self._rounds(layout, info, sstate, profile, erasure_open, res)
        finally:
            sstate.save(layout.sync_state_path)
        if res["received_files"] or changed:
            self._refresh_cache(layout, res)

    def _rounds(
        self,
        layout: LocalLayout,
        info: DeviceInfo,
        sstate: SyncState,
        profile: pf.Profile | None,
        erasure_open: bool,
        res: dict[str, Any],
    ) -> bool:
        changed = False
        for _ in range(MAX_ROUNDS):
            try:
                self._record_review(sstate, self._tr.prepare(sstate.pr, res), res)
                server = self._tr.get_state()
                sstate.roster = server.roster
                self._ack_merged(sstate, server)
                if profile is not None:
                    profile = self._follow_server_profile(layout, info, sstate, profile, server)
                outcome = self._push(layout, info, sstate, server, profile, res)
            except ForkGone:
                res["fork_gone"] = res.get("fork_gone", 0) + 1
                continue  # the fork was deleted: make it again; local files are the source
            changed = changed or res["forked"]
            if outcome != "stale":
                break
        else:
            raise _Abort(_err("E_STALE", "the server state kept moving; try again later"))
        try:
            self._record_review(sstate, self._tr.finish(res), res)
        except ForkGone:
            raise _Abort(_err("E_STALE", "the fork changed during the sync; try again")) from None
        if erasure_open:
            self._tr.erase(res)
            info.erasure_sent = True
            info.save(self._device_path(layout))
            res["erasure_sent"] = True
        res["received_files"] = self._pull_others(layout, info, sstate, server)
        res["review"] = sstate.pr
        return changed

    @staticmethod
    def _ack_merged(sstate: SyncState, server: _Server) -> None:
        """Profile P: what ``main`` of the operator shows is acknowledged (9.4 step 7)."""
        if server.acked is None:
            return
        for path, (size, sha) in server.acked.items():
            sstate.files[path] = FileOffset(size, sha)

    @staticmethod
    def _record_review(
        sstate: SyncState, review: dict[str, Any] | None, res: dict[str, Any]
    ) -> None:
        """Keep the state of the pull request for the screen and for the next run."""
        if review is None:
            return
        old = sstate.pr or {}
        if review["state"] == "merged" and not (
            old.get("number") == review["number"] and old.get("state") == "merged"
        ):
            sstate.merged_prs += 1
            res["merged_pr"] = review["number"]
        sstate.pr = {
            "number": review["number"],
            "state": review["state"],
            "labels": list(review.get("labels", [])),
            "codes": list(review.get("codes", [])),
            "url": review.get("url"),
        }

    def _follow_server_profile(
        self,
        layout: LocalLayout,
        info: DeviceInfo,
        sstate: SyncState,
        profile: pf.Profile,
        server: _Server,
    ) -> pf.Profile:
        """9.4 step 3: take the server's profile when it wins; a higher epoch or off seals."""
        remote = server.profile
        if remote is None:
            return profile
        mine, theirs = profile.to_bytes(), remote.to_bytes()
        if mine == theirs or pf.pick_winner(mine, theirs) == mine:
            return profile
        seal = remote.sync.epoch > profile.sync.epoch or (
            profile.sync.enabled and not remote.sync.enabled
        )
        if seal and info.device_id is not None:
            sstate.seal(info.device_id)
            sstate.save(layout.sync_state_path)
        if remote.sync.enabled and remote.sync.epoch > profile.sync.epoch:
            info.device_id = new_device_id()
            info.save(self._device_path(layout))
        self._write_profile(layout, remote)
        return remote

    def _push(
        self,
        layout: LocalLayout,
        info: DeviceInfo,
        sstate: SyncState,
        server: _Server,
        profile: pf.Profile | None,
        res: dict[str, Any],
    ) -> str:
        """Steps 4 to 7. Returns ``done`` or ``stale`` (state must be read again)."""
        send_profile = profile is not None and (
            server.profile is None or profile.rev > server.profile.rev
        )
        allowed = profile is not None and profile.sync.enabled and server.roster != "erased"
        uploads: list[_Upload] = []
        device = ""
        if allowed:
            device = self._ensure_device(layout, info, sstate)
            for attempt in range(2):
                plan = rb.plan_upload(layout.events_dir(device), self._digests(device, server))
                if not plan.diverged:
                    for name, offset, _ in plan.tails:
                        raw = (layout.events_dir(device) / name).read_bytes()
                        local = ev.truncate_to_last_lf(raw)
                        uploads.append(_Upload(f"events/{device}/{name}", offset, local))
                    break
                if attempt:
                    raise _Abort(_err("E_FORK", "the device fork could not be resolved"))
                device = self._resolve_fork(layout, info, sstate, server, device, res)
        join_bytes = self._join_file(layout, server)
        send_join = join_bytes is not None and _sha(join_bytes) != sstate.join_sent
        if not uploads and not send_profile and not send_join:
            return "done"
        profile_bytes = profile.to_bytes() if send_profile and profile else None
        offer = getattr(self._tr, "offer_join", None)
        if offer is not None:
            offer(join_bytes)

        def on_ack(path: str, size: int, sha: str) -> None:
            sstate.files[path] = FileOffset(size, sha)
            sstate.save(layout.sync_state_path)

        outcome = self._tr.submit(uploads, profile_bytes, res, on_ack)
        if join_bytes is not None and offer is not None and res["committed"]:
            sstate.join_sent = _sha(join_bytes)
            sstate.save(layout.sync_state_path)
        return outcome

    @staticmethod
    def _join_file(layout: LocalLayout, server: _Server) -> bytes | None:
        """The signed ``join.json`` while the learner is not on the roster, else ``None``."""
        if server.roster == "active":
            return None
        try:
            return (layout.data_dir / join.JOIN_FILE).read_bytes()
        except OSError:
            return None

    @staticmethod
    def _digests(device: str, server: _Server) -> dict[str, tuple[int, str]]:
        prefix = f"events/{device}/"
        return {p[len(prefix) :]: v for p, v in server.files.items() if p.startswith(prefix)}

    def _resolve_fork(
        self,
        layout: LocalLayout,
        info: DeviceInfo,
        sstate: SyncState,
        server: _Server,
        device: str,
        res: dict[str, Any],
    ) -> str:
        """9.6: move the unsent lines to a new device id, restore the old files to the server's."""
        prefix = f"events/{device}/"
        remote: dict[str, bytes] = {}
        for path in server.files:
            if not path.startswith(prefix):
                continue
            remote[path[len(prefix) :]] = self._tr.fetch(path)
        if info.pending_fork_id is None:
            info.pending_fork_id = new_device_id()
            info.save(self._device_path(layout))
        resolution = None
        binder = self.local_binder
        if binder is not None:
            binder.detach()  # the study backend holds the writer lock of this folder
        try:
            resolution = resolve_device_fork(
                layout,
                device,
                remote,
                new_device_id_=info.pending_fork_id,
                other_undo_ranges=self._foreign_undo_ranges(layout, device),
            )
        except WriterLockError:
            raise _Abort(_err("E_WRITER_BUSY", "the event writer is open; try again")) from None
        finally:
            if binder is not None:
                # The old files now hold server bytes: write on the new id, or on the old one
                # when nothing moved. Opening again also catches the cache up.
                moved_to = resolution.new_device_id if resolution is not None else None
                binder.attach(layout, moved_to or device)
        if not resolution.forked or resolution.new_device_id is None:
            raise _Abort(_err("E_FORK", "no fork found although the files differ"))
        info.device_id = resolution.new_device_id
        info.pending_fork_id = None
        info.save(self._device_path(layout))
        for path, (size, sha) in server.files.items():
            if path.startswith(prefix):
                sstate.files[path] = FileOffset(size, sha)  # the old files now hold server bytes
        sstate.save(layout.sync_state_path)
        res["forked"] = True
        res["new_device_id"] = resolution.new_device_id
        res["moved_lines"] = resolution.moved_lines
        return resolution.new_device_id

    @staticmethod
    def _foreign_undo_ranges(layout: LocalLayout, own: str) -> list[tuple[int, int]]:
        """Ranges of ``td`` undo lines of other devices that target the forked device (9.6)."""
        from sunreeview.store.lines import parse_stored_line

        ranges: list[tuple[int, int]] = []
        for dev in list_devices(layout.events_root):
            if dev == own:
                continue
            for path in layout.events_dir(dev).glob("*.jsonl"):
                for raw in path.read_bytes().split(b"\n")[:-1]:
                    try:
                        line = parse_stored_line(raw, dev)
                    except ev.EventError:
                        continue
                    if isinstance(line, ev.Undo) and line.td == own:
                        ranges.append((line.tgt, line.to if line.to is not None else line.tgt))
        return ranges

    def _pull_others(
        self, layout: LocalLayout, info: DeviceInfo, sstate: SyncState, server: _Server
    ) -> int:
        """Step 8: store the server's copy of every other device file (sealed devices excepted)."""
        own = info.device_id
        count = 0
        for path, (size, sha) in sorted(server.files.items()):
            try:
                parsed = ev.parse_event_path(f"learners/1/{path}")
            except ev.EventError:
                continue
            device = parsed.device_id
            if device == own or sstate.is_sealed(device):
                continue
            local = layout.events_dir(device) / str(parsed.name)
            if local.is_file() and (local.stat().st_size, _sha(local.read_bytes())) == (size, sha):
                continue
            if own is None:
                raise _Abort(_err("E_FORK", "no own device id"))
            outcome = rb.receive_remote_file(
                layout.events_root, own, device, str(parsed.name), self._tr.fetch(path)
            )
            count += outcome != "unchanged"
        return count

    def _refresh_cache(self, layout: LocalLayout, res: dict[str, Any]) -> None:
        """Update the cache with the new files (9.4 step 8)."""
        try:
            if self.on_remote_changed is not None:
                self.on_remote_changed()
            else:
                aliases, deck_cards = self._deck_inputs()
                conn = ca.connect(layout.cache_path)
                try:
                    rb.update_cache(
                        conn, layout.events_root, aliases=aliases, deck_cards=deck_cards
                    )
                finally:
                    conn.close()
            res["cache_updated"] = True
        except Exception as exc:  # the files are safe; the cache can be rebuilt (8.2)
            res["cache_updated"] = False
            res["cache_error"] = type(exc).__name__

    def _deck_inputs(self) -> tuple[Aliases, list[str]]:
        """The aliases and card keys of the deck folder, as the study backend passes them.

        The cache keeps a hash of both. Without them a sync would fold the lines with no aliases
        and drop the deck-only card rows, and the study screen would be wrong until its next write.
        """
        deck_root = self._data_dir / "local" / "deck"
        if not deck_root.is_dir():
            return Aliases.empty(), []
        store = DeckStore(deck_root, self._data_dir / "local" / "media")
        return store.repo.aliases(), list(store.cards())


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _unsent_tail(path: Path, offset: int) -> bytes:
    """The complete lines of ``path`` after ``offset``, reading only the bytes after it.

    The status calls run at every open, close and tick: a file that is fully confirmed costs one
    ``stat`` and a long log is not read again and again. A half written last line is cut off.
    """
    if path.stat().st_size <= offset:
        return b""
    with path.open("rb") as handle:
        handle.seek(offset)
        return ev.truncate_to_last_lf(handle.read())
