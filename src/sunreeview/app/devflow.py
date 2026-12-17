"""GitHub device flow, token storage and refresh for the learner app (plan 1.15, contract 11.1).

Profile P (contract 11.5, decision of 2026-12-17): the app is an OAuth App. The device flow
needs only the ``client_id`` (no client secret) and asks for the scope ``public_repo``. The
token is used for the REST calls of ``gh_transport.py`` (fork, commit to the own fork, pull
request) and is sent nowhere else. An OAuth App token does not expire, so the refresh code
below is used only when GitHub does send a refresh token (a GitHub App, the old relay design).

Everything GitHub does here is an assumption until the spike (docs/spike/github-contract.md)
has run. Each assumption carries an ``ASSUMPTION(S<number>)`` comment and lives in this module:

* S7: the device flow answers with ``device_code``, ``user_code``, ``verification_uri``,
  ``expires_in``, ``interval``, and the token endpoint answers HTTP 200 with an ``error`` key
  while the learner has not approved yet. ``scope=public_repo`` is accepted on the device
  code request of an OAuth App.
* S9: a refresh token (when there is one) is single use (rotation). The new pair is stored
  first. A file lock keeps two processes from refreshing together. A refresh needs no secret.

Token storage: a file in the app data folder with mode 0600, written to a temporary file,
flushed and renamed. The OS keychain is not used. Reason: the keyring package is a new
dependency, a headless Linux has no keychain, and the plan allows a 0600 file only when the
learner turns it on (1.15 token rules 4 and 5); this lane uses the file always and records the
decision in the lane notes. The token is never logged and never put in an exception message.

Only the standard library is used.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview.store.fsutil import O_BINARY, replace_file

# Typed ``Any``: each module exists on one platform family only (as in the writer lock).
try:  # POSIX.
    import fcntl as _fcntl_module

    fcntl: Any = _fcntl_module
except ImportError:  # pragma: no cover - exercised only on Windows
    fcntl = None

try:  # Windows.
    import msvcrt as _msvcrt_module

    msvcrt: Any = _msvcrt_module
except ImportError:
    msvcrt = None

_LOCK_WAIT_S = 30.0
"""How long a second process waits for the token lock on Windows before it gives up."""

__all__ = [
    "GITHUB_BASE",
    "OAUTH_SCOPE",
    "DeviceCode",
    "DeviceFlow",
    "Http",
    "HttpResponse",
    "NetworkError",
    "PollResult",
    "ReloginRequired",
    "TokenSet",
    "TokenStore",
    "urllib_http",
]

GITHUB_BASE = "https://github.com"
OAUTH_SCOPE = "public_repo"
SLOW_DOWN_STEP = 5
REFRESH_MARGIN_S = 600
"""Refresh ten minutes before the access token expires (plan 1.15)."""
HTTP_TIMEOUT_S = 30.0


# ---------------------------------------------------------------------------
# HTTP primitive (injectable, urllib based)
# ---------------------------------------------------------------------------


class NetworkError(OSError):
    """No HTTP answer: connection refused, timeout, DNS failure. The message has no URL."""


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    """Header names in lower case."""
    body: bytes

    def json(self) -> Any:
        """Decode the body as JSON. ``ValueError`` when it is not JSON."""
        return json.loads(self.body.decode("utf-8"))


Http = Callable[[str, str, Mapping[str, str], "bytes | None"], HttpResponse]
"""``http(method, url, headers, body) -> HttpResponse``. A 4xx or 5xx answer is a normal
return value; only a missing answer raises ``NetworkError``."""


def urllib_http(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None
) -> HttpResponse:
    """The default ``Http``, built on ``urllib.request``."""
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:  # noqa: S310
            return HttpResponse(
                response.status,
                {k.lower(): v for k, v in response.headers.items()},
                response.read(),
            )
    except urllib.error.HTTPError as exc:
        with contextlib.closing(exc):
            return HttpResponse(
                exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()
            )
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise NetworkError(type(exc).__name__) from None


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------


class ReloginRequired(Exception):
    """The stored token is gone or no longer works. The learner must run the device flow."""


@dataclass(frozen=True, slots=True)
class TokenSet:
    """A user token pair. ``expires_at`` is ``None`` for a token that never expires."""

    access_token: str
    refresh_token: str | None
    expires_at: float | None
    refresh_expires_at: float | None

    def __repr__(self) -> str:  # never print a secret
        return "TokenSet(<hidden>)"

    def expiring(self, now: float, margin: float = REFRESH_MARGIN_S) -> bool:
        return self.expires_at is not None and now >= self.expires_at - margin


def _lock_windows(fd: int) -> None:
    """Wait for the exclusive lock on byte 0 of ``fd``. Raise ``OSError`` after ``_LOCK_WAIT_S``."""
    deadline = time.monotonic() + _LOCK_WAIT_S
    while True:
        os.lseek(fd, 0, os.SEEK_SET)  # ``msvcrt.locking`` locks from the current position
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


class TokenStore:
    """The token file (mode 0600) with an advisory lock file next to it (S9).

    The file holds one JSON object: the tokens plus ``github_id``, ``login`` and the flag
    ``relogin_required``. Every write goes to a temporary file, is flushed and renamed.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + ".lock")

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        """Hold the cross-process lock. A second process waits for the first (S9)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._lock_path, os.O_RDWR | os.O_CREAT | O_BINARY, 0o600)
        try:
            try:
                if msvcrt is not None:
                    _lock_windows(fd)
                elif fcntl is not None:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                # Closing the descriptor drops the lock; the explicit unlock only keeps it short.
                with contextlib.suppress(OSError):
                    if msvcrt is not None:
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                    elif fcntl is not None:
                        fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def read_raw(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def load(self) -> TokenSet | None:
        data = self.read_raw()
        access = data.get("access_token")
        if not isinstance(access, str) or not access:
            return None
        refresh = data.get("refresh_token")
        return TokenSet(
            access,
            refresh if isinstance(refresh, str) and refresh else None,
            _opt_float(data.get("expires_at")),
            _opt_float(data.get("refresh_expires_at")),
        )

    def update(self, **fields: Any) -> None:
        """Merge ``fields`` into the file and write it atomically. ``None`` removes a key."""
        data = self.read_raw()
        for key, value in fields.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        self._write(data)

    def save_tokens(self, tokens: TokenSet) -> None:
        self.update(
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            expires_at=tokens.expires_at,
            refresh_expires_at=tokens.refresh_expires_at,
            relogin_required=None,
        )

    def clear(self) -> None:
        """Forget the tokens and the identity (log out)."""
        with contextlib.suppress(FileNotFoundError):
            self.path.unlink()

    def drop_tokens(self) -> None:
        """Forget the tokens but remember who the learner is, and that a new login is needed."""
        self.update(
            access_token=None,
            refresh_token=None,
            expires_at=None,
            refresh_expires_at=None,
            relogin_required=True,
        )

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(json.dumps(data, sort_keys=True).encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            replace_file(tmp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise


def _opt_float(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


# ---------------------------------------------------------------------------
# Device flow
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DeviceCode:
    """What the learner needs to approve a login. ``device_code`` stays inside the app."""

    device_code: str
    user_code: str
    verification_uri: str
    interval: int
    expires_in: int
    started_at: float

    def __repr__(self) -> str:
        return f"DeviceCode(user_code={self.user_code!r})"

    @property
    def deadline(self) -> float:
        return self.started_at + self.expires_in


@dataclass(frozen=True, slots=True)
class PollResult:
    status: str
    """``pending``, ``ok``, ``expired`` or ``denied``."""
    tokens: TokenSet | None = None
    interval: int | None = None
    """The interval to use from now on (it grows after ``slow_down``)."""
    detail: str | None = None


class DeviceFlow:
    """The device flow endpoints of GitHub (S7). No client secret is needed (AP-c31)."""

    def __init__(
        self,
        client_id: str,
        http: Http = urllib_http,
        *,
        now: Callable[[], float] = time.time,
        base_url: str = GITHUB_BASE,
        scope: str = OAUTH_SCOPE,
    ) -> None:
        self._client_id = client_id
        self._scope = scope
        self._http = http
        self._now = now
        self._base = base_url.rstrip("/")

    def _post_form(self, path: str, fields: Mapping[str, str]) -> dict[str, Any]:
        body = urllib.parse.urlencode(fields).encode("ascii")
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        response = self._http("POST", self._base + path, headers, body)
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            # A 5xx page or a proxy answer. The caller treats it like a missing answer.
            raise NetworkError(f"http {response.status}")
        return data

    def start(self) -> DeviceCode:
        """Ask for a device code (ASSUMPTION(S7): POST /login/device/code)."""
        data = self._post_form(
            "/login/device/code", {"client_id": self._client_id, "scope": self._scope}
        )
        try:
            return DeviceCode(
                device_code=str(data["device_code"]),
                user_code=str(data["user_code"]),
                verification_uri=str(data["verification_uri"]),
                interval=max(1, int(data.get("interval", 5))),
                expires_in=int(data.get("expires_in", 900)),
                started_at=self._now(),
            )
        except (KeyError, TypeError, ValueError):
            raise NetworkError("bad device code answer") from None

    def poll(self, code: DeviceCode, interval: int | None = None) -> PollResult:
        """Ask once whether the learner has approved (ASSUMPTION(S7): error codes in the body)."""
        if self._now() >= code.deadline:
            return PollResult("expired")
        data = self._post_form(
            "/login/oauth/access_token",
            {
                "client_id": self._client_id,
                "device_code": code.device_code,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            },
        )
        current = interval if interval is not None else code.interval
        error = data.get("error")
        if error == "authorization_pending":
            return PollResult("pending", interval=current)
        if error == "slow_down":
            new = data.get("interval")
            return PollResult(
                "pending",
                interval=int(new) if isinstance(new, int) else current + SLOW_DOWN_STEP,
            )
        if error == "expired_token":
            return PollResult("expired")
        if error == "access_denied":
            return PollResult("denied")
        if isinstance(error, str):
            return PollResult("denied", detail=error)
        tokens = self._tokens_from(data)
        if tokens is None:
            raise NetworkError("bad token answer")
        return PollResult("ok", tokens=tokens, interval=current)

    def refresh(self, tokens: TokenSet) -> TokenSet:
        """Rotate the pair (ASSUMPTION(S9): no client secret, the old refresh token dies).

        Raises ``ReloginRequired`` when GitHub refuses the refresh token, ``NetworkError``
        when there is no usable answer.
        """
        if tokens.refresh_token is None:
            raise ReloginRequired
        data = self._post_form(
            "/login/oauth/access_token",
            {
                "client_id": self._client_id,
                "grant_type": "refresh_token",
                "refresh_token": tokens.refresh_token,
            },
        )
        fresh = self._tokens_from(data)
        if fresh is None:
            if isinstance(data.get("error"), str):
                raise ReloginRequired
            raise NetworkError("bad refresh answer")
        return fresh

    def _tokens_from(self, data: Mapping[str, Any]) -> TokenSet | None:
        access = data.get("access_token")
        if not isinstance(access, str) or not access:
            return None
        now = self._now()
        refresh = data.get("refresh_token")
        expires_in = data.get("expires_in")
        refresh_in = data.get("refresh_token_expires_in")
        return TokenSet(
            access,
            refresh if isinstance(refresh, str) and refresh else None,
            now + float(expires_in) if isinstance(expires_in, int | float) else None,
            now + float(refresh_in) if isinstance(refresh_in, int | float) else None,
        )

    # -- the refresh rule of plan 1.15 ------------------------------------------------

    def fresh_access_token(
        self,
        store: TokenStore,
        *,
        rejected: str | None = None,
    ) -> str:
        """Return an access token that is not about to expire, refreshing under the file lock.

        ``rejected`` is a token the relay answered 401 to: it is refreshed even if its time
        is not up, unless another process already replaced it. The new pair is saved before
        it is used (S9). Raises ``ReloginRequired`` and marks the store when the refresh token
        is refused; a missing network leaves the stored pair as it is and raises
        ``NetworkError``.
        """
        with store.locked():
            tokens = store.load()
            if tokens is None:
                raise ReloginRequired
            stale = tokens.access_token == rejected or tokens.expiring(self._now())
            if not stale:
                return tokens.access_token
            try:
                fresh = self.refresh(tokens)
            except ReloginRequired:
                store.drop_tokens()
                raise
            store.save_tokens(fresh)
            return fresh.access_token
