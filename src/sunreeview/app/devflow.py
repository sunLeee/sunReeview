"""GitHub device flow and token storage for the learner app (plan 1.15, contract 11.1).

Profile P (contract 11.5, decision of 2026-12-17): the app is an OAuth App. The device flow
needs only the ``client_id`` (no client secret) and asks for the scope ``public_repo``. The
token is used for the REST calls of ``gh_transport.py`` (fork, commit to the own fork, pull
request) and is sent nowhere else. The app is registered with token expiry off, so a token
does not expire. There is no refresh code: a refresh needs the client secret, which a desktop
app cannot keep (checked against the real GitHub, 2026-12-17). A 401, or a token that has an
``expires_at`` in the past, ends the login and the learner logs in again.

Everything GitHub does here is an assumption until the spike (docs/spike/github-contract.md)
has run. Each assumption carries an ``ASSUMPTION(S<number>)`` comment and lives in this module:

* S7: the device flow answers with ``device_code``, ``user_code``, ``verification_uri``,
  ``expires_in``, ``interval``, and the token endpoint answers HTTP 200 with an ``error`` key
  while the learner has not approved yet. ``scope=public_repo`` is accepted on the device
  code request of an OAuth App.
* A token file written by an older version may hold ``refresh_token`` keys. They are ignored
  on read and removed on the next write.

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
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview.store.fsutil import O_BINARY, replace_file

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
    """A user token. ``expires_at`` is ``None`` for a token that never expires."""

    access_token: str
    expires_at: float | None

    def __repr__(self) -> str:  # never print a secret
        return "TokenSet(<hidden>)"


class TokenStore:
    """The token file (mode 0600).

    The file holds one JSON object: the token plus ``github_id``, ``login`` and the flag
    ``relogin_required``. Every write goes to a temporary file, is flushed and renamed.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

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
        return TokenSet(access, _opt_float(data.get("expires_at")))

    def usable_access_token(self, now: float) -> str:
        """Return the stored access token. Raise ``ReloginRequired`` when it cannot be used.

        A token without a token file entry, or one whose ``expires_at`` has passed, ends the
        login: the tokens are dropped and the learner logs in again. No refresh is tried.
        """
        tokens = self.load()
        if tokens is None:
            raise ReloginRequired
        if tokens.expires_at is not None and now >= tokens.expires_at:
            self.drop_tokens()
            raise ReloginRequired
        return tokens.access_token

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
            expires_at=tokens.expires_at,
            refresh_token=None,  # a leftover of an older version
            refresh_expires_at=None,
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
            expires_at=None,
            refresh_token=None,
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

    def _tokens_from(self, data: Mapping[str, Any]) -> TokenSet | None:
        access = data.get("access_token")
        if not isinstance(access, str) or not access:
            return None
        expires_in = data.get("expires_in")
        # An app with token expiry on still answers ``expires_in``; the token is then used
        # until that time and the learner logs in again (no refresh).
        return TokenSet(
            access,
            self._now() + float(expires_in) if isinstance(expires_in, int | float) else None,
        )
