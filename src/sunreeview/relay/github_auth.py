"""GitHub identity and installation tokens for the relay (contract 11.4).

Everything that depends on how GitHub really behaves is kept in this one module. Each guess
carries an ``ASSUMPTION(S<n>)`` comment; the numbers are the spike items of
docs/spike/github-contract.md. None of them has been checked against the real GitHub yet.

Two classes are public:

* ``GitHubAuthenticator`` turns a learner's user token into a numeric GitHub id.
* ``InstallationCredentials`` makes the environment variables that let ``git`` push with an
  installation token, without writing the token into a URL or into ``.git/config``.

Secrets (user tokens, client secret, private key, installation tokens) are never put into
exceptions, log lines or files. A user token lives only inside one ``authenticate`` call.
"""

from __future__ import annotations

import base64
import json
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from sunreeview.store.fsutil import CREATE_NO_WINDOW

# The relay lane owns auth.py and credentials.py. Until they are merged, the same public
# names are declared here so that this module imports on its own.
if TYPE_CHECKING:
    from sunreeview.relay.auth import Authenticator, AuthError
    from sunreeview.relay.credentials import GitCredentials
else:
    # Runtime fallback; the type checker sees only the real classes above.
    try:
        from sunreeview.relay.auth import Authenticator, AuthError
    except ImportError:  # pragma: no cover - used only before the relay lane is merged

        class AuthError(Exception):
            """The token is bad."""

        class Authenticator(Protocol):
            def authenticate(self, token: str) -> int: ...

    try:
        from sunreeview.relay.credentials import GitCredentials
    except ImportError:  # pragma: no cover - used only before the relay lane is merged

        class GitCredentials(Protocol):
            def git_env(self) -> dict[str, str]: ...


DEFAULT_API_BASE = "https://api.github.com"
# Refresh an installation token when it has less than this many seconds left.
REFRESH_MARGIN_S = 300
# ASSUMPTION(S11): installation tokens last about one hour. Used only if the response has
# no readable expires_at.
FALLBACK_TOKEN_LIFETIME_S = 1800
HTTP_TIMEOUT_S = 15.0
API_VERSION = "2022-11-28"


class GitHubError(Exception):
    """Base class of failures that are not a verdict about a learner token."""


class GitHubUnavailable(GitHubError):
    """GitHub cannot answer now. The relay maps this to E_BUSY (HTTP 503)."""

    def __init__(
        self, message: str, *, status: int | None = None, retry_after: float | None = None
    ):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class GitHubServerError(GitHubUnavailable):
    """GitHub answered with a 5xx status or could not be reached."""


class GitHubRateLimited(GitHubUnavailable):
    """GitHub answered 429 (or a 403 that is a rate limit). ``retry_after`` is in seconds."""


class GitHubConfigError(GitHubUnavailable):
    """GitHub rejected the relay's own credentials. Not the learner's fault; operator must act."""


# An HTTP callable: (method, url, headers, body) -> (status, headers, body).
# It must return error statuses instead of raising; it raises OSError when unreachable.
HttpResult = tuple[int, Mapping[str, str], bytes]
HttpFn = Callable[[str, str, Mapping[str, str], bytes | None], HttpResult]


def urllib_http(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None = None
) -> HttpResult:
    """Default transport: urllib, no redirects followed to other hosts needed here."""
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as resp:  # noqa: S310
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as err:
        data = err.read()
        return err.code, {k.lower(): v for k, v in err.headers.items()}, data
    except urllib.error.URLError:
        # Do not chain the URLError text: it may carry the URL.
        raise OSError("github unreachable") from None


def _retry_after(headers: Mapping[str, str]) -> float | None:
    raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


def _raise_for_transient(status: int, headers: Mapping[str, str], what: str) -> None:
    """Raise the exception kind that matches a 429, a 5xx or a rate-limit 403."""
    retry = _retry_after(headers)
    if status == 429:
        raise GitHubRateLimited(f"{what}: rate limited", status=status, retry_after=retry)
    # ASSUMPTION(S11): a secondary rate limit may come as 403 with Retry-After or with
    # x-ratelimit-remaining 0.
    if status == 403 and (retry is not None or headers.get("x-ratelimit-remaining") == "0"):
        raise GitHubRateLimited(f"{what}: rate limited", status=status, retry_after=retry)
    if status >= 500:
        raise GitHubServerError(f"{what}: github error {status}", status=status, retry_after=retry)


def _call(http: HttpFn, method: str, url: str, headers: Mapping[str, str], body: bytes | None):
    try:
        return http(method, url, headers, body)
    except OSError:
        raise GitHubServerError("github unreachable", status=None) from None


def _json_object(raw: bytes) -> dict:
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


class GitHubAuthenticator:
    """Check that a user token came from this app and return its numeric GitHub user id."""

    def __init__(
        self,
        client_id: str,
        client_secret_file: str | Path,
        api_base: str = DEFAULT_API_BASE,
        http: HttpFn | None = None,
    ):
        self._client_id = client_id
        self._secret_file = Path(client_secret_file)
        self._api = api_base.rstrip("/")
        self._http: HttpFn = http or urllib_http

    def _basic_header(self) -> str:
        try:
            secret = self._secret_file.read_text(encoding="utf-8").strip()
        except OSError:
            raise GitHubConfigError("client secret file unreadable") from None
        raw = f"{self._client_id}:{secret}".encode()
        return "Basic " + base64.b64encode(raw).decode("ascii")

    def authenticate(self, token: str) -> int:
        # A token with spaces or control characters cannot be a GitHub token and would
        # be a header injection risk.
        if not token or not token.isprintable() or any(c.isspace() for c in token):
            raise AuthError("bad token")
        user_id = self._check_issued_by_this_app(token)
        self._cross_check_user(token, user_id)
        return user_id

    def _check_issued_by_this_app(self, token: str) -> int:
        # ASSUMPTION(S10): POST /applications/{client_id}/token with the app's own
        # client_id:client_secret answers 200 with app.client_id and user.id for a token
        # this app issued, and 404 (or 422) for a token of another app or a revoked one.
        url = f"{self._api}/applications/{urllib.parse.quote(self._client_id, safe='')}/token"
        headers = {
            "Authorization": self._basic_header(),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "Content-Type": "application/json",
        }
        body = json.dumps({"access_token": token}).encode()
        status, resp_headers, data = _call(self._http, "POST", url, headers, body)
        if status == 200:
            doc = _json_object(data)
            app = doc.get("app")
            user = doc.get("user")
            if isinstance(app, dict) and app.get("client_id") not in (None, self._client_id):
                raise AuthError("token belongs to another app")
            user_id = user.get("id") if isinstance(user, dict) else None
            if not isinstance(user_id, int) or isinstance(user_id, bool):
                raise AuthError("token has no user")
            return user_id
        _raise_for_transient(status, resp_headers, "token check")
        if status in (404, 422):
            raise AuthError("token not issued by this app")
        if status in (401, 403):
            # ASSUMPTION(S10): 401 here means the relay's client secret is wrong.
            raise GitHubConfigError("github rejected the app credentials", status=status)
        raise GitHubServerError(f"token check: unexpected status {status}", status=status)

    def _cross_check_user(self, token: str, expected_id: int) -> None:
        # ASSUMPTION(S7): GET /user with a user token gives the same numeric id.
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }
        status, resp_headers, data = _call(self._http, "GET", f"{self._api}/user", headers, None)
        if status == 200:
            if _json_object(data).get("id") != expected_id:
                raise AuthError("token user mismatch")
            return
        _raise_for_transient(status, resp_headers, "user lookup")
        if status in (401, 403, 404):
            raise AuthError("token rejected")
        raise GitHubServerError(f"user lookup: unexpected status {status}", status=status)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class InstallationCredentials:
    """Installation token for git over HTTPS, cached and refreshed before it expires."""

    def __init__(
        self,
        *,
        installation_id: int | str,
        private_key_path: str | Path,
        app_id: int | str | None = None,
        client_id: str | None = None,
        api_base: str = DEFAULT_API_BASE,
        now: Callable[[], float] = time.time,
        http: HttpFn | None = None,
        openssl: str = "openssl",
    ):
        if app_id is None and client_id is None:
            raise ValueError("app_id or client_id is required")
        self._issuer = str(client_id if client_id is not None else app_id)
        self._installation_id = str(installation_id)
        self._key_path = Path(private_key_path)
        self._api = api_base.rstrip("/")
        self._now = now
        self._http: HttpFn = http or urllib_http
        self._openssl = openssl
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at = 0.0

    # The one place that decides what the JWT "iss" claim is.
    def _jwt_claims(self, now: float) -> dict[str, object]:
        # ASSUMPTION(S11): GitHub accepts the client id as "iss" (the app id works too).
        # iat is 60 s in the past for clock drift; exp stays under the 10 minute limit.
        return {"iat": int(now) - 60, "exp": int(now) + 540, "iss": self._issuer}

    def make_jwt(self) -> str:
        header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
        claims = _b64url(json.dumps(self._jwt_claims(self._now()), separators=(",", ":")).encode())
        signing_input = f"{header}.{claims}".encode("ascii")
        try:
            proc = subprocess.run(
                [self._openssl, "dgst", "-sha256", "-sign", str(self._key_path)],
                input=signing_input,
                capture_output=True,
                timeout=15,
                check=False,
                creationflags=CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError):
            raise GitHubConfigError("openssl could not run") from None
        if proc.returncode != 0 or not proc.stdout:
            # stderr is dropped on purpose: it may quote key material.
            raise GitHubConfigError("jwt signing failed")
        return f"{header}.{claims}.{_b64url(proc.stdout)}"

    def _mint(self) -> tuple[str, float]:
        # ASSUMPTION(S11): POST /app/installations/{id}/access_tokens with the app JWT
        # answers 201 with token and expires_at. The token is opaque: no length or prefix
        # is assumed (contract 11.4 requirement 4).
        inst = urllib.parse.quote(self._installation_id)
        url = f"{self._api}/app/installations/{inst}/access_tokens"
        headers = {
            "Authorization": f"Bearer {self.make_jwt()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "Content-Type": "application/json",
        }
        status, resp_headers, data = _call(self._http, "POST", url, headers, b"{}")
        if status in (200, 201):
            doc = _json_object(data)
            token = doc.get("token")
            if not isinstance(token, str) or not token:
                raise GitHubServerError("installation token response has no token", status=status)
            return token, self._parse_expiry(doc.get("expires_at"))
        _raise_for_transient(status, resp_headers, "installation token")
        if status in (401, 403, 404):
            raise GitHubConfigError("github rejected the installation request", status=status)
        raise GitHubServerError(f"installation token: unexpected status {status}", status=status)

    def _parse_expiry(self, value: object) -> float:
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value).timestamp()
            except ValueError:
                pass
        return self._now() + FALLBACK_TOKEN_LIFETIME_S

    def _current_token(self) -> str:
        with self._lock:
            now = self._now()
            if self._token is not None and now < self._expires_at - REFRESH_MARGIN_S:
                return self._token
            try:
                self._token, self._expires_at = self._mint()
            except GitHubUnavailable:
                # Keep using the old token while it is still valid, even inside the margin.
                if self._token is not None and now < self._expires_at:
                    return self._token
                raise
            return self._token

    def git_env(self) -> dict[str, str]:
        """Environment for one git fetch or push. Call it just before each command."""
        token = self._current_token()
        raw = f"x-access-token:{token}".encode()
        header = "Authorization: Basic " + base64.b64encode(raw).decode("ascii")
        # ASSUMPTION(S1): git over HTTPS takes the installation token as the password of
        # user x-access-token, sent through http.extraHeader.
        return {
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "http.extraHeader",
            "GIT_CONFIG_VALUE_0": header,
            "GIT_CONFIG_KEY_1": "credential.helper",
            "GIT_CONFIG_VALUE_1": "",
            "GIT_TERMINAL_PROMPT": "0",
        }
