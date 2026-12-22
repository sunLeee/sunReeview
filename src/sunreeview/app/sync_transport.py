"""The wires of the sync engine: the ``Transport`` protocol and its two implementations.

``PrTransport`` (profile P, contract 11.5) is the engine's view of ``ForkPrTransport`` in
``gh_transport.py``. ``RelayTransport`` (profile R, an old design kept for tests and for an
operator who runs a relay) sends the tail to a relay and is acknowledged at once. The engine
(``SyncManager`` in ``sync.py``) only knows the ``Transport`` protocol. The retry rule both share
is in ``transport_retry.py``.

R-api ASSUMPTIONs about the relay answer shapes are marked here.

Only the standard library is used.
"""

from __future__ import annotations

import hashlib
import json
import random
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sunreeview.app.devflow import (
    Http,
    HttpResponse,
    NetworkError,
    ReloginRequired,
)
from sunreeview.app.gh_transport import LABEL_PENDING, ForkPrTransport, TransportAbort
from sunreeview.app.transport_retry import call_with_retry, error_dict, json_bytes
from sunreeview.store import profile as pf
from sunreeview.validator import join

CHUNK_LINES = 2000
CHUNK_BYTES = 512 * 1024
"""One request carries at most 2,000 lines or 512 KiB, whichever is smaller (9.3)."""

_Abort = TransportAbort
"""Stop the sync run with an error dict (it ends up in ``result['error']``)."""
_err = error_dict


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
        ...

    def fetch(self, path: str) -> bytes: ...

    def erase(self, res: dict[str, Any]) -> None: ...

    def finish(self, res: dict[str, Any]) -> dict[str, Any] | None:
        """After the push: open the pull request when needed (profile P)."""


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
            data = json_bytes(body)
            headers["Content-Type"] = "application/json"
        return self._http(method, self._relay + path, headers, data)

    def _call(self, method: str, path: str, body: Any = None) -> HttpResponse:
        """One authenticated call. A 401 ends the login (revoked or expired token): no refresh."""
        response = self._send(method, path, self._token(), body)
        if response.status == 401:
            self._on_relogin()
            raise ReloginRequired
        return response

    def _call_retry(self, method: str, path: str, body: Any = None) -> HttpResponse:
        """``_call`` with the retry rule of 9.3: 429, 503, 5xx and no answer wait and try again."""
        return call_with_retry(
            lambda: self._call(method, path, body),
            lambda response: response.status == 429 or response.status >= 500,
            self._sleep,
            self._rng,
            lambda status: _Abort(
                _err("E_BUSY", "the relay did not answer; the lines stay local", status=status)
            ),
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
            return {p: (len(b), sha256_hex(b)) for p, b in view.items() if p != "profile.json"}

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
