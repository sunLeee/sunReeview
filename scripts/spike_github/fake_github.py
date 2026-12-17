"""Deterministic fake GitHub server for the profile R spike tooling (standard library only).

The server listens on 127.0.0.1 (random port) in a background thread. It is meant for tests and
for integration runs of ``python -m scripts.spike_github`` with ``--api-base <base_url>``; it never
talks to the network. The clock, the random numbers and the ids are injected, so two runs with the
same seed and the same requests give the same answers.

Quick start::

    with FakeGitHub(seed=1) as fake:
        world = fake.seed_standard_world()
        token = fake.issue_user_token(world.learner.login, world.app).access_token
        # ... run a client against fake.base_url, then look at fake.requests ...

What is simulated (the docs/spike/github-contract.md "expected result" of each item plus public
REST documentation knowledge; anything the author could not confirm is marked ``ASSUMPTION``):

* device flow: ``POST /login/device/code``, ``POST /login/oauth/access_token`` (pending, approval,
  access/refresh pair, refresh rotation, ``bad_refresh_token``, concurrent refresh race)
* ``GET /user``, ``GET /rate_limit``, ``GET /repos/{o}/{r}`` (404 without access)
* ``POST|DELETE /applications/{client_id}/token`` (client credentials as Basic auth)
* ``POST /app/installations/{id}/access_tokens`` (JWT checks, RS256 signature check with an
  injected public key, narrowed permissions and repositories), ``DELETE /installation/token``
* ``GET /repos/{o}/{r}/tarball[/{ref}]`` (302 to a codeload host, then 200 tar.gz without ``.git``)
* Git Data API (blobs, trees, commits, refs, merges, branches, commits by ref) with real git
  object ids, non fast-forward refusal and merge conflicts
* per request kind secondary rate limits (minute/hour counters, weights, 403/429, ``Retry-After``,
  optional lockout) and primary ``x-ratelimit-*`` headers
* git smart HTTP (``GET /{owner}/{repo}.git/info/refs``, ``POST .../git-upload-pack`` and
  ``.../git-receive-pack``): the credentials are checked, then ``git http-backend`` answers over a
  bare mirror of the in-memory repository (``fake_git.py``). A push is read back, so the REST
  routes, tarballs and merges see it, and what the REST routes write can be fetched by git
* failure switches (:meth:`FakeGitHub.inject_failure`): ``server_error``, ``slow``, ``bad_json``,
  ``disconnect``, ``token_expired``
* every request is recorded in :attr:`FakeGitHub.requests` (secrets masked, ``token`` kept in
  memory only)

All tokens produced here are fake random strings (prefixes ``ghu_`` user, ``ghr_`` refresh,
``ghs_`` installation, ``gho_`` OAuth app). The prefixes are assembled in code so that no
secret-looking literal exists in this file.
"""

from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import hmac
import io
import json
import math
import random
import re
import shutil
import tarfile
import tempfile
import threading
import time
import urllib.parse
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import core
from .fake_git import GitMirror

__all__ = [
    "DEFAULT_CLOCK_START",
    "FailureRule",
    "FakeApp",
    "FakeGitHub",
    "FakeInstallation",
    "FakeRepo",
    "FakeUser",
    "ManualClock",
    "RequestRecord",
    "SecondaryLimits",
    "StandardWorld",
    "UserTokenPair",
    "git_object_id",
    "parse_rsa_public_key",
    "rs256_verify",
]

# 2026-12-17T00:00:00Z
DEFAULT_CLOCK_START = 1_797_465_600.0

_PREFIX_USER = "g" + "hu_"
_PREFIX_REFRESH = "g" + "hr_"
_PREFIX_INSTALLATION = "g" + "hs_"
_PREFIX_OAUTH = "g" + "ho_"
_ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_LEVELS = {"read": 1, "write": 2, "admin": 3}
_DOC_URL = "https://docs.github.com/rest"
_SECONDARY_DOC_URL = (
    "https://docs.github.com/rest/overview/rate-limits-for-the-rest-api#about-secondary-rate-limits"
)
_ZERO_SHA = "0" * 40
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_SHA1_RE = re.compile(r"[0-9a-f]{40}")
_FAILURE_MODES = ("server_error", "slow", "bad_json", "disconnect", "token_expired")
_REQUEST_KINDS = ("blob", "tree", "commit", "ref", "merge", "push", "read")
_FILE_MODES = ("100644", "100755", "120000")


# --------------------------------------------------------------------------------------------
# Clock
# --------------------------------------------------------------------------------------------


class ManualClock:
    """A clock that only moves when told to. ``clock()`` returns seconds since the epoch.

    ``clock.sleep`` advances the clock, so it can be injected as the ``sleep`` of the code under
    test (a retry-after wait then takes no real time and the server sees the later time).
    """

    def __init__(self, start: float = DEFAULT_CLOCK_START) -> None:
        self._now = float(start)

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        self._now += float(seconds)
        return self._now

    def set(self, value: float) -> None:
        self._now = float(value)

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)


# --------------------------------------------------------------------------------------------
# Git object helpers (real git ids, so that the fake can sit next to a real git client)
# --------------------------------------------------------------------------------------------


def git_object_id(kind: str, data: bytes) -> str:
    """Return the SHA-1 object id git gives to ``data`` of the given kind."""
    return hashlib.sha1(f"{kind} {len(data)}".encode() + b"\0" + data).hexdigest()


def _tree_entries_bytes(entries: list[tuple[str, str, str, str]]) -> bytes:
    """Serialize ``(mode, type, name, sha)`` entries the way git does (dirs sort with ``/``)."""

    def key(entry: tuple[str, str, str, str]) -> bytes:
        name = entry[2].encode()
        return name + b"/" if entry[1] == "tree" else name

    out = b""
    for mode, _kind, name, sha in sorted(entries, key=key):
        out += mode.lstrip("0").encode() + b" " + name.encode() + b"\0" + bytes.fromhex(sha)
    return out


# --------------------------------------------------------------------------------------------
# RS256 verification with an injected public key (no third party library)
# --------------------------------------------------------------------------------------------

_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def _der_read(buf: bytes, pos: int) -> tuple[int, int, int]:
    tag = buf[pos]
    length = buf[pos + 1]
    pos += 2
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(buf[pos : pos + count], "big")
        pos += count
    return tag, pos, pos + length


def parse_rsa_public_key(pem: str) -> tuple[int, int]:
    """Return ``(n, e)`` of a PEM RSA public key (SubjectPublicKeyInfo or PKCS#1)."""
    body = "".join(line for line in pem.strip().splitlines() if not line.startswith("-----"))
    der = base64.b64decode(body)
    pkcs1 = "BEGIN RSA PUBLIC KEY" in pem
    tag, start, _end = _der_read(der, 0)
    if tag != 0x30:
        raise ValueError("not a DER sequence")
    if not pkcs1:
        _tag, _s, algorithm_end = _der_read(der, start)
        tag, bit_start, bit_end = _der_read(der, algorithm_end)
        if tag != 0x03:
            raise ValueError("not a SubjectPublicKeyInfo")
        der = der[bit_start + 1 : bit_end]
        _tag, start, _end = _der_read(der, 0)
    tag, n_start, n_end = _der_read(der, start)
    tag_e, e_start, e_end = _der_read(der, n_end)
    if tag != 0x02 or tag_e != 0x02:
        raise ValueError("not an RSA public key")
    return int.from_bytes(der[n_start:n_end], "big"), int.from_bytes(der[e_start:e_end], "big")


def rs256_verify(public_key: tuple[int, int], message: bytes, signature: bytes) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256 verification."""
    n, e = public_key
    size = (n.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    encoded = pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big")
    tail = _SHA256_DIGEST_INFO + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail
    return hmac.compare_digest(encoded, expected)


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# --------------------------------------------------------------------------------------------
# World model
# --------------------------------------------------------------------------------------------


@dataclass
class FakeUser:
    login: str
    id: int
    type: str = "User"


@dataclass
class FakeApp:
    """A GitHub App (``github_app``, tokens ``ghu_``) or an OAuth app (``oauth_app``, ``gho_``)."""

    client_id: str
    app_id: int
    name: str
    slug: str
    client_secret: str = field(repr=False)
    kind: str = "github_app"
    device_flow: bool = True
    expiring_tokens: bool = True
    # ASSUMPTION: the device flow refresh needs no client secret (docs/spike S9 asks exactly this).
    require_secret_for_refresh: bool = False
    public_key_pem: str | None = None
    _key: tuple[int, int] | None = field(default=None, repr=False)

    def set_public_key(self, pem: str | None) -> None:
        """Inject the public key that App JWTs are verified with (``None`` disables the check)."""
        self.public_key_pem = pem
        self._key = parse_rsa_public_key(pem) if pem else None


@dataclass
class FakeInstallation:
    id: int
    client_id: str
    account: str
    repositories: list[str]
    permissions: dict[str, str]
    repository_selection: str = "selected"


@dataclass
class _Commit:
    sha: str
    tree: str
    parents: list[str]
    message: str
    author: dict[str, str]
    committer: dict[str, str]
    time: int
    raw: bytes = field(default=b"", repr=False)


@dataclass
class FakeRepo:
    id: int
    owner: str
    name: str
    private: bool = True
    default_branch: str = "main"
    blobs: dict[str, bytes] = field(default_factory=dict, repr=False)
    # tree sha -> {path: (mode, blob sha)}; flat view of the whole tree below that sha
    trees: dict[str, dict[str, tuple[str, str]]] = field(default_factory=dict, repr=False)
    # tree sha -> [(mode, type, name, sha)]; only the entries directly inside that tree
    tree_entries: dict[str, list[tuple[str, str, str, str]]] = field(
        default_factory=dict, repr=False
    )
    commits: dict[str, _Commit] = field(default_factory=dict, repr=False)
    refs: dict[str, str] = field(default_factory=dict, repr=False)

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def key(self) -> str:
        return self.full_name.lower()

    def branch_sha(self, branch: str) -> str | None:
        return self.refs.get(f"refs/heads/{branch}")

    def files_at(self, ref: str) -> dict[str, bytes]:
        """Return ``{path: content}`` of a branch or commit sha (empty dict if unknown)."""
        sha = self.refs.get(f"refs/heads/{ref}") or self.refs.get(ref) or ref
        commit = self.commits.get(sha)
        if commit is None:
            return {}
        return {path: self.blobs[blob] for path, (_m, blob) in self.trees[commit.tree].items()}


@dataclass
class UserTokenPair:
    """What the device flow gave a user. ``access_token`` and ``refresh_token`` are fake."""

    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    login: str = ""
    client_id: str = ""


@dataclass
class _UserToken:
    token: str
    login: str
    client_id: str
    expires_at: float | None
    created_at: float
    refresh_token: str | None = None
    revoked: bool = False


@dataclass
class _InstallationToken:
    token: str
    installation_id: int
    permissions: dict[str, str]
    repositories: list[str]
    expires_at: float
    revoked: bool = False


@dataclass
class _RefreshRecord:
    refresh_token: str
    user_token: _UserToken
    expires_at: float
    status: str = "current"  # current | rotated | burned


@dataclass
class _RefreshGroup:
    arrived: int = 0
    done: bool = False
    outcomes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Device:
    device_code: str
    user_code: str
    client_id: str
    expires_at: float
    interval: int
    status: str = "pending"  # pending | approved | denied | used
    login: str = ""
    polls: int = 0
    last_poll: float | None = None
    auto_login: str | None = None
    auto_after: int = 0


@dataclass
class SecondaryLimits:
    """Secondary rate limit of content-generating requests (mutable at any time).

    ASSUMPTION: GitHub does not publish how requests are counted. The numbers follow the
    contract document (RK-10: 80 per minute, 500 per hour), the weights default to 1 for the five
    content-generating kinds and for a push, and 0 for reads. A rejected request is not counted.
    ``scope`` is ``"installation"`` (default), ``"token"`` or ``"app"``.
    """

    per_minute: float | None = 80
    per_hour: float | None = 500
    weights: dict[str, float] = field(
        default_factory=lambda: {
            "blob": 1,
            "tree": 1,
            "commit": 1,
            "ref": 1,
            "merge": 1,
            "push": 1,
            "read": 0,
        }
    )
    status: int = 403
    scope: str = "installation"
    # ASSUMPTION (off by default): a rejection locks the key out for at least this many seconds,
    # and the counters start from zero when the lockout ends. The default sliding window frees
    # one slot at a time instead.
    lockout_seconds: float | None = None


@dataclass
class FailureRule:
    """One failure mode switch. ``times=None`` means until cleared."""

    mode: str
    path_prefix: str = ""
    method: str | None = None
    times: int | None = None
    status: int = 500
    delay: float = 0.0
    hits: int = 0

    def matches(self, method: str, path: str) -> bool:
        if self.times is not None and self.hits >= self.times:
            return False
        if self.method and self.method.upper() != method:
            return False
        return path.startswith(self.path_prefix)


@dataclass
class StandardWorld:
    """The world made by :meth:`FakeGitHub.seed_standard_world`."""

    ops: FakeUser
    learner: FakeUser
    app: FakeApp
    foreign_app: FakeApp
    repo: FakeRepo
    installation: FakeInstallation


@dataclass
class RequestRecord:
    """One request the server received. Secrets are masked; ``token`` stays in memory only."""

    seq: int
    time: float
    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, Any]
    body: Any
    auth: dict[str, Any]
    status: int = 0
    kind: str | None = None
    weight: float = 0
    rate_limited: str | None = None  # "primary" | "secondary"
    failure: str | None = None
    response_headers: dict[str, Any] = field(default_factory=dict)
    token: str | None = field(default=None, repr=False)
    raw_body: bytes = field(default=b"", repr=False)

    @property
    def has_authorization(self) -> bool:
        return "authorization" in self.headers

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "time": self.time,
            "method": self.method,
            "path": self.path,
            "query": self.query,
            "headers": self.headers,
            "body": self.body,
            "auth": self.auth,
            "status": self.status,
            "kind": self.kind,
            "weight": self.weight,
            "rate_limited": self.rate_limited,
            "failure": self.failure,
            "response_headers": self.response_headers,
        }


# --------------------------------------------------------------------------------------------
# Request / response plumbing
# --------------------------------------------------------------------------------------------


class _BadRequest(Exception):
    pass


@dataclass
class _Request:
    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: bytes

    def json_body(self, *, default: Any = None) -> Any:
        if not self.body.strip():
            return default
        try:
            return json.loads(self.body)
        except ValueError:
            raise _BadRequest("Problems parsing JSON") from None

    def payload(self) -> dict[str, Any]:
        """Form or JSON body of the OAuth endpoints, plus the query, as a flat dict."""
        out: dict[str, Any] = dict(self.query)
        kind = self.headers.get("content-type", "").lower()
        if "json" in kind:
            data = self.json_body(default={})
            if isinstance(data, dict):
                out.update(data)
        elif self.body:
            out.update(dict(urllib.parse.parse_qsl(self.body.decode("utf-8", "replace"))))
        return out


@dataclass
class _Response:
    status: int
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    content_type: str = "application/json; charset=utf-8"

    def payload(self) -> bytes:
        if self.body is None:
            return b""
        if isinstance(self.body, bytes):
            return self.body
        return json.dumps(self.body).encode("utf-8")


_DROP = object()


@dataclass
class _Auth:
    kind: str = "none"  # none | invalid | expired | user | installation | jwt | client_basic
    token: str | None = None
    user_token: _UserToken | None = None
    inst_token: _InstallationToken | None = None
    jwt_app: FakeApp | None = None
    basic: tuple[str, str] | None = None
    signature_checked: bool = False
    forced: bool = False  # expired by the token_expired failure switch

    @property
    def usable(self) -> bool:
        return self.kind not in ("invalid", "expired")


@dataclass
class _Route:
    method: str
    pattern: re.Pattern[str]
    func: Callable[..., Any]
    kind: Any = None  # str | Callable[[_Request], str | None] | None
    api: bool = True  # api routes get x-ratelimit headers, 401 for bad credentials


_ROUTES: list[_Route] = []


def _git_kind(request: _Request) -> str:
    """Request kind of the git credential check: the receive-pack advertisement is the push."""
    return "push" if request.query.get("service") == "git-receive-pack" else "read"


def _route(
    method: str, pattern: str, *, kind: Any = "default", api: bool = True
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorate(func: Callable[..., Any]) -> Callable[..., Any]:
        resolved = ("read" if method == "GET" else None) if kind == "default" else kind
        _ROUTES.append(_Route(method, re.compile(pattern + r"\Z"), func, resolved, api))
        return func

    return decorate


def _message(status: int, text: str, **extra: Any) -> _Response:
    body: dict[str, Any] = {"message": text, "documentation_url": _DOC_URL, "status": str(status)}
    body.update(extra)
    return _Response(status, body)


# --------------------------------------------------------------------------------------------
# The server
# --------------------------------------------------------------------------------------------


class FakeGitHub:
    """A fake GitHub on 127.0.0.1. Use as a context manager or call start()/stop()."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] | None = None,
        seed: int = 0,
        port: int = 0,
        codeload_host: str = "localhost",
        tarball_compresslevel: int = 1,
    ) -> None:
        self.clock: Callable[[], float] = ManualClock() if clock is None else clock
        self._rng = random.Random(seed)
        self._port_request = port
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

        # Tunables (plain attributes, change them between requests).
        self.access_token_ttl = 28800
        self.refresh_token_ttl = 15811200
        self.installation_token_ttl = 3600
        self.device_code_ttl = 900
        self.device_interval = 5
        # ASSUMPTION: GitHub answers slow_down when polled faster than interval; off by default
        # so that tests with a frozen clock can poll back to back.
        self.enforce_poll_interval = False
        # "one_wins" | "both_fail" | "both_succeed" for refreshes that overlap (see refresh_gate)
        self.refresh_race = "one_wins"
        # Number of requests with the same refresh token that are held until all have arrived,
        # then decided together by ``refresh_race``. 1 means no waiting (strictly sequential).
        self.refresh_gate_parties = 1
        self.refresh_gate_timeout = 5.0
        # ASSUMPTION: the old access token keeps working after a refresh until it expires.
        self.revoke_old_access_on_refresh = False
        # The tarball redirect points at this host name. "localhost" differs from 127.0.0.1 so
        # that a client has to drop its credentials on the redirect (like codeload.github.com).
        self.codeload_host = codeload_host
        self.codeload_ttl = 300
        self.tarball_compresslevel = tarball_compresslevel
        self.primary_limit = 5000
        self.anonymous_limit = 60
        self.secondary = SecondaryLimits()

        # State.
        self._users: dict[str, FakeUser] = {}
        self._apps: dict[str, FakeApp] = {}
        self._installations: dict[int, FakeInstallation] = {}
        self._repos: dict[str, FakeRepo] = {}
        self._grants: dict[tuple[str, str], str] = {}
        self._user_tokens: dict[str, _UserToken] = {}
        self._inst_tokens: dict[str, _InstallationToken] = {}
        self._refresh_records: dict[str, _RefreshRecord] = {}
        self._refresh_groups: dict[str, _RefreshGroup] = {}
        self._devices: dict[str, _Device] = {}
        self._auto_approve: tuple[str, int] | None = None
        self._codeload: dict[str, tuple[str, str, float]] = {}
        self._tar_cache: dict[tuple[str, str], bytes] = {}
        self._primary: dict[str, list[float]] = {}  # key -> [window start, used]
        self._secondary_log: dict[str, deque[tuple[float, float]]] = {}
        self._secondary_locks: dict[str, float] = {}
        self._failures: list[FailureRule] = []
        self._ids = {"user": 1000, "app": 100, "inst": 5000, "repo": 9000}
        self._seq = 0
        self.requests: list[RequestRecord] = []
        self.world: StandardWorld | None = None
        self._git_dir: Path | None = None
        self._mirror: GitMirror | None = None

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> FakeGitHub:
        if self._server is not None:
            return self
        server = ThreadingHTTPServer(("127.0.0.1", self._port_request), _Handler)
        server.daemon_threads = True
        server.fake = self  # type: ignore[attr-defined]
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        if self._git_dir is not None:
            shutil.rmtree(self._git_dir, ignore_errors=True)
            self._git_dir = self._mirror = None

    def __enter__(self) -> FakeGitHub:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("the fake server is not started")
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        """``http://127.0.0.1:<port>``; use it as api, web and git base."""
        return f"http://127.0.0.1:{self.port}"

    # ------------------------------------------------------------------ determinism helpers

    def _token(self, prefix: str, length: int = 36) -> str:
        return prefix + "".join(self._rng.choices(_ALNUM, k=length))

    def _hex(self, length: int) -> str:
        return "".join(self._rng.choices("0123456789abcdef", k=length))

    def _next_id(self, kind: str) -> int:
        self._ids[kind] += 1
        return self._ids[kind]

    def _now(self) -> float:
        return float(self.clock())

    # ------------------------------------------------------------------ world building

    def add_user(self, login: str, *, id: int | None = None, type: str = "User") -> FakeUser:
        with self._lock:
            user = FakeUser(login, id if id is not None else self._next_id("user"), type)
            self._users[login.lower()] = user
            return user

    def add_app(
        self,
        client_id: str | None = None,
        *,
        name: str = "spike app",
        app_id: int | None = None,
        client_secret: str | None = None,
        kind: str = "github_app",
        device_flow: bool = True,
        expiring_tokens: bool | None = None,
        require_secret_for_refresh: bool = False,
        public_key_pem: str | None = None,
    ) -> FakeApp:
        """Register an App. ``kind="oauth_app"`` makes ``gho_`` tokens that do not expire."""
        with self._lock:
            number = self._next_id("app")
            app = FakeApp(
                client_id=client_id or f"Iv23fake{number:08d}",
                app_id=app_id if app_id is not None else number,
                name=name,
                slug=re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"app-{number}",
                client_secret=client_secret or self._hex(40),
                kind=kind,
                device_flow=device_flow,
                expiring_tokens=(kind == "github_app")
                if expiring_tokens is None
                else expiring_tokens,
                require_secret_for_refresh=require_secret_for_refresh,
            )
            app.set_public_key(public_key_pem)
            self._apps[app.client_id] = app
            return app

    def add_repo(
        self,
        full_name: str,
        *,
        private: bool = True,
        default_branch: str = "main",
        files: Mapping[str, bytes | str] | None = None,
    ) -> FakeRepo:
        """Create a repository, with an initial commit on the default branch if ``files`` is set."""
        owner, _, name = full_name.partition("/")
        with self._lock:
            repo = FakeRepo(self._next_id("repo"), owner, name, private, default_branch)
            repo.trees[_EMPTY_TREE] = {}
            repo.tree_entries[_EMPTY_TREE] = []
            self._repos[repo.key] = repo
            if files:
                self._commit_files(repo, default_branch, files, "seed")
            return repo

    def add_installation(
        self,
        app: FakeApp,
        account: str,
        repositories: Iterable[str],
        *,
        permissions: Mapping[str, str] | None = None,
        repository_selection: str = "selected",
    ) -> FakeInstallation:
        with self._lock:
            installation = FakeInstallation(
                id=self._next_id("inst"),
                client_id=app.client_id,
                account=account,
                repositories=[r.lower() for r in repositories],
                permissions=dict(permissions or {"contents": "write", "metadata": "read"}),
                repository_selection=repository_selection,
            )
            self._installations[installation.id] = installation
            return installation

    def grant_repo_access(self, login: str, full_name: str, permission: str = "read") -> None:
        """Give a user access to a repository (the owner has admin access already)."""
        with self._lock:
            self._grants[(login.lower(), full_name.lower())] = permission

    def commit_files(
        self,
        full_name: str,
        branch: str,
        files: Mapping[str, bytes | str],
        message: str = "commit",
        *,
        parent_branch: str | None = None,
    ) -> str:
        """Commit ``files`` on top of ``branch`` (created from ``parent_branch`` or empty)."""
        with self._lock:
            repo = self._repos[full_name.lower()]
            return self._commit_files(repo, branch, files, message, parent_branch=parent_branch)

    def _commit_files(
        self,
        repo: FakeRepo,
        branch: str,
        files: Mapping[str, bytes | str],
        message: str,
        *,
        parent_branch: str | None = None,
    ) -> str:
        parent = repo.branch_sha(branch) or (
            repo.branch_sha(parent_branch) if parent_branch else None
        )
        flat = dict(repo.trees[repo.commits[parent].tree]) if parent else {}
        for path, content in files.items():
            data = content.encode() if isinstance(content, str) else content
            sha = git_object_id("blob", data)
            repo.blobs[sha] = data
            flat[path] = ("100644", sha)
        tree = self._store_tree(repo, flat)
        identity = {"name": "seed", "email": "seed@example.invalid"}
        commit = self._store_commit(repo, tree, [parent] if parent else [], message, identity)
        repo.refs[f"refs/heads/{branch}"] = commit.sha
        return commit.sha

    def seed_standard_world(
        self, *, repo_name: str = "spike-ops/sunreeview-spike"
    ) -> StandardWorld:
        """Create the usual cast of the spike: OPS, LEARNER, the App, a foreign OAuth app, a private
        repository with seed files and an installation with contents write and metadata read."""
        owner = repo_name.partition("/")[0]
        ops = self.add_user(owner)
        learner = self.add_user("spike-learner")
        app = self.add_app("Iv23fakeclient00001", name="sunreeview spike", app_id=424242)
        foreign = self.add_app(
            "fake-gh-cli-client", name="gh cli", kind="oauth_app", expiring_tokens=False
        )
        repo = self.add_repo(
            repo_name,
            files={
                "roster.yml": "learners: {}\n",
                "course.json": '{"format_version":1}\n',
                "decks/spike/note-0001.json": '{"note":"spike"}\n',
            },
        )
        installation = self.add_installation(app, owner, [repo_name])
        self.world = StandardWorld(ops, learner, app, foreign, repo, installation)
        return self.world

    # ------------------------------------------------------------------ test controls

    def issue_user_token(
        self, login: str, app: FakeApp, *, expires_in: float | None = None
    ) -> UserTokenPair:
        """Issue a user token directly (as if the device flow was done)."""
        with self._lock:
            return self._new_user_token(login, app, expires_in)

    def issue_installation_token(
        self,
        installation: FakeInstallation,
        *,
        permissions: Mapping[str, str] | None = None,
        repositories: Iterable[str] | None = None,
        expires_in: float | None = None,
    ) -> str:
        """Issue an installation token directly. ``repositories`` are ``owner/name`` strings."""
        with self._lock:
            record = self._new_installation_token(
                installation,
                dict(permissions) if permissions else None,
                [r.lower() for r in repositories] if repositories else None,
                expires_in,
            )
            return record.token

    def approve_device(self, user_code: str, login: str) -> None:
        """Approve a pending device code, as the user would do in a browser."""
        with self._lock:
            device = self._device_by_user_code(user_code)
            device.status, device.login = "approved", login

    def deny_device(self, user_code: str) -> None:
        with self._lock:
            self._device_by_user_code(user_code).status = "denied"

    def set_auto_approve(self, login: str | None, *, after_polls: int = 1) -> None:
        """Approve every device code for ``login`` once it was polled ``after_polls`` times."""
        with self._lock:
            self._auto_approve = (login, after_polls) if login else None

    def pending_user_codes(self) -> list[str]:
        with self._lock:
            return [d.user_code for d in self._devices.values() if d.status == "pending"]

    def revoke_token(self, token: str) -> None:
        with self._lock:
            for table in (self._user_tokens, self._inst_tokens):
                if token in table:
                    table[token].revoked = True

    def expire_token(self, token: str) -> None:
        """Make a token expire right now (the clock is not moved)."""
        with self._lock:
            now = self._now()
            if token in self._user_tokens:
                self._user_tokens[token].expires_at = now - 1
            if token in self._inst_tokens:
                self._inst_tokens[token].expires_at = now - 1

    def configure_secondary(self, **changes: Any) -> SecondaryLimits:
        """Change the secondary limits, for example ``per_minute=5, weights={"blob": 2}``."""
        with self._lock:
            for name, value in changes.items():
                if name == "weights":
                    unknown = set(value) - set(_REQUEST_KINDS)
                    if unknown:
                        raise ValueError(f"unknown request kinds: {sorted(unknown)}")
                    self.secondary.weights.update(value)
                elif hasattr(self.secondary, name):
                    setattr(self.secondary, name, value)
                else:
                    raise TypeError(f"unknown secondary limit setting {name!r}")
            return self.secondary

    def reset_rate_limits(self) -> None:
        with self._lock:
            self._primary.clear()
            self._secondary_log.clear()
            self._secondary_locks.clear()

    def inject_failure(
        self,
        mode: str,
        *,
        path_prefix: str = "",
        method: str | None = None,
        times: int | None = None,
        status: int = 500,
        delay: float = 0.0,
    ) -> FailureRule:
        """Switch on a failure mode for requests whose path starts with ``path_prefix``.

        ``server_error`` answers ``status`` (default 500); ``slow`` waits ``delay`` real seconds
        and then answers normally; ``bad_json`` answers 200 with a truncated JSON body;
        ``disconnect`` closes the connection without an answer; ``token_expired`` answers 401
        ``Bad credentials`` to any request that carries a known token.
        """
        if mode not in _FAILURE_MODES:
            raise ValueError(f"unknown failure mode {mode!r}; use one of {_FAILURE_MODES}")
        rule = FailureRule(mode, path_prefix, method, times, status, delay)
        with self._lock:
            self._failures.append(rule)
        return rule

    def clear_failures(self) -> None:
        with self._lock:
            self._failures.clear()

    # ------------------------------------------------------------------ request log

    def requests_for(
        self,
        method: str | None = None,
        path: str | None = None,
        *,
        prefix: str | None = None,
    ) -> list[RequestRecord]:
        """Recorded requests filtered by method, exact path or path prefix."""
        with self._lock:
            records = list(self.requests)
        return [
            r
            for r in records
            if (method is None or r.method == method.upper())
            and (path is None or r.path == path)
            and (prefix is None or r.path.startswith(prefix))
        ]

    def request_summary(self) -> list[str]:
        """``"METHOD path status"`` lines, in arrival order."""
        with self._lock:
            return [f"{r.method} {r.path} {r.status}" for r in self.requests]

    def clear_requests(self) -> None:
        with self._lock:
            self.requests.clear()

    # ------------------------------------------------------------------ git object storage

    def _store_blob(self, repo: FakeRepo, data: bytes) -> str:
        sha = git_object_id("blob", data)
        repo.blobs[sha] = data
        return sha

    def _store_tree(self, repo: FakeRepo, flat: Mapping[str, tuple[str, str]]) -> str:
        direct: dict[str, tuple[str, str]] = {}
        subdirs: dict[str, dict[str, tuple[str, str]]] = {}
        for path, entry in flat.items():
            head, sep, rest = path.partition("/")
            if sep:
                subdirs.setdefault(head, {})[rest] = entry
            else:
                direct[head] = entry
        entries: list[tuple[str, str, str, str]] = []
        for name, (mode, sha) in direct.items():
            entries.append((mode, "blob", name, sha))
        for name, sub in subdirs.items():
            entries.append(("040000", "tree", name, self._store_tree(repo, sub)))
        sha = git_object_id("tree", _tree_entries_bytes(entries))
        repo.trees[sha] = dict(flat)
        repo.tree_entries[sha] = sorted(entries, key=lambda e: e[2])
        return sha

    def _store_commit(
        self,
        repo: FakeRepo,
        tree: str,
        parents: list[str],
        message: str,
        identity: Mapping[str, str],
        committer: Mapping[str, str] | None = None,
    ) -> _Commit:
        stamp = int(self._now())
        author = {**identity, "date": identity.get("date") or core.iso_utc(stamp)}
        committer_data = {**(committer or identity)}
        committer_data["date"] = committer_data.get("date") or core.iso_utc(stamp)
        raw = f"tree {tree}\n" + "".join(f"parent {p}\n" for p in parents)
        raw += f"author {author['name']} <{author['email']}> {stamp} +0000\n"
        raw += f"committer {committer_data['name']} <{committer_data['email']}> {stamp} +0000\n"
        raw += f"\n{message}"
        sha = git_object_id("commit", raw.encode())
        commit = _Commit(
            sha, tree, list(parents), message, author, committer_data, stamp, raw=raw.encode()
        )
        repo.commits[sha] = commit
        return commit

    @staticmethod
    def _ancestors(repo: FakeRepo, sha: str) -> list[str]:
        """Ancestors of ``sha`` including itself, nearest first."""
        seen: dict[str, None] = {}
        queue = deque([sha])
        while queue:
            current = queue.popleft()
            if current in seen or current not in repo.commits:
                continue
            seen[current] = None
            queue.extend(repo.commits[current].parents)
        return list(seen)

    def _merge_base(self, repo: FakeRepo, left: str, right: str) -> str | None:
        left_set = set(self._ancestors(repo, left))
        for candidate in self._ancestors(repo, right):
            if candidate in left_set:
                return candidate
        return None

    # ------------------------------------------------------------------ tokens

    def _new_user_token(
        self, login: str, app: FakeApp, expires_in: float | None = None
    ) -> UserTokenPair:
        now = self._now()
        prefix = _PREFIX_USER if app.kind == "github_app" else _PREFIX_OAUTH
        ttl = self.access_token_ttl if expires_in is None else expires_in
        token = _UserToken(
            token=self._token(prefix),
            login=login,
            client_id=app.client_id,
            expires_at=now + ttl if app.expiring_tokens else None,
            created_at=now,
        )
        if app.expiring_tokens:
            token.refresh_token = self._token(_PREFIX_REFRESH)
            self._refresh_records[token.refresh_token] = _RefreshRecord(
                token.refresh_token, token, now + self.refresh_token_ttl
            )
        self._user_tokens[token.token] = token
        return UserTokenPair(token.token, token.refresh_token, login, app.client_id)

    def _new_installation_token(
        self,
        installation: FakeInstallation,
        permissions: dict[str, str] | None,
        repositories: list[str] | None,
        expires_in: float | None = None,
    ) -> _InstallationToken:
        now = self._now()
        ttl = self.installation_token_ttl if expires_in is None else expires_in
        record = _InstallationToken(
            token=self._token(_PREFIX_INSTALLATION),
            installation_id=installation.id,
            permissions=dict(permissions or installation.permissions),
            repositories=list(repositories or installation.repositories),
            expires_at=now + ttl,
        )
        self._inst_tokens[record.token] = record
        return record

    def _device_by_user_code(self, user_code: str) -> _Device:
        for device in self._devices.values():
            if device.user_code == user_code:
                return device
        raise KeyError(f"unknown user code {user_code!r}")

    # ------------------------------------------------------------------ dispatch

    def _handle(self, request: _Request) -> tuple[Any, RequestRecord]:
        """Answer one request. Returns ``(_Response | _DROP, record)``."""
        with self._lock:
            self._seq += 1
            auth = self._authenticate(request)
            record = RequestRecord(
                seq=self._seq,
                time=self._now(),
                method=request.method,
                path=request.path,
                query=core.redact(request.query),
                headers=core.redact_headers(request.headers),
                body=self._loggable_body(request),
                auth=self._auth_summary(auth),
                token=auth.token,
                raw_body=request.body,
            )
            self.requests.append(record)
            rule = self._match_failure(request)
            if rule is not None:
                rule.hits += 1
                record.failure = rule.mode
            elif auth.forced:
                record.failure = "token_expired"
        if rule is not None and rule.mode == "slow" and rule.delay > 0:
            time.sleep(rule.delay)
        response = self._dispatch_locked(request, auth, record, rule)
        return response, record

    def _dispatch_locked(
        self, request: _Request, auth: _Auth, record: RequestRecord, rule: FailureRule | None
    ) -> Any:
        with self._lock:
            if rule is not None and rule.mode == "disconnect":
                record.status = 0
                return _DROP
            route, groups = self._find_route(request)
            try:
                response = self._decide(request, auth, record, rule, route, groups)
            except _BadRequest as exc:
                response = _message(400, str(exc))
            record.status = response.status
            if route is not None and route.api:
                self._add_rate_headers(response, auth)
            if auth.kind == "user" and auth.user_token is not None and route and route.api:
                response.headers.setdefault("x-oauth-client-id", auth.user_token.client_id)
            response.headers.setdefault("x-github-request-id", f"FAKE:{record.seq:08X}")
            record.response_headers = core.redact_headers(
                {
                    **response.headers,
                    **(
                        {"location": core.sanitize_url(response.headers["Location"])}
                        if "Location" in response.headers
                        else {}
                    ),
                }
            )
            return response

    def _decide(
        self,
        request: _Request,
        auth: _Auth,
        record: RequestRecord,
        rule: FailureRule | None,
        route: _Route | None,
        groups: dict[str, str],
    ) -> _Response:
        if rule is not None and rule.mode == "server_error":
            return _message(rule.status, "Server Error")
        if rule is not None and rule.mode == "bad_json":
            return _Response(200, b'{"broken": [1, 2', content_type="application/json")
        if route is None:
            return _message(404, "Not Found")
        if route.api and auth.kind in ("invalid", "expired"):
            return _message(401, "Bad credentials")
        if route.api:
            limited = self._check_primary(auth)
            if limited is not None:
                record.rate_limited = "primary"
                return limited
        kind = route.kind(request) if callable(route.kind) else route.kind
        if kind is not None and (route.api or kind == "push"):
            record.kind = kind
            weight = float(self.secondary.weights.get(kind, 0))
            record.weight = weight
            retry = self._secondary_retry(auth, weight)
            if retry is not None:
                record.rate_limited = "secondary"
                return self._secondary_response(retry)
        return route.func(self, request, auth, record, **groups)

    def _find_route(self, request: _Request) -> tuple[_Route | None, dict[str, str]]:
        path = urllib.parse.unquote(request.path)
        method = "GET" if request.method == "HEAD" else request.method
        for route in _ROUTES:
            if route.method == method:
                match = route.pattern.match(path)
                if match:
                    return route, {k: v for k, v in match.groupdict().items() if v is not None}
        return None, {}

    def _match_failure(self, request: _Request) -> FailureRule | None:
        for rule in self._failures:
            if rule.mode != "token_expired" and rule.matches(request.method, request.path):
                return rule
        return None

    @staticmethod
    def _loggable_body(request: _Request) -> Any:
        if not request.body:
            return None
        kind = request.headers.get("content-type", "").lower()
        try:
            if "json" in kind:
                return core.redact(json.loads(request.body))
            if "x-www-form-urlencoded" in kind:
                return core.redact(dict(urllib.parse.parse_qsl(request.body.decode("utf-8"))))
        except ValueError:
            pass
        return f"<{len(request.body)} bytes>"

    # ------------------------------------------------------------------ authentication

    def _authenticate(self, request: _Request) -> _Auth:
        header = request.headers.get("authorization", "")
        if not header:
            return _Auth()
        scheme, _, value = header.partition(" ")
        scheme, value = scheme.lower(), value.strip()
        token: str | None
        if scheme == "basic":
            try:
                user, _, password = base64.b64decode(value, validate=True).decode().partition(":")
            except (binascii.Error, UnicodeDecodeError, ValueError):
                return _Auth("invalid")
            if request.path.startswith("/applications/"):
                return _Auth("client_basic", basic=(user, password))
            token = password
        elif scheme in ("bearer", "token") and value:
            token = value
        else:
            return _Auth("invalid")
        now = self._now()
        force_expired = False
        known = token in self._user_tokens or token in self._inst_tokens
        if known:
            for rule in self._failures:
                if rule.mode == "token_expired" and rule.matches(request.method, request.path):
                    rule.hits += 1
                    force_expired = True
                    break
        user_token = self._user_tokens.get(token)
        if user_token is not None:
            expired = user_token.expires_at is not None and now >= user_token.expires_at
            if user_token.revoked:
                return _Auth("invalid", token)
            if expired or force_expired:
                return _Auth("expired", token, user_token=user_token, forced=force_expired)
            return _Auth("user", token, user_token=user_token)
        inst_token = self._inst_tokens.get(token)
        if inst_token is not None:
            if inst_token.revoked:
                return _Auth("invalid", token)
            if now >= inst_token.expires_at or force_expired:
                return _Auth("expired", token, inst_token=inst_token, forced=force_expired)
            return _Auth("installation", token, inst_token=inst_token)
        if token.startswith("eyJ") and token.count(".") == 2:
            return _Auth("jwt", token)
        return _Auth("invalid", token)

    def _auth_summary(self, auth: _Auth) -> dict[str, Any]:
        summary: dict[str, Any] = {"kind": auth.kind}
        if auth.token:
            summary["token"] = core.mask_token(auth.token)
        if auth.user_token is not None:
            summary["login"] = auth.user_token.login
            summary["client_id"] = auth.user_token.client_id
        if auth.inst_token is not None:
            summary["installation_id"] = auth.inst_token.installation_id
        if auth.basic is not None:
            summary["basic_user"] = auth.basic[0]
        return summary

    def _user_of(self, auth: _Auth) -> FakeUser | None:
        if auth.user_token is None:
            return None
        return self._users.get(auth.user_token.login.lower())

    # ------------------------------------------------------------------ rate limits

    def _primary_key(self, auth: _Auth) -> tuple[str, int]:
        if auth.token and auth.usable:
            return auth.token, self.primary_limit
        if auth.kind == "client_basic" and auth.basic:
            return f"client:{auth.basic[0]}", self.primary_limit
        return "anonymous", self.anonymous_limit

    def _primary_state(self, auth: _Auth) -> tuple[int, int, int]:
        """Return ``(limit, used, reset)`` for the auth, resetting an expired window."""
        key, limit = self._primary_key(auth)
        now = self._now()
        window = self._primary.get(key)
        if window is None or now >= window[0] + 3600:
            window = self._primary[key] = [now, 0]
        return limit, int(window[1]), int(window[0] + 3600)

    def _check_primary(self, auth: _Auth) -> _Response | None:
        limit, used, _reset = self._primary_state(auth)
        if used >= limit:
            response = _message(403, "API rate limit exceeded. Please wait before trying again.")
            return response
        self._primary[self._primary_key(auth)[0]][1] += 1
        return None

    def _add_rate_headers(self, response: _Response, auth: _Auth) -> None:
        limit, used, reset = self._primary_state(auth)
        response.headers.update(
            {
                "x-ratelimit-limit": str(limit),
                "x-ratelimit-remaining": str(max(limit - used, 0)),
                "x-ratelimit-used": str(used),
                "x-ratelimit-reset": str(reset),
                "x-ratelimit-resource": "core",
            }
        )

    def _secondary_key(self, auth: _Auth) -> str:
        scope = self.secondary.scope
        if scope == "token" or auth.token is None:
            return f"token:{auth.token}"
        if auth.inst_token is not None:
            installation = self._installations[auth.inst_token.installation_id]
            return f"app:{installation.client_id}" if scope == "app" else f"inst:{installation.id}"
        if auth.user_token is not None:
            if scope == "app":
                return f"app:{auth.user_token.client_id}"
            return f"user:{auth.user_token.login}:{auth.user_token.client_id}"
        return f"token:{auth.token}"

    def _secondary_retry(self, auth: _Auth, weight: float) -> int | None:
        """Return Retry-After seconds when this request would exceed a limit, else count it."""
        if weight <= 0 or not auth.usable:
            return None
        now = self._now()
        key = self._secondary_key(auth)
        entries = self._secondary_log.setdefault(key, deque())
        locked_until = self._secondary_locks.get(key)
        if locked_until is not None:
            if now < locked_until:
                return max(math.ceil(locked_until - now), 1)
            del self._secondary_locks[key]
            entries.clear()
        while entries and entries[0][0] <= now - 3600:
            entries.popleft()
        retry = 0
        for window, limit in ((60, self.secondary.per_minute), (3600, self.secondary.per_hour)):
            if limit is None:
                continue
            inside = [(t, w) for t, w in entries if t > now - window]
            total = sum(w for _t, w in inside)
            if total + weight <= limit:
                continue
            need, freed = total + weight - limit, 0.0
            wait = window
            for stamp, amount in inside:
                freed += amount
                if freed >= need:
                    wait = math.ceil(stamp + window - now)
                    break
            retry = max(retry, wait)
        if retry:
            if self.secondary.lockout_seconds:
                retry = max(retry, math.ceil(self.secondary.lockout_seconds))
                self._secondary_locks[key] = now + retry
            return max(retry, 1)
        entries.append((now, weight))
        return None

    def _secondary_response(self, retry_after: int) -> _Response:
        status = self.secondary.status
        response = _message(
            status,
            "You have exceeded a secondary rate limit. Please wait a few minutes before you try "
            "again.",
        )
        response.body["documentation_url"] = _SECONDARY_DOC_URL
        response.headers["retry-after"] = str(retry_after)
        return response

    # ------------------------------------------------------------------ permissions

    def _repo_permissions(self, auth: _Auth, repo: FakeRepo) -> dict[str, str] | None:
        """Permissions of the caller on ``repo`` or ``None`` when the repo is invisible (404)."""
        public = {"contents": "read", "metadata": "read"} if not repo.private else None
        if auth.kind == "installation" and auth.inst_token is not None:
            if repo.key in auth.inst_token.repositories:
                return {"metadata": "read", **auth.inst_token.permissions}
            return public
        if auth.kind == "user" and auth.user_token is not None:
            level = self._user_level(auth.user_token.login, repo)
            app = self._apps.get(auth.user_token.client_id)
            if level is None or app is None:
                return public
            if app.kind == "oauth_app":
                return {"contents": level, "metadata": "read"}
            for installation in self._installations.values():
                if (
                    installation.client_id == app.client_id
                    and repo.key in installation.repositories
                ):
                    granted = installation.permissions.get("contents")
                    effective = min(level, granted, key=lambda lv: _LEVELS[lv]) if granted else None
                    perms = {"metadata": "read"}
                    if effective:
                        perms["contents"] = effective
                    return perms
            return public
        return public

    def _user_level(self, login: str, repo: FakeRepo) -> str | None:
        if repo.owner.lower() == login.lower():
            return "admin"
        return self._grants.get((login.lower(), repo.key))

    def _open_repo(
        self, auth: _Auth, owner: str, name: str, need: str | None
    ) -> tuple[FakeRepo | None, _Response | None]:
        repo = self._repos.get(f"{owner}/{name}".lower())
        perms = self._repo_permissions(auth, repo) if repo is not None else None
        if repo is None or perms is None:
            return None, _message(404, "Not Found")
        if need is not None and _LEVELS.get(perms.get("contents", ""), 0) < _LEVELS[need]:
            # ASSUMPTION: a visible repo with too little permission answers 403 like other
            # "Resource not accessible by integration" cases.
            return None, _message(403, "Resource not accessible by integration")
        return repo, None

    # ------------------------------------------------------------------ output helpers

    def _user_json(self, user: FakeUser) -> dict[str, Any]:
        return {
            "login": user.login,
            "id": user.id,
            "node_id": f"U_{user.id:08d}",
            "type": user.type,
            "site_admin": False,
            "url": f"{self._api}/users/{user.login}",
        }

    @property
    def _api(self) -> str:
        return self.base_url

    def _commit_json(self, repo: FakeRepo, commit: _Commit) -> dict[str, Any]:
        base = f"{self._api}/repos/{repo.full_name}"
        return {
            "sha": commit.sha,
            "node_id": f"C_{commit.sha[:12]}",
            "url": f"{base}/git/commits/{commit.sha}",
            "author": commit.author,
            "committer": commit.committer,
            "tree": {"sha": commit.tree, "url": f"{base}/git/trees/{commit.tree}"},
            "message": commit.message,
            "parents": [{"sha": p, "url": f"{base}/git/commits/{p}"} for p in commit.parents],
            "verification": {"verified": False, "reason": "unsigned"},
        }

    def _identity(self, auth: _Auth) -> dict[str, str]:
        if auth.inst_token is not None:
            installation = self._installations[auth.inst_token.installation_id]
            app = self._apps[installation.client_id]
            return {
                "name": f"{app.slug}[bot]",
                "email": f"{app.app_id}+{app.slug}[bot]@users.noreply.github.com",
            }
        user = self._user_of(auth)
        if user is not None:
            return {"name": user.login, "email": f"{user.id}+{user.login}@users.noreply.github.com"}
        return {"name": "unknown", "email": "unknown@example.invalid"}

    def _resolve_commitish(self, repo: FakeRepo, ref: str) -> str | None:
        if ref.startswith("refs/") and ref in repo.refs:
            return repo.refs[ref]
        for prefix in ("refs/heads/", "refs/tags/"):
            if prefix + ref in repo.refs:
                return repo.refs[prefix + ref]
        if ref in repo.commits:
            return ref
        return None

    def _oauth_reply(self, request: _Request, body: dict[str, Any]) -> _Response:
        """OAuth answers are 200 JSON when ``Accept`` asks for JSON, else form encoded."""
        if "json" in request.headers.get("accept", "").lower():
            return _Response(200, body)
        text = urllib.parse.urlencode({k: str(v) for k, v in body.items()})
        return _Response(
            200, text.encode(), content_type="application/x-www-form-urlencoded; charset=utf-8"
        )

    @staticmethod
    def _oauth_error(error: str, description: str, **extra: Any) -> dict[str, Any]:
        return {
            "error": error,
            "error_description": description,
            "error_uri": f"https://docs.github.com/apps/oauth-apps#{error}",
            **extra,
        }

    # ------------------------------------------------------------------ routes: device flow

    @_route("POST", r"/login/device/code", kind=None, api=False)
    def _device_code(self, request: _Request, auth: _Auth, record: RequestRecord) -> _Response:
        data = request.payload()
        app = self._apps.get(str(data.get("client_id", "")))
        if app is None:
            return self._oauth_reply(
                request,
                self._oauth_error(
                    "incorrect_client_credentials",
                    "The client_id and/or client_secret passed are incorrect.",
                ),
            )
        if not app.device_flow:
            return self._oauth_reply(
                request,
                self._oauth_error("device_flow_disabled", "Device flow must be explicitly enabled"),
            )
        device = _Device(
            device_code=self._hex(40),
            user_code=f"{self._hex(4).upper()}-{self._hex(4).upper()}",
            client_id=app.client_id,
            expires_at=self._now() + self.device_code_ttl,
            interval=self.device_interval,
        )
        if self._auto_approve is not None:
            device.auto_login, device.auto_after = self._auto_approve
        self._devices[device.device_code] = device
        return self._oauth_reply(
            request,
            {
                "device_code": device.device_code,
                "user_code": device.user_code,
                "verification_uri": f"{self._api}/login/device",
                "expires_in": self.device_code_ttl,
                "interval": device.interval,
            },
        )

    @_route("GET", r"/login/device", kind=None, api=False)
    def _device_page(self, request: _Request, auth: _Auth, record: RequestRecord) -> _Response:
        return _Response(200, b"fake device verification page\n", content_type="text/plain")

    @_route("POST", r"/login/oauth/access_token", kind=None, api=False)
    def _access_token(self, request: _Request, auth: _Auth, record: RequestRecord) -> _Response:
        data = request.payload()
        app = self._apps.get(str(data.get("client_id", "")))
        bad_client = self._oauth_error(
            "incorrect_client_credentials",
            "The client_id and/or client_secret passed are incorrect.",
        )
        if app is None:
            return self._oauth_reply(request, bad_client)
        secret = data.get("client_secret")
        if secret is not None and secret != app.client_secret:
            return self._oauth_reply(request, bad_client)
        grant = data.get("grant_type")
        if grant == "urn:ietf:params:oauth:grant-type:device_code":
            return self._oauth_reply(request, self._poll_device(app, data))
        if grant == "refresh_token":
            if app.require_secret_for_refresh and secret is None:
                return self._oauth_reply(request, bad_client)
            return self._oauth_reply(
                request, self._refresh(app, str(data.get("refresh_token", "")))
            )
        return self._oauth_reply(
            request,
            self._oauth_error("unsupported_grant_type", "The grant type is not supported."),
        )

    def _token_body(self, pair: UserTokenPair, app: FakeApp) -> dict[str, Any]:
        body: dict[str, Any] = {"access_token": pair.access_token}
        if pair.refresh_token is not None:
            body["expires_in"] = self.access_token_ttl
            body["refresh_token"] = pair.refresh_token
            body["refresh_token_expires_in"] = self.refresh_token_ttl
        body["token_type"] = "bearer"
        body["scope"] = ""
        return body

    def _poll_device(self, app: FakeApp, data: Mapping[str, Any]) -> dict[str, Any]:
        device = self._devices.get(str(data.get("device_code", "")))
        if device is None or device.client_id != app.client_id or device.status == "used":
            return self._oauth_error("bad_verification_code", "The device code is not valid.")
        now = self._now()
        if now >= device.expires_at:
            return self._oauth_error(
                "expired_token",
                "The device_code has expired, and the device authorization request is void.",
            )
        if (
            self.enforce_poll_interval
            and device.last_poll is not None
            and now - device.last_poll < device.interval
        ):
            device.last_poll = now
            device.interval += 5
            return self._oauth_error(
                "slow_down",
                "Too many requests have been made in the same timeframe.",
                interval=device.interval,
            )
        device.last_poll = now
        device.polls += 1
        if device.status == "pending" and device.auto_login and device.polls > device.auto_after:
            device.status, device.login = "approved", device.auto_login
        if device.status == "denied":
            return self._oauth_error("access_denied", "The user denied the authorization.")
        if device.status == "pending":
            return self._oauth_error(
                "authorization_pending", "The authorization request is still pending."
            )
        device.status = "used"
        pair = self._new_user_token(device.login, app)
        return self._token_body(pair, app)

    def _refresh(self, app: FakeApp, refresh_token: str) -> dict[str, Any]:
        bad = self._oauth_error(
            "bad_refresh_token", "The refresh token passed is incorrect or expired."
        )
        record = self._refresh_records.get(refresh_token)
        if (
            record is None
            or record.user_token.client_id != app.client_id
            or record.status != "current"
            or self._now() >= record.expires_at
        ):
            return bad
        if self.refresh_gate_parties <= 1:
            return self._rotate(record, app)
        group = self._refresh_groups.setdefault(refresh_token, _RefreshGroup())
        index = group.arrived
        group.arrived += 1
        if group.arrived >= self.refresh_gate_parties:
            self._resolve_group(refresh_token, group, record, app)
        else:
            deadline = time.monotonic() + self.refresh_gate_timeout
            while not group.done:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._resolve_group(refresh_token, group, record, app)
                    break
                self._cond.wait(remaining)
        return group.outcomes[index]

    def _resolve_group(
        self, refresh_token: str, group: _RefreshGroup, record: _RefreshRecord, app: FakeApp
    ) -> None:
        bad = self._oauth_error(
            "bad_refresh_token", "The refresh token passed is incorrect or expired."
        )
        count = group.arrived
        if self.refresh_race == "both_fail":
            record.status = "burned"
            group.outcomes = [bad] * count
        elif self.refresh_race == "both_succeed":
            # ASSUMPTION: overlapping refreshes with one token get the same new pair.
            group.outcomes = [self._rotate(record, app)] * count
        else:
            group.outcomes = [self._rotate(record, app)] + [bad] * (count - 1)
        group.done = True
        self._refresh_groups.pop(refresh_token, None)
        self._cond.notify_all()

    def _rotate(self, record: _RefreshRecord, app: FakeApp) -> dict[str, Any]:
        record.status = "rotated"
        if self.revoke_old_access_on_refresh:
            record.user_token.revoked = True
        pair = self._new_user_token(record.user_token.login, app)
        return self._token_body(pair, app)

    # ------------------------------------------------------------------ routes: user, repo

    @_route("GET", r"/user")
    def _get_user(self, request: _Request, auth: _Auth, record: RequestRecord) -> _Response:
        if auth.kind == "none":
            return _message(401, "Requires authentication")
        if auth.kind != "user":
            return _message(403, "Resource not accessible by integration")
        user = self._user_of(auth)
        if user is None:
            return _message(404, "Not Found")
        response = _Response(200, self._user_json(user))
        if (
            auth.user_token is not None
            and self._apps[auth.user_token.client_id].kind == "oauth_app"
        ):
            response.headers["x-oauth-scopes"] = ""
            response.headers["x-accepted-oauth-scopes"] = ""
        return response

    @_route("GET", r"/rate_limit")
    def _rate_limit(self, request: _Request, auth: _Auth, record: RequestRecord) -> _Response:
        limit, used, reset = self._primary_state(auth)
        core_block = {
            "limit": limit,
            "used": used,
            "remaining": max(limit - used, 0),
            "reset": reset,
        }
        return _Response(200, {"resources": {"core": core_block}, "rate": core_block})

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)")
    def _get_repo(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, None)
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        user = self._users.get(repo.owner.lower())
        body: dict[str, Any] = {
            "id": repo.id,
            "name": repo.name,
            "full_name": repo.full_name,
            "private": repo.private,
            "owner": self._user_json(user) if user else {"login": repo.owner},
            "default_branch": repo.default_branch,
        }
        if auth.user_token is not None:
            level = self._user_level(auth.user_token.login, repo)
            body["permissions"] = {
                "admin": level == "admin",
                "push": level in ("write", "admin"),
                "pull": level is not None,
            }
        return _Response(200, body)

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/branches")
    def _branches(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "read")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        base = f"{self._api}/repos/{repo.full_name}"
        listing = [
            {
                "name": ref.removeprefix("refs/heads/"),
                "commit": {"sha": sha, "url": f"{base}/commits/{sha}"},
                "protected": False,
            }
            for ref, sha in sorted(repo.refs.items())
            if ref.startswith("refs/heads/")
        ]
        return _Response(200, listing)

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/commits/(?P<ref>.+)")
    def _commit_by_ref(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str, ref: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "read")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        sha = self._resolve_commitish(repo, ref)
        if sha is None:
            return _message(422, f"No commit found for SHA: {ref}")
        commit = repo.commits[sha]
        return _Response(
            200,
            {
                "sha": sha,
                "commit": {
                    "author": commit.author,
                    "committer": commit.committer,
                    "message": commit.message,
                    "tree": {"sha": commit.tree},
                },
                "parents": [{"sha": p} for p in commit.parents],
            },
        )

    # ------------------------------------------------------------------ routes: applications

    @_route("POST", r"/applications/(?P<client_id>[^/]+)/token")
    def _check_token(
        self, request: _Request, auth: _Auth, record: RequestRecord, client_id: str
    ) -> _Response:
        problem = self._client_auth_problem(auth, client_id)
        if problem is not None:
            return problem
        data = request.json_body(default={})
        token = data.get("access_token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            return _message(422, "Validation Failed", errors=[{"field": "access_token"}])
        found = self._user_tokens.get(token)
        now = self._now()
        if (
            found is None
            or found.client_id != client_id
            or found.revoked
            or (found.expires_at is not None and now >= found.expires_at)
        ):
            return _message(404, "Not Found")
        app = self._apps[client_id]
        user = self._users.get(found.login.lower())
        return _Response(
            200,
            {
                "id": self._stable_id(token),
                "url": f"{self._api}/authorizations/{self._stable_id(token)}",
                "scopes": [],
                "token": found.token,
                "token_last_eight": found.token[-8:],
                "hashed_token": hashlib.sha256(found.token.encode()).hexdigest(),
                "app": {"client_id": app.client_id, "name": app.name, "url": self._api},
                "note": None,
                "created_at": core.iso_utc(found.created_at),
                "updated_at": core.iso_utc(found.created_at),
                "expires_at": core.iso_utc(found.expires_at) if found.expires_at else None,
                "user": self._user_json(user) if user else {"login": found.login},
            },
        )

    @staticmethod
    def _stable_id(token: str) -> int:
        return int(hashlib.sha256(token.encode()).hexdigest()[:8], 16)

    @_route("DELETE", r"/applications/(?P<client_id>[^/]+)/token")
    def _revoke_token(
        self, request: _Request, auth: _Auth, record: RequestRecord, client_id: str
    ) -> _Response:
        problem = self._client_auth_problem(auth, client_id)
        if problem is not None:
            return problem
        data = request.json_body(default={})
        found = (
            self._user_tokens.get(data.get("access_token", "")) if isinstance(data, dict) else None
        )
        if found is None or found.client_id != client_id or found.revoked:
            return _message(404, "Not Found")
        found.revoked = True
        return _Response(204)

    def _client_auth_problem(self, auth: _Auth, client_id: str) -> _Response | None:
        if auth.kind != "client_basic" or auth.basic is None:
            response = _message(401, "Requires authentication")
            response.headers["www-authenticate"] = 'Basic realm="GitHub"'
            return response
        app = self._apps.get(client_id)
        if app is None:
            return _message(404, "Not Found")
        user, password = auth.basic
        if user != client_id or not hmac.compare_digest(password, app.client_secret):
            return _message(401, "Bad credentials")
        return None

    # ------------------------------------------------------------------ routes: App JWT

    def _verify_jwt(self, auth: _Auth, now: float) -> _Response | None:
        """Check the App JWT. On success ``auth.jwt_app`` is set."""
        undecodable = _message(401, "A JSON web token could not be decoded")
        if auth.kind != "jwt" or auth.token is None:
            return undecodable
        header_text, payload_text, signature_text = auth.token.split(".")
        try:
            header = json.loads(_b64url_decode(header_text))
            payload = json.loads(_b64url_decode(payload_text))
            signature = _b64url_decode(signature_text)
        except (ValueError, binascii.Error):
            return undecodable
        if not isinstance(header, dict) or not isinstance(payload, dict):
            return undecodable
        if header.get("alg") != "RS256":
            return undecodable
        issuer = str(payload.get("iss", ""))
        app = self._apps.get(issuer) or next(
            (a for a in self._apps.values() if str(a.app_id) == issuer and a.kind == "github_app"),
            None,
        )
        if app is None or app.kind != "github_app":
            # ASSUMPTION: the exact text for an unknown issuer is not documented.
            return _message(401, "Issuer claim ('iss') does not match any GitHub App")
        iat, exp = payload.get("iat"), payload.get("exp")
        numeric = (int, float)
        if isinstance(iat, bool) or not isinstance(iat, numeric) or iat > now + 60:
            return _message(
                401,
                "'Issued at' claim ('iat') must be an Integer representing the time that the "
                "assertion was issued",
            )
        if isinstance(exp, bool) or not isinstance(exp, numeric) or exp <= now:
            return _message(
                401,
                "'Expiration time' claim ('exp') must be a numeric value representing the future "
                "time at which the assertion expires",
            )
        if exp - now > 600:
            return _message(401, "'Expiration time' claim ('exp') is too far in the future")
        if app._key is not None:
            auth.signature_checked = True
            if not rs256_verify(app._key, f"{header_text}.{payload_text}".encode(), signature):
                return undecodable
        auth.jwt_app = app
        return None

    @_route("GET", r"/app")
    def _get_app(self, request: _Request, auth: _Auth, record: RequestRecord) -> _Response:
        problem = self._verify_jwt(auth, self._now())
        if problem is not None:
            return problem
        app = auth.jwt_app
        assert app is not None
        return _Response(
            200,
            {"id": app.app_id, "slug": app.slug, "client_id": app.client_id, "name": app.name},
        )

    @_route("POST", r"/app/installations/(?P<installation_id>\d+)/access_tokens")
    def _mint_installation_token(
        self, request: _Request, auth: _Auth, record: RequestRecord, installation_id: str
    ) -> _Response:
        problem = self._verify_jwt(auth, self._now())
        if problem is not None:
            return problem
        installation = self._installations.get(int(installation_id))
        if (
            installation is None
            or auth.jwt_app is None
            or installation.client_id != auth.jwt_app.client_id
        ):
            return _message(404, "Not Found")
        data = request.json_body(default={})
        if not isinstance(data, dict):
            return _message(422, "Invalid request.")
        wanted = data.get("permissions")
        permissions: dict[str, str] | None = None
        if wanted is not None:
            if not isinstance(wanted, dict):
                return _message(422, "Invalid request.")
            for name, level in wanted.items():
                granted = installation.permissions.get(name)
                if granted is None or _LEVELS.get(level, 99) > _LEVELS[granted]:
                    return _message(
                        422, "The permissions requested are not granted to this installation."
                    )
            permissions = {str(k): str(v) for k, v in wanted.items()}
        repositories: list[str] | None = None
        if data.get("repositories") is not None:
            names = data["repositories"]
            repositories = [f"{installation.account}/{n}".lower() for n in names]
            if not all(r in installation.repositories for r in repositories):
                return _message(
                    422,
                    "There is at least one repository that does not exist or is not accessible "
                    "to the parent installation.",
                )
        token = self._new_installation_token(installation, permissions, repositories)
        body: dict[str, Any] = {
            "token": token.token,
            "expires_at": core.iso_utc(token.expires_at),
            "permissions": token.permissions,
            "repository_selection": installation.repository_selection,
        }
        if repositories is not None:
            body["repositories"] = [
                {"name": r.partition("/")[2], "full_name": r, "private": True} for r in repositories
            ]
        return _Response(201, body)

    @_route("DELETE", r"/installation/token")
    def _revoke_installation_token(
        self, request: _Request, auth: _Auth, record: RequestRecord
    ) -> _Response:
        if auth.kind != "installation" or auth.inst_token is None:
            return _message(401, "Bad credentials")
        auth.inst_token.revoked = True
        return _Response(204)

    # ------------------------------------------------------------------ routes: archives

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/tarball(?:/(?P<ref>.+))?")
    def _tarball(
        self,
        request: _Request,
        auth: _Auth,
        record: RequestRecord,
        owner: str,
        name: str,
        ref: str | None = None,
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "read")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        ref = ref or repo.default_branch
        sha = self._resolve_commitish(repo, ref)
        if sha is None:
            return _message(404, "Not Found")
        grant = self._token("", 24)
        self._codeload[grant] = (repo.key, sha, self._now() + self.codeload_ttl)
        full_ref = ref if ref.startswith("refs/") or sha == ref else f"refs/heads/{ref}"
        location = (
            f"http://{self.codeload_host}:{self.port}/codeload/{repo.full_name}"
            f"/legacy.tar.gz/{full_ref}?token={grant}"
        )
        return _Response(302, b"", {"Location": location})

    @_route(
        "GET",
        r"/codeload/(?P<owner>[^/]+)/(?P<name>[^/]+)/legacy\.tar\.gz/(?P<ref>.+)",
        kind=None,
        api=False,
    )
    def _codeload_download(
        self,
        request: _Request,
        auth: _Auth,
        record: RequestRecord,
        owner: str,
        name: str,
        ref: str,
    ) -> _Response:
        grant = self._codeload.get(request.query.get("token", ""))
        repo = self._repos.get(f"{owner}/{name}".lower())
        if grant is None or repo is None or grant[0] != repo.key or self._now() >= grant[2]:
            return _message(404, "Not Found")
        sha = grant[1]
        cached = self._tar_cache.get((repo.key, sha))
        if cached is None:
            cached = self._tar_cache[(repo.key, sha)] = self._build_tarball(repo, sha)
        return _Response(
            200,
            cached,
            {"Content-Disposition": f"attachment; filename={owner}-{name}-{sha[:7]}.tar.gz"},
            content_type="application/x-gzip",
        )

    def _build_tarball(self, repo: FakeRepo, sha: str) -> bytes:
        """Deterministic tar.gz: top directory ``owner-repo-<sha7>``, no ``.git``."""
        commit = repo.commits[sha]
        top = f"{repo.owner}-{repo.name}-{sha[:7]}"
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
            archive.pax_headers = {"comment": sha}
            directories = {top}
            files = repo.trees[commit.tree]
            for path in files:
                parts = path.split("/")[:-1]
                for depth in range(1, len(parts) + 1):
                    directories.add(f"{top}/{'/'.join(parts[:depth])}")
            for directory in sorted(directories):
                info = tarfile.TarInfo(directory)
                info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, commit.time
                archive.addfile(info)
            for path in sorted(files):
                mode, blob = files[path]
                data = repo.blobs[blob]
                info = tarfile.TarInfo(f"{top}/{path}")
                info.size, info.mtime = len(data), commit.time
                info.mode = 0o755 if mode == "100755" else 0o644
                archive.addfile(info, io.BytesIO(data))
        out = io.BytesIO()
        with gzip.GzipFile(
            fileobj=out, mode="wb", mtime=0, compresslevel=self.tarball_compresslevel
        ) as handle:
            handle.write(raw.getvalue())
        return out.getvalue()

    # ------------------------------------------------------------------ routes: git data api

    @_route("POST", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/blobs", kind="blob")
    def _create_blob(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = request.json_body(default={})
        content = data.get("content") if isinstance(data, dict) else None
        encoding = data.get("encoding", "utf-8") if isinstance(data, dict) else "utf-8"
        if not isinstance(content, str):
            return _message(422, "Validation Failed", errors=[{"field": "content"}])
        try:
            if encoding == "base64":
                payload = base64.b64decode(content, validate=True)
            elif encoding == "utf-8":
                payload = content.encode()
            else:
                return _message(422, "Validation Failed", errors=[{"field": "encoding"}])
        except (binascii.Error, ValueError):
            return _message(422, "Validation Failed", errors=[{"field": "content"}])
        sha = self._store_blob(repo, payload)
        return _Response(
            201, {"sha": sha, "url": f"{self._api}/repos/{repo.full_name}/git/blobs/{sha}"}
        )

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/blobs/(?P<sha>[0-9a-f]{40})")
    def _get_blob(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str, sha: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "read")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = repo.blobs.get(sha)
        if data is None:
            return _message(404, "Not Found")
        return _Response(
            200,
            {
                "sha": sha,
                "size": len(data),
                "encoding": "base64",
                "content": base64.b64encode(data).decode("ascii"),
            },
        )

    @_route("POST", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/trees", kind="tree")
    def _create_tree(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = request.json_body(default={})
        items = data.get("tree") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return _message(422, "Validation Failed", errors=[{"field": "tree"}])
        base = data.get("base_tree")
        if base is not None and base not in repo.trees:
            # ASSUMPTION: GitHub answers 404 for an unknown base_tree; the text is a guess.
            return _message(404, "Not Found")
        flat: dict[str, tuple[str, str]] = dict(repo.trees[base]) if base else {}
        for item in items:
            problem = self._apply_tree_item(repo, flat, item)
            if problem is not None:
                return problem
        sha = self._store_tree(repo, flat)
        listing = [
            {
                "path": n,
                "mode": m,
                "type": t,
                "sha": s,
                **({"size": len(repo.blobs[s])} if t == "blob" else {}),
            }
            for m, t, n, s in repo.tree_entries[sha]
        ]
        return _Response(
            201,
            {
                "sha": sha,
                "url": f"{self._api}/repos/{repo.full_name}/git/trees/{sha}",
                "tree": listing,
                "truncated": False,
            },
        )

    def _apply_tree_item(
        self, repo: FakeRepo, flat: dict[str, tuple[str, str]], item: Any
    ) -> _Response | None:
        invalid = _message(422, "Validation Failed", errors=[{"field": "tree"}])
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            return invalid
        path = item["path"]
        parts = path.split("/")
        if not path or any(p in ("", ".", "..", ".git") for p in parts):
            return invalid
        mode = item.get("mode", "100644")
        kind = item.get("type", "tree" if mode == "040000" else "blob")
        if "sha" in item and item["sha"] is None:
            for existing in [p for p in flat if p == path or p.startswith(path + "/")]:
                del flat[existing]
            return None
        if kind == "tree":
            sub = repo.trees.get(item.get("sha", ""))
            if sub is None:
                return _message(422, "GitRPC::BadObjectState")
            for existing in [p for p in flat if p == path or p.startswith(path + "/")]:
                del flat[existing]
            for sub_path, entry in sub.items():
                flat[f"{path}/{sub_path}"] = entry
            return None
        if kind != "blob" or mode not in _FILE_MODES:
            return invalid
        if isinstance(item.get("content"), str):
            sha = self._store_blob(repo, item["content"].encode())
        elif isinstance(item.get("sha"), str) and item["sha"] in repo.blobs:
            sha = item["sha"]
        else:
            return _message(422, "GitRPC::BadObjectState")
        for existing in [p for p in flat if p.startswith(path + "/")]:
            del flat[existing]
        for depth in range(1, len(parts)):
            flat.pop("/".join(parts[:depth]), None)
        flat[path] = (mode, sha)
        return None

    @_route("POST", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/commits", kind="commit")
    def _create_commit(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = request.json_body(default={})
        if not isinstance(data, dict) or not isinstance(data.get("message"), str):
            return _message(422, "Validation Failed", errors=[{"field": "message"}])
        tree = data.get("tree")
        if tree not in repo.trees:
            # ASSUMPTION: the text for a missing tree/parent is not documented.
            return _message(422, "Tree SHA could not be found")
        parents = data.get("parents") or []
        if not isinstance(parents, list) or any(p not in repo.commits for p in parents):
            return _message(422, "Parent SHA could not be found")
        identity = self._identity(auth)
        author = {**identity, **(data.get("author") or {})}
        committer = {**author, **(data.get("committer") or {})}
        commit = self._store_commit(repo, tree, list(parents), data["message"], author, committer)
        return _Response(201, self._commit_json(repo, commit))

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/commits/(?P<sha>[0-9a-f]{40})")
    def _get_commit(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str, sha: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "read")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        commit = repo.commits.get(sha)
        if commit is None:
            return _message(404, "Not Found")
        return _Response(200, self._commit_json(repo, commit))

    @staticmethod
    def _ref_json(repo: FakeRepo, ref: str, api: str) -> dict[str, Any]:
        sha = repo.refs[ref]
        return {
            "ref": ref,
            "node_id": f"R_{sha[:12]}",
            "url": f"{api}/repos/{repo.full_name}/git/{ref}",
            "object": {
                "type": "commit",
                "sha": sha,
                "url": f"{api}/repos/{repo.full_name}/git/commits/{sha}",
            },
        }

    @_route("GET", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/ref/(?P<ref>.+)")
    def _get_ref(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str, ref: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "read")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        full = ref if ref.startswith("refs/") else f"refs/{ref}"
        if full not in repo.refs:
            return _message(404, "Not Found")
        return _Response(200, self._ref_json(repo, full, self._api))

    @_route("POST", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/refs", kind="ref")
    def _create_ref(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = request.json_body(default={})
        ref = data.get("ref") if isinstance(data, dict) else None
        sha = data.get("sha") if isinstance(data, dict) else None
        if not isinstance(ref, str) or not ref.startswith("refs/") or not isinstance(sha, str):
            return _message(422, "Validation Failed", errors=[{"field": "ref"}])
        if sha not in repo.commits:
            return _message(422, "Object does not exist")
        if ref in repo.refs:
            return _message(422, "Reference already exists")
        repo.refs[ref] = sha
        return _Response(201, self._ref_json(repo, ref, self._api))

    @_route("PATCH", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/refs/(?P<ref>.+)", kind="ref")
    def _update_ref(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str, ref: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = request.json_body(default={})
        sha = data.get("sha") if isinstance(data, dict) else None
        force = bool(data.get("force")) if isinstance(data, dict) else False
        full = f"refs/{ref}"
        if full not in repo.refs:
            return _message(422, "Reference does not exist")
        if not isinstance(sha, str) or sha not in repo.commits:
            return _message(422, "Object does not exist")
        if not force and repo.refs[full] not in set(self._ancestors(repo, sha)):
            return _message(422, "Update is not a fast forward")
        repo.refs[full] = sha
        return _Response(200, self._ref_json(repo, full, self._api))

    @_route("DELETE", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/git/refs/(?P<ref>.+)", kind="ref")
    def _delete_ref(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str, ref: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        if repo.refs.pop(f"refs/{ref}", None) is None:
            return _message(422, "Reference does not exist")
        return _Response(204)

    @_route("POST", r"/repos/(?P<owner>[^/]+)/(?P<name>[^/]+)/merges", kind="merge")
    def _merge(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        repo, error = self._open_repo(auth, owner, name, "write")
        if error is not None or repo is None:
            return error or _message(404, "Not Found")
        data = request.json_body(default={})
        if not isinstance(data, dict) or not data.get("base") or not data.get("head"):
            return _message(422, "Validation Failed", errors=[{"field": "base"}])
        base_ref, head_ref = str(data["base"]), str(data["head"])
        base_sha = repo.branch_sha(base_ref)
        if base_sha is None:
            return _message(404, "Base does not exist")
        head_sha = self._resolve_commitish(repo, head_ref)
        if head_sha is None:
            return _message(404, "Head does not exist")
        if head_sha in self._ancestors(repo, base_sha):
            return _Response(204)  # nothing to merge
        base_tree_flat = repo.trees[repo.commits[base_sha].tree]
        if base_sha in self._ancestors(repo, head_sha):
            # ASSUMPTION: when the base is an ancestor of head the base branch fast-forwards.
            repo.refs[f"refs/heads/{base_ref}"] = head_sha
            return _Response(201, self._commit_json(repo, repo.commits[head_sha]))
        ancestor = self._merge_base(repo, base_sha, head_sha)
        old = repo.trees[repo.commits[ancestor].tree] if ancestor else {}
        theirs = repo.trees[repo.commits[head_sha].tree]
        merged: dict[str, tuple[str, str]] = {}
        for path in sorted(set(base_tree_flat) | set(theirs) | set(old)):
            ours_e, theirs_e, old_e = base_tree_flat.get(path), theirs.get(path), old.get(path)
            if ours_e == theirs_e or theirs_e == old_e:
                chosen = ours_e
            elif ours_e == old_e:
                chosen = theirs_e
            else:
                return _message(409, "Merge conflict")
            if chosen is not None:
                merged[path] = chosen
        tree = self._store_tree(repo, merged)
        text = data.get("commit_message") or f"Merge branch '{head_ref}' into {base_ref}"
        commit = self._store_commit(repo, tree, [base_sha, head_sha], text, self._identity(auth))
        repo.refs[f"refs/heads/{base_ref}"] = commit.sha
        return _Response(201, self._commit_json(repo, commit))

    # ------------------------------------------------------------------ routes: git credentials

    def _git_access(
        self, auth: _Auth, owner: str, name: str, service: str
    ) -> tuple[FakeRepo | None, _Response | None]:
        """Check the credentials of a git client for ``service`` (upload or receive pack).

        ASSUMPTION: a wrong or missing credential gives 401 with ``WWW-Authenticate: Basic``;
        a valid one without enough permission gives 403; an invisible repository gives 404.
        """
        repo = self._repos.get(f"{owner}/{name}".lower())
        need = "write" if service == "git-receive-pack" else "read"
        perms = self._repo_permissions(auth, repo) if repo is not None else None
        if not auth.usable or auth.kind == "none" or auth.kind == "jwt":
            if repo is None or repo.private or need == "write":
                response = _Response(
                    401, b"Invalid username or token.\n", content_type="text/plain"
                )
                response.headers["WWW-Authenticate"] = 'Basic realm="GitHub"'
                return None, response
        if repo is None or perms is None:
            return None, _message(404, "Repository not found.")
        if _LEVELS.get(perms.get("contents", ""), 0) < _LEVELS[need]:
            return None, _message(403, "Permission denied to the credentials.")
        return repo, None

    def _git_mirror(self) -> GitMirror:
        if self._mirror is None:
            self._git_dir = Path(tempfile.mkdtemp(prefix="fake-github-git-"))
            self._mirror = GitMirror(self._git_dir, core.iso_utc)
        return self._mirror

    def _git_backend(
        self, request: _Request, repo: FakeRepo, rest: str, *, writing: bool
    ) -> _Response:
        """Answer with ``git http-backend`` over a bare copy of ``repo``; import a push back."""
        mirror = self._git_mirror()
        mirror.export(repo, _tree_entries_bytes)
        query = urllib.parse.urlencode(request.query)
        reply = mirror.backend(
            repo,
            method=request.method,
            rest=rest,
            query=query,
            headers=request.headers,
            body=request.body,
        )
        if writing and request.method == "POST":
            mirror.import_changes(repo, _Commit)
        content_type = reply.headers.pop("Content-Type", "application/octet-stream")
        return _Response(reply.status, reply.body, reply.headers, content_type=content_type)

    @_route("GET", r"/(?P<owner>[^/]+)/(?P<name>[^/]+)\.git/info/refs", kind=_git_kind, api=False)
    def _git_info_refs(
        self, request: _Request, auth: _Auth, record: RequestRecord, owner: str, name: str
    ) -> _Response:
        """Smart HTTP advertisement through ``git http-backend`` after the credential check.

        For rate limit purposes this request is counted as the push (``push`` kind) when it is
        the receive-pack advertisement; the pack POSTs themselves are not counted again.
        """
        service = request.query.get("service", "")
        if service not in ("git-upload-pack", "git-receive-pack"):
            return _message(403, "Please upgrade your git client.")
        repo, problem = self._git_access(auth, owner, name, service)
        if problem is not None or repo is None:
            return problem or _message(404, "Repository not found.")
        return self._git_backend(request, repo, "/info/refs", writing=False)

    @_route(
        "POST",
        r"/(?P<owner>[^/]+)/(?P<name>[^/]+)\.git/(?P<service>git-upload-pack|git-receive-pack)",
        kind=None,
        api=False,
    )
    def _git_pack(
        self,
        request: _Request,
        auth: _Auth,
        record: RequestRecord,
        owner: str,
        name: str,
        service: str,
    ) -> _Response:
        """The pack exchange: fetch and clone (upload-pack) or push (receive-pack)."""
        repo, problem = self._git_access(auth, owner, name, service)
        if problem is not None or repo is None:
            return problem or _message(404, "Repository not found.")
        return self._git_backend(
            request, repo, f"/{service}", writing=service == "git-receive-pack"
        )


# --------------------------------------------------------------------------------------------
# HTTP handler
# --------------------------------------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    server_version = "FakeGitHub/0"
    sys_version = ""
    protocol_version = "HTTP/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return  # never log: URLs may carry fake grants

    def _read_body(self) -> bytes:
        """Read a request body: ``Content-Length`` or ``Transfer-Encoding: chunked`` (git push)."""
        if "100-continue" in self.headers.get("Expect", "").lower():
            self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n")
            self.wfile.flush()
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            chunks: list[bytes] = []
            while True:
                size = int(self.rfile.readline().split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline().strip():
                        pass
                    return b"".join(chunks)
                chunks.append(self.rfile.read(size))
                self.rfile.readline()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        return self.rfile.read(length) if length > 0 else b""

    def _serve(self) -> None:
        fake: FakeGitHub = self.server.fake  # type: ignore[attr-defined]
        body = self._read_body()
        parts = urllib.parse.urlsplit(self.path)
        request = _Request(
            method=self.command,
            path=parts.path,
            query=dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True)),
            headers={name.lower(): value for name, value in self.headers.items()},
            body=body,
        )
        response, _record = fake._handle(request)
        if response is _DROP:
            self.close_connection = True
            return
        payload = response.payload()
        self.send_response(response.status)
        if response.body is not None or response.status not in (204, 304):
            self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(payload)))
        for name, value in response.headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD" and response.status != 204:
            for offset in range(0, len(payload), 65536):
                self.wfile.write(payload[offset : offset + 65536])

    do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = do_HEAD = _serve
