"""Shared core of the GitHub spike tooling (standard library only).

Two families of items exist. The profile P items (``s8``, ``k2``, ``k1``, ``k3``; fork and pull
request, no server) are the current ones and the only ones that ``all`` runs. The profile R
items (``s1``, ``s2``, ``s7``, ``s9``, ``s10``, ``s11``, ``k6``, ``k12``; relay server) are
``legacy``: the code stays and each can still be run by name, but ``all`` skips them.

Module contract (item modules)
------------------------------
Each item id is served by one module. The mapping is :data:`ITEM_MODULES`::

    s8, k2, k1, k3 -> scripts.spike_github.s_pr          (profile P)
    s1, s2, k12    -> scripts.spike_github.s_git         (legacy)
    s7, s9, s10    -> scripts.spike_github.s_user        (legacy)
    s11, k6        -> scripts.spike_github.s_commit      (legacy)

The CLI imports a module lazily, only when one of its items is asked for. A module must define,
for every item it serves (``<item>`` is the lower-case id, for example ``s10`` or ``k12``)::

    def run_<item>(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult: ...
    def describe_<item>() -> str: ...

* ``run_<item>`` does the real work. It is only called after :func:`require_safe_to_run` passed.
  It talks to GitHub only through ``ctx.api_client()`` / ``ctx.web_client()`` (or ``ctx.git()``),
  records every observation with ``EvidenceResult.add_step(...)`` and sets
  ``verdict_suggestion`` (use :func:`suggest_verdict` for the default rule). It must not write
  evidence itself (the CLI does, through :class:`EvidenceRecorder`) and must not print secrets.
* ``describe_<item>`` returns a plain-text plan (Korean) shown by ``--dry-run``. It must not
  touch the network or the disk and takes no arguments.
* Optional ``add_arguments(parser)`` adds item specific options. Option names must start with
  the item id (``--s11-counts``) so that ``all`` can merge the parsers. Parsed values appear in
  ``cfg.options`` under their ``dest`` names.

Secrets never go through the command line. They are read from an environment variable or a 0600
file by :func:`read_secret`, kept in memory, and registered with :func:`register_secret` so that
:func:`redact` and :class:`EvidenceRecorder` can remove them from everything that is logged or
written. Evidence files are checked again right before they are written.

Public functions and classes are listed in ``__all__``.
"""

from __future__ import annotations

import base64
import contextlib
import dataclasses
import http.client
import importlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

__all__ = [
    "ALL_ORDER",
    "CONFIRMED",
    "CONFIRM_ENV",
    "DEFAULT_API_BASE",
    "DEFAULT_GIT_BASE",
    "DEFAULT_WEB_BASE",
    "FORBIDDEN_REPO",
    "IS_WINDOWS",
    "ITEM_IDS",
    "ITEM_MODULES",
    "LEGACY_ALL_ORDER",
    "LEGACY_ITEM_IDS",
    "LEARNER_TOKEN_FILE_ENV",
    "OPS_TOKEN_FILE_ENV",
    "LOCAL_HOSTS",
    "MISMATCH",
    "PACKAGE",
    "PROJECT_ROOT",
    "REPO_PATTERN",
    "SPIKE_DIR_ENV",
    "UNCONFIRMED",
    "VERDICTS",
    "WINDOWS_UNVERIFIABLE",
    "CommandResult",
    "ConfigError",
    "EvidenceLeakError",
    "EvidenceRecorder",
    "EvidenceResult",
    "HttpClient",
    "HttpError",
    "HttpResponse",
    "InstallationToken",
    "ItemHooks",
    "RunContext",
    "SafetyError",
    "SecretSource",
    "SpikeConfig",
    "SpikeError",
    "Step",
    "assert_no_secrets",
    "b64url",
    "check_safety",
    "clear_secrets",
    "item_function_names",
    "looks_like_secret",
    "iso_utc",
    "known_secrets",
    "load_config",
    "load_item",
    "make_app_jwt",
    "mask_token",
    "mint_installation_token",
    "parse_secret_spec",
    "rate_limit_info",
    "read_secret",
    "redact",
    "redact_headers",
    "redact_text",
    "register_secret",
    "require_safe_to_run",
    "run_git",
    "sanitized_git_env",
    "sanitize_url",
    "suggest_verdict",
    "with_installation_token_env",
]

# --------------------------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Tests replace this flag to exercise the Windows branch on POSIX.
IS_WINDOWS = sys.platform == "win32"
# 2026-12-17 decision: the spike tool is for the owner's macOS. Windows has no 0700/0600 mode
# bits to read, so the guard cannot prove a secret is private there and refuses (fail closed).
WINDOWS_UNVERIFIABLE = (
    "file permissions (0700 and 0600) cannot be verified on Windows; "
    "run the spike tool on the owner's macOS"
)
PACKAGE = __name__.rpartition(".")[0]

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_WEB_BASE = "https://github.com"
DEFAULT_GIT_BASE = "https://github.com"
LOCAL_HOSTS = ("127.0.0.1", "localhost")

CONFIRM_ENV = "SPIKE_CONFIRM_TEMPORARY"
SPIKE_DIR_ENV = "SPIKE_DIR"
FORBIDDEN_REPO = "sunLeee/sunReeview"
REPO_PATTERN = re.compile(r"[A-Za-z0-9-]+/sunreeview-spike[A-Za-z0-9._-]*")

CONFIRMED = "확인"
MISMATCH = "불일치(대안 기록)"
UNCONFIRMED = "미확인"
VERDICTS = (CONFIRMED, MISMATCH, UNCONFIRMED)

# The profile P items the tool runs, in the order of docs/spike/github-contract-p.md (S1 and S12
# of that report are done by hand and are not tool items). ``all`` runs them in ALL_ORDER:
# S8 makes the fork and the learner token, K2 sets the ruleset, K1 installs and runs the
# validator under that ruleset, K3 reads the workflow runs afterwards.
ITEM_IDS = ("S8", "K1", "K2", "K3")
ALL_ORDER = ("S8", "K2", "K1", "K3")
# The eight profile R items (relay server). They are legacy: ``all`` never runs them.
LEGACY_ITEM_IDS = ("S1", "S2", "S7", "S9", "S10", "S11", "K6", "K12")
LEGACY_ALL_ORDER = ("S7", "S10", "S9", "S2", "K12", "S1", "S11", "K6")
# Lower-case item id -> module name. A name without a dot is relative to this package.
ITEM_MODULES: dict[str, str] = {
    "s8": "s_pr",
    "k2": "s_pr",
    "k1": "s_pr",
    "k3": "s_pr",
    "s1": "s_git",
    "s2": "s_git",
    "k12": "s_git",
    "s7": "s_user",
    "s9": "s_user",
    "s10": "s_user",
    "s11": "s_commit",
    "k6": "s_commit",
}

# Default places of the two account tokens (a path of a 0600 file; the value is never an env var).
OPS_TOKEN_FILE_ENV = "SPIKE_OPS_TOKEN_FILE"
LEARNER_TOKEN_FILE_ENV = "SPIKE_LEARNER_TOKEN_FILE"

USER_AGENT = "sunreeview-spike/0"
API_VERSION = "2022-11-28"
MIN_SECRET_LEN = 8
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
SAFE_REAL_REDIRECT_SUFFIXES = (".github.com", ".githubusercontent.com")


class SpikeError(Exception):
    """Base class of every error this tool raises on purpose."""


class ConfigError(SpikeError):
    """The command line or the environment is malformed."""


class SafetyError(SpikeError):
    """A safety guard refused to run. ``violations`` lists every unmet condition."""

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = list(violations)
        super().__init__("; ".join(self.violations))


class HttpError(SpikeError):
    """A request could not be completed (connection, timeout, refused redirect)."""


class EvidenceLeakError(SpikeError):
    """An evidence record still contained something that looks like a secret."""


# --------------------------------------------------------------------------------------------
# Secrets: registry, masking and redaction
# --------------------------------------------------------------------------------------------

_SECRETS: set[str] = set()

_TOKEN_RE = re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_.\-]{8,}")
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{2,}")
_PEM_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL
)
_AUTH_VALUE_RE = re.compile(r"\b(Bearer|Basic)\s+([A-Za-z0-9._~+/=\-]{16,})", re.IGNORECASE)
_MASKED_RE = re.compile(r"^.{0,4}\*\*\*\(len=\d+\)$", re.DOTALL)

_SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "proxy_authorization",
        "cookie",
        "set_cookie",
        "password",
        "passwd",
        "secret",
        "client_secret",
        "private_key",
        "jwt",
        "token",
        "access_token",
        "refresh_token",
        "id_token",
        "device_code",
        "installation_token",
        "api_key",
    }
)


def register_secret(value: object) -> None:
    """Remember a secret so that redaction removes it from any later text or record."""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str) and len(value) >= MIN_SECRET_LEN:
        _SECRETS.add(value)


def clear_secrets() -> None:
    """Forget every registered secret (tests)."""
    _SECRETS.clear()


def known_secrets() -> tuple[str, ...]:
    """Registered secrets, longest first so that a secret that contains another is cut first."""
    return tuple(sorted(_SECRETS, key=len, reverse=True))


def mask_token(value: object) -> str:
    """Return the first four characters and the length, for example ``ghu_***(len=40)``.

    Values shorter than 12 characters show the length only, because four characters would
    reveal too much of them.
    """
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value)
    if _MASKED_RE.match(text):
        return text
    if len(text) < 12:
        return f"***(len={len(text)})"
    return f"{text[:4]}***(len={len(text)})"


def redact_text(text: str) -> str:
    """Remove registered secrets and anything that looks like a token, key or JWT."""
    for secret in known_secrets():
        if secret in text:
            text = text.replace(secret, mask_token(secret))
    text = _PEM_RE.sub("[private key removed]", text)
    text = _JWT_RE.sub(lambda m: mask_token(m.group(0)), text)
    text = _TOKEN_RE.sub(lambda m: mask_token(m.group(0)), text)
    return _AUTH_VALUE_RE.sub(lambda m: f"{m.group(1)} {mask_token(m.group(2))}", text)


def _is_sensitive_key(key: object) -> bool:
    name = str(key).strip().lower().replace("-", "_")
    if name in _SENSITIVE_KEYS:
        return True
    return name.endswith(("_token", "_secret", "_password")) and name != "token_type"


_URL_SENSITIVE_QUERY = frozenset(
    {"sig", "signature", "key", "code", "jwt", "auth", "x_amz_credential", "x_goog_credential"}
)


def _is_sensitive_query_name(name: str) -> bool:
    """Query parameter names whose value is a secret or a signed-URL credential."""
    key = name.strip().lower().replace("-", "_")
    return _is_sensitive_key(key) or key in _URL_SENSITIVE_QUERY or key.endswith("_signature")


def _redact(obj: Any, force: bool) -> Any:
    if isinstance(obj, Mapping):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            safe_key = redact_text(str(key))
            out[safe_key] = _redact(value, force or _is_sensitive_key(key))
        return out
    if isinstance(obj, (list, tuple, set, frozenset)):
        items = sorted(obj, key=repr) if isinstance(obj, (set, frozenset)) else obj
        return [_redact(item, force) for item in items]
    if isinstance(obj, bytes | bytearray):
        return mask_token(bytes(obj)) if force else f"<{len(obj)} bytes>"
    if isinstance(obj, str):
        return mask_token(obj) if force and obj else redact_text(obj)
    if obj is None or isinstance(obj, bool | int | float):
        return obj
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return _redact(dataclasses.asdict(obj), force)
    return redact_text(str(obj))


def redact(obj: Any) -> Any:
    """Return a JSON-safe copy of ``obj`` with secrets removed.

    String values under sensitive keys (``Authorization``, ``token``, ``access_token``,
    ``refresh_token``, ``client_secret``, ``device_code``, anything ending in ``_token`` or
    ``_secret``, ...) become ``mask_token`` output at any depth. Every other string is scrubbed
    for registered secrets and for token, JWT, private key and ``Bearer``/``Basic`` shapes.
    Dict keys are scrubbed too. Bytes become ``<N bytes>``; unknown objects become scrubbed text.
    """
    return _redact(obj, False)


def redact_headers(headers: Mapping[str, object]) -> dict[str, Any]:
    """Return headers with lower-case names; ``Authorization`` and cookies are masked."""
    return redact({str(name).lower(): value for name, value in headers.items()})


def sanitize_url(url: str) -> str:
    """Drop user info and mask sensitive query values; keep scheme, host, port and path."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = host + (f":{parts.port}" if parts.port else "")
    except ValueError:
        return redact_text(url)
    query = []
    for name, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True):
        query.append(f"{name}={mask_token(value) if _is_sensitive_query_name(name) else value}")
    text = urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, "&".join(query), ""))
    return redact_text(text)


def assert_no_secrets(text: str) -> None:
    """Raise :class:`EvidenceLeakError` if ``text`` holds a secret. The error shows no value."""
    problems = []
    if any(secret in text for secret in known_secrets()):
        problems.append("registered secret")
    for label, pattern in (("token", _TOKEN_RE), ("JWT", _JWT_RE), ("private key", _PEM_RE)):
        if pattern.search(text):
            problems.append(label)
    if problems:
        raise EvidenceLeakError("secret-like text found: " + ", ".join(problems))


def _register_sensitive_values(obj: Any, force: bool = False) -> None:
    """Register string values under sensitive keys of a decoded JSON response."""
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            _register_sensitive_values(value, force or _is_sensitive_key(key))
    elif isinstance(obj, list):
        for item in obj:
            _register_sensitive_values(item, force)
    elif force and isinstance(obj, str):
        register_secret(obj)


# --------------------------------------------------------------------------------------------
# Secret sources and configuration
# --------------------------------------------------------------------------------------------

_ENV_NAME_RE = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
_SECRET_NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
_CURLRC_USER_RE = re.compile(r'^\s*user\s*=\s*"[^":]*:(.*)"\s*$')


@dataclass(frozen=True)
class SecretSource:
    """Where a secret is read from: an environment variable name or a 0600 file path."""

    env: str | None = None
    file: Path | None = None

    def describe(self) -> str:
        if self.env:
            return f"env:{self.env}"
        return f"file:{self.file}"


def looks_like_secret(text: str) -> bool:
    """True if ``text`` contains a token, JWT or private key shape."""
    return bool(_TOKEN_RE.search(text) or _JWT_RE.search(text) or _PEM_RE.search(text))


def parse_secret_spec(kind: str, spec: str) -> tuple[str, SecretSource]:
    """Parse ``NAME=ENVVAR`` (kind ``env``) or ``NAME=PATH`` (kind ``file``).

    The error messages never repeat the value, because a mistaken argument may be the secret.
    """
    name, sep, value = spec.partition("=")
    if not sep or not _SECRET_NAME_RE.fullmatch(name) or not value:
        raise ConfigError(f"--secret-{kind} must look like NAME=VALUE with a lower-case NAME")
    if looks_like_secret(value):
        raise ConfigError(
            f"--secret-{kind} {name}: the value looks like a secret; "
            "pass an environment variable name or a file path, never the secret itself"
        )
    if kind == "env":
        if not _ENV_NAME_RE.fullmatch(value):
            raise ConfigError(
                f"--secret-env {name}: not an upper-case environment variable name; "
                "never pass the secret itself on the command line"
            )
        return name, SecretSource(env=value)
    if kind == "file":
        return name, SecretSource(file=Path(value).expanduser())
    raise ConfigError(f"unknown secret kind {kind!r}")


@dataclass(frozen=True)
class SpikeConfig:
    """Everything a run needs, with no secret values (only where to read them from)."""

    item: str = ""
    dry_run: bool = True
    api_base: str = DEFAULT_API_BASE
    web_base: str = DEFAULT_WEB_BASE
    git_base: str = DEFAULT_GIT_BASE
    repo: str = ""
    spike_dir: Path | None = None
    repo_root: Path = PROJECT_ROOT
    confirm_temporary: bool = False
    allow_rate_limit_probe: bool = False
    app_id: str = ""
    client_id: str = ""
    installation_id: str = ""
    ops_login: str = ""
    learner_login: str = ""
    app_key_file: Path | None = None
    secrets: Mapping[str, SecretSource] = field(default_factory=dict)
    timeout: float = 30.0
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def evidence_dir(self) -> Path:
        if self.spike_dir is None:
            raise ConfigError("SPIKE_DIR is not set")
        return self.spike_dir / "evidence"

    @property
    def repo_git_url(self) -> str:
        """HTTPS clone URL without credentials."""
        return f"{self.git_base.rstrip('/')}/{self.repo}.git"

    @property
    def effective_app_key_file(self) -> Path | None:
        if self.app_key_file is not None:
            return self.app_key_file
        if self.spike_dir is not None:
            return self.spike_dir / "app-key.pem"
        return None


def _is_local_url(url: str) -> bool:
    """http to 127.0.0.1 or localhost without user info (paths and queries are allowed)."""
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        return False
    return (
        parts.scheme == "http"
        and parts.hostname in LOCAL_HOSTS
        and parts.username is None
        and parts.password is None
    )


def _is_local_base(url: str) -> bool:
    """A base URL: a local URL that no parser can read differently (no query, fragment,
    user info, whitespace or backslash)."""
    if not url or url != url.strip() or any(c.isspace() or c == "\\" or ord(c) < 32 for c in url):
        return False
    return _is_local_url(url) and not any(c in url for c in "?#@")


def _base_problem(label: str, url: str, allowed_real: Sequence[str]) -> str | None:
    """Return why ``url`` is not allowed as a base URL, or None."""
    if _is_local_base(url):
        return None
    if url.rstrip("/") in allowed_real:
        return None
    return (
        f"{label} {sanitize_url(url)!r} is neither 127.0.0.1/localhost over http "
        f"nor {' / '.join(allowed_real)}"
    )


def load_config(
    environ: Mapping[str, str],
    *,
    item: str = "",
    dry_run: bool = True,
    api_base: str | None = None,
    web_base: str | None = None,
    git_base: str | None = None,
    repo: str | None = None,
    app_id: str | None = None,
    client_id: str | None = None,
    installation_id: str | None = None,
    ops_login: str | None = None,
    learner_login: str | None = None,
    app_key_file: str | Path | None = None,
    secret_env: Sequence[str] = (),
    secret_file: Sequence[str] = (),
    allow_rate_limit_probe: bool = False,
    timeout: float = 30.0,
    options: Mapping[str, Any] | None = None,
    repo_root: Path = PROJECT_ROOT,
) -> SpikeConfig:
    """Build a :class:`SpikeConfig` from an environment mapping and explicit overrides.

    Environment: ``SPIKE_CONFIRM_TEMPORARY``, ``SPIKE_DIR``, ``SPIKE_REPO`` (or ``REPO``),
    ``SPIKE_APP_ID``/``APP_ID``, ``SPIKE_CLIENT_ID``/``CLIENT_ID``,
    ``SPIKE_INSTALLATION_ID``/``INSTALLATION_ID``, ``SPIKE_OPS_LOGIN``/``OPS_LOGIN``,
    ``SPIKE_LEARNER_LOGIN``/``LEARNER_LOGIN``. Explicit arguments win.
    ``SPIKE_OPS_TOKEN_FILE`` and ``SPIKE_LEARNER_TOKEN_FILE`` name 0600 files that become the
    secrets ``ops-token`` and ``learner-token`` (a ``--secret-env`` or ``--secret-file`` of the
    same name wins). Like any secret file they are checked by :func:`check_safety`.

    ``web_base`` and ``git_base`` follow ``api_base`` when it is a local fake server, so that a
    fake never causes a request to the real host. A base URL that is neither local nor the real
    default raises :class:`ConfigError`.
    """

    def pick(explicit: str | None, *names: str) -> str:
        if explicit is not None:
            return explicit
        for name in names:
            if environ.get(name):
                return environ[name]
        return ""

    api = DEFAULT_API_BASE if api_base is None else api_base
    local_api = _is_local_base(api)
    web = (api if local_api else DEFAULT_WEB_BASE) if web_base is None else web_base
    git = (api if local_api else DEFAULT_GIT_BASE) if git_base is None else git_base
    for label, url, real in (
        ("--api-base", api, DEFAULT_API_BASE),
        ("--web-base", web, DEFAULT_WEB_BASE),
        ("--git-base", git, DEFAULT_GIT_BASE),
    ):
        problem = _base_problem(label, url, (real,))
        if problem:
            raise ConfigError(problem)

    secrets: dict[str, SecretSource] = {}
    for secret_name, env_name in (
        ("ops-token", OPS_TOKEN_FILE_ENV),
        ("learner-token", LEARNER_TOKEN_FILE_ENV),
    ):
        if environ.get(env_name):
            secrets[secret_name] = SecretSource(file=Path(environ[env_name]).expanduser())
    for kind, specs in (("env", secret_env), ("file", secret_file)):
        for spec in specs:
            name, source = parse_secret_spec(kind, spec)
            secrets[name] = source

    spike_dir_text = environ.get(SPIKE_DIR_ENV, "")
    return SpikeConfig(
        item=item,
        dry_run=dry_run,
        api_base=api.rstrip("/"),
        web_base=web.rstrip("/"),
        git_base=git.rstrip("/"),
        repo=pick(repo, "SPIKE_REPO", "REPO"),
        spike_dir=Path(spike_dir_text) if spike_dir_text else None,
        repo_root=repo_root,
        confirm_temporary=environ.get(CONFIRM_ENV) == "yes",
        allow_rate_limit_probe=allow_rate_limit_probe,
        app_id=pick(app_id, "SPIKE_APP_ID", "APP_ID"),
        client_id=pick(client_id, "SPIKE_CLIENT_ID", "CLIENT_ID"),
        installation_id=pick(installation_id, "SPIKE_INSTALLATION_ID", "INSTALLATION_ID"),
        ops_login=pick(ops_login, "SPIKE_OPS_LOGIN", "OPS_LOGIN"),
        learner_login=pick(learner_login, "SPIKE_LEARNER_LOGIN", "LEARNER_LOGIN"),
        app_key_file=Path(app_key_file).expanduser() if app_key_file else None,
        secrets=secrets,
        timeout=timeout,
        options=dict(options or {}),
    )


# --------------------------------------------------------------------------------------------
# Safety guard
# --------------------------------------------------------------------------------------------


def _is_within(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _secret_file_problems(label: str, path: Path, repo_root: Path) -> list[str]:
    problems = []
    if not path.is_absolute():
        return [f"{label}: file path must be absolute"]
    try:
        resolved = path.resolve()
    except OSError:
        return [f"{label}: file path cannot be resolved"]
    if _is_within(resolved, repo_root.resolve()):
        problems.append(f"{label}: file is inside the repository")
    if resolved.exists():
        if not resolved.is_file():
            problems.append(f"{label}: not a regular file")
        else:
            mode = stat.S_IMODE(resolved.stat().st_mode)
            if mode & 0o077:
                problems.append(f"{label}: file mode is {mode:04o}, it must be 0600")
    return problems


def check_safety(cfg: SpikeConfig, *, probe: bool = False) -> list[str]:
    """Return every unmet safety condition (empty means safe). Never raises, never prints secrets.

    Conditions: ``SPIKE_CONFIRM_TEMPORARY=yes``; repo name matches the temporary pattern and is
    not the project repo; ``SPIKE_DIR`` is an existing absolute 0700 directory of this user
    outside the repository; every base URL is 127.0.0.1/localhost (http) or the real default,
    and a local fake is never mixed with a real base; secret files are 0600 and outside the
    repository; ``probe`` (K6) additionally needs ``--allow-rate-limit-probe``. On Windows the
    modes cannot be verified, so it always reports a problem there (fail closed).
    """
    problems: list[str] = []
    if IS_WINDOWS:
        problems.append(WINDOWS_UNVERIFIABLE)
    if not cfg.confirm_temporary:
        problems.append(f"{CONFIRM_ENV}=yes is not set")

    if not REPO_PATTERN.fullmatch(cfg.repo or ""):
        problems.append(
            f"repo {cfg.repo!r} does not match ^[A-Za-z0-9-]+/sunreeview-spike[A-Za-z0-9._-]*$"
        )
    if (cfg.repo or "").lower() == FORBIDDEN_REPO.lower():
        problems.append(f"repo {FORBIDDEN_REPO} is the project repository and is never allowed")

    bases = (
        ("api base", cfg.api_base, DEFAULT_API_BASE),
        ("web base", cfg.web_base, DEFAULT_WEB_BASE),
        ("git base", cfg.git_base, DEFAULT_GIT_BASE),
    )
    for label, url, real in bases:
        problem = _base_problem(label, url, (real,))
        if problem:
            problems.append(problem)
    kinds = {_is_local_base(url) for _, url, _ in bases}
    if len(kinds) > 1:
        problems.append("a local fake base is mixed with a real GitHub base")

    problems.extend(_spike_dir_problems(cfg))

    for name, source in cfg.secrets.items():
        if source.file is not None:
            problems.extend(_secret_file_problems(f"secret {name}", source.file, cfg.repo_root))
        if source.env is not None and not _ENV_NAME_RE.fullmatch(source.env):
            problems.append(f"secret {name}: not an environment variable name")
    key_file = cfg.effective_app_key_file
    if key_file is not None and key_file.exists():
        problems.extend(_secret_file_problems("app key", key_file, cfg.repo_root))

    if probe and not cfg.allow_rate_limit_probe:
        problems.append("the rate limit probe (K6) needs --allow-rate-limit-probe")
    return problems


def _git_common_dir(path: Path) -> Path | None:
    """The resolved ``--git-common-dir`` of the work tree holding ``path``, or None."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=path,
            env=sanitized_git_env(),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0 or not done.stdout.strip():
        return None
    found = Path(done.stdout.strip())
    return (found if found.is_absolute() else path / found).resolve()


def _spike_dir_hardening_problems(resolved: Path, root: Path) -> list[str]:
    """Symlinks that leave SPIKE_DIR, writable ancestors and a shared git repository."""
    problems = []
    try:
        children = list(resolved.iterdir())
    except OSError:
        children = []
    for child in children:
        if child.is_symlink() and not _is_within(child.resolve(), resolved):
            problems.append(f"{SPIKE_DIR_ENV}/{child.name} is a symbolic link that leaves it")
    for ancestor in resolved.parents:
        try:
            mode = ancestor.stat().st_mode
        except OSError:
            continue
        if mode & 0o022 and not mode & stat.S_ISVTX:
            problems.append(f"{SPIKE_DIR_ENV} has a group or world writable parent {ancestor}")
            break
    spike_common = _git_common_dir(resolved)
    if spike_common is not None and spike_common == _git_common_dir(root):
        problems.append(f"{SPIKE_DIR_ENV} is inside a work tree of the project repository")
    return problems


def _spike_dir_problems(cfg: SpikeConfig) -> list[str]:
    spike_dir = cfg.spike_dir
    if spike_dir is None:
        return [f"{SPIKE_DIR_ENV} is not set"]
    if not spike_dir.is_absolute():
        return [f"{SPIKE_DIR_ENV} must be an absolute path"]
    try:
        resolved = spike_dir.resolve(strict=True)
    except OSError:
        return [f"{SPIKE_DIR_ENV} does not exist"]
    if not resolved.is_dir():
        return [f"{SPIKE_DIR_ENV} is not a directory"]
    problems = []
    root = cfg.repo_root.resolve()
    if _is_within(resolved, root):
        problems.append(f"{SPIKE_DIR_ENV} is inside the repository")
    elif _is_within(root, resolved):
        problems.append(f"{SPIKE_DIR_ENV} contains the repository")
    problems.extend(_spike_dir_hardening_problems(resolved, root))
    info = resolved.stat()
    mode = stat.S_IMODE(info.st_mode)
    if mode != 0o700:
        problems.append(f"{SPIKE_DIR_ENV} mode is {mode:04o}, it must be 0700")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        problems.append(f"{SPIKE_DIR_ENV} is not owned by the current user")
    return problems


def require_safe_to_run(cfg: SpikeConfig, *, probe: bool = False) -> None:
    """Raise :class:`SafetyError` unless every guard in :func:`check_safety` passes."""
    problems = check_safety(cfg, probe=probe)
    if problems:
        raise SafetyError(problems)


def read_secret(
    source: SecretSource,
    environ: Mapping[str, str] | None = None,
    *,
    repo_root: Path = PROJECT_ROOT,
) -> str:
    """Read a secret from its source and register it. File content may be a curlrc ``user`` line."""
    if source.env:
        env = os.environ if environ is None else environ
        value = env.get(source.env, "")
        if not value:
            raise SpikeError(f"environment variable {source.env} is not set or empty")
    elif source.file is not None:
        problems = _secret_file_problems("secret file", source.file, repo_root)
        if IS_WINDOWS:
            problems.insert(0, WINDOWS_UNVERIFIABLE)
        if problems or not source.file.is_file():
            raise SpikeError("; ".join(problems) or "secret file does not exist")
        value = source.file.read_text(encoding="utf-8").strip("\r\n")
        match = _CURLRC_USER_RE.match(value)
        if match:
            value = match.group(1)
        if not value:
            raise SpikeError("secret file is empty")
    else:
        raise SpikeError("secret source is empty")
    register_secret(value)
    return value


# --------------------------------------------------------------------------------------------
# HTTP client (urllib, no retries)
# --------------------------------------------------------------------------------------------


def rate_limit_info(headers: Mapping[str, str]) -> dict[str, str]:
    """Pick ``retry-after`` and every ``x-ratelimit-*`` header (names in lower case)."""
    return {
        name.lower(): value
        for name, value in headers.items()
        if name.lower() == "retry-after" or name.lower().startswith("x-ratelimit-")
    }


@dataclass
class HttpResponse:
    """Result of one request. Unpacks as ``status, headers, body``.

    ``headers`` has lower-case names. ``body`` is the decoded JSON value for a JSON response and
    ``bytes`` otherwise (empty when the body was streamed to a file; see ``saved_bytes``).
    """

    status: int
    headers: dict[str, str]
    body: Any
    elapsed_s: float = 0.0
    url: str = ""
    redirects: int = 0
    saved_bytes: int | None = None

    def __iter__(self) -> Iterator[Any]:
        return iter((self.status, self.headers, self.body))

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def rate_limit(self) -> dict[str, str]:
        return rate_limit_info(self.headers)

    def message(self) -> str | None:
        """The ``message`` field of a JSON error body, scrubbed."""
        if isinstance(self.body, dict) and isinstance(self.body.get("message"), str):
            return redact_text(self.body["message"])
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Hand 3xx answers back to the caller so that every hop is checked by the client."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        return None


def _parse_header_file(path: Path) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.partition(":")
        if sep and name.strip():
            headers[name.strip()] = value.strip()
    for value in headers.values():
        register_secret(value)
        register_secret(value.rpartition(" ")[2])
    return headers


class HttpClient:
    """Small urllib client: injected base URL and credentials, a required timeout, no retries.

    Only 127.0.0.1/localhost (http) and the real GitHub hosts are accepted as base URL.
    Redirects are never followed unless ``max_redirects`` is given; a followed redirect drops
    the credentials when the host changes, and a local client refuses non-local targets.
    Proxies from the environment are ignored for local clients.
    """

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float,
        token: str | None = None,
        auth_scheme: str = "Bearer",
        header_file: Path | None = None,
        default_headers: Mapping[str, str] | None = None,
    ) -> None:
        if timeout is None or timeout <= 0:
            raise ConfigError("an HTTP timeout greater than 0 is required")
        problem = _base_problem("base url", base_url, (DEFAULT_API_BASE, DEFAULT_WEB_BASE))
        if problem:
            raise ConfigError(problem)
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.local = _is_local_base(self.base_url)
        self.token = token
        self.auth_scheme = auth_scheme
        self.header_file = header_file
        self.default_headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
            **(default_headers or {}),
        }
        register_secret(token)
        handlers: list[Any] = [_NoRedirect()]
        if self.local:
            handlers.append(urllib.request.ProxyHandler({}))
        self._opener = urllib.request.build_opener(*handlers)

    def _url_problem(self, url: str) -> str | None:
        try:
            parts = urllib.parse.urlsplit(url)
            parts.port  # noqa: B018 - raises ValueError on a bad port
        except ValueError:
            return "malformed URL"
        if self.local:
            return None if _is_local_url(url) else "target is not 127.0.0.1/localhost"
        host = parts.hostname or ""
        real_hosts = {
            urllib.parse.urlsplit(b).hostname for b in (DEFAULT_API_BASE, DEFAULT_WEB_BASE)
        }
        known = host in real_hosts or host.endswith(SAFE_REAL_REDIRECT_SUFFIXES)
        if parts.scheme != "https" or not known or parts.username or parts.password:
            return "target is not an https GitHub host"
        return None

    def _resolve(self, target: str, params: Mapping[str, str] | None) -> str:
        url = self.base_url + target if target.startswith("/") else target
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        problem = self._url_problem(url)
        if problem:
            raise HttpError(f"refused {sanitize_url(url)}: {problem}")
        return url

    def request(
        self,
        method: str,
        target: str,
        *,
        json_body: Any = None,
        form: Mapping[str, str] | None = None,
        data: bytes | None = None,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        token: str | None = None,
        basic_auth: tuple[str, str] | None = None,
        timeout: float | None = None,
        max_redirects: int = 0,
        stream_to: Path | None = None,
    ) -> HttpResponse:
        """Send one request and return the answer, including 4xx and 5xx statuses.

        ``target`` is a path starting with ``/`` or an absolute URL. Credentials, in order of
        preference: ``basic_auth`` (user, secret), ``token`` (this call), the client's ``token``,
        its ``header_file``. ``stream_to`` writes the body to a 0600 file instead of memory.
        Connection errors and timeouts raise :class:`HttpError`; there is no retry.
        """
        if sum(x is not None for x in (json_body, form, data)) > 1:
            raise ConfigError("give only one of json_body, form and data")
        per_call_timeout = self.timeout if timeout is None else float(timeout)
        if per_call_timeout <= 0:
            raise ConfigError("an HTTP timeout greater than 0 is required")
        method = method.upper()
        url = self._resolve(target, params)
        first_host = urllib.parse.urlsplit(url).hostname
        body: bytes | None = data
        out_headers = dict(self.default_headers)
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            out_headers["Content-Type"] = "application/json"
        elif form is not None:
            body = urllib.parse.urlencode(form).encode("utf-8")
            out_headers["Content-Type"] = "application/x-www-form-urlencoded"
        out_headers.update(headers or {})
        auth = self._auth_headers(token, basic_auth)

        started = time.monotonic()
        redirects = 0
        while True:
            send_auth = urllib.parse.urlsplit(url).hostname == first_host
            may_follow = redirects < max_redirects
            status, resp_headers, raw, saved = self._once(
                method,
                url,
                body,
                {**out_headers, **(auth if send_auth else {})},
                per_call_timeout,
                stream_to,
                may_follow,
            )
            location = resp_headers.get("location")
            if status in REDIRECT_STATUSES and may_follow and location:
                url = self._resolve(urllib.parse.urljoin(url, location), None)
                redirects += 1
                if status in (301, 302, 303) and method != "HEAD":
                    method, body = "GET", None
                    out_headers.pop("Content-Type", None)
                continue
            break
        return HttpResponse(
            status=status,
            headers=resp_headers,
            body=self._decode(resp_headers, raw),
            elapsed_s=time.monotonic() - started,
            url=sanitize_url(url),
            redirects=redirects,
            saved_bytes=saved,
        )

    def _auth_headers(
        self, token: str | None, basic_auth: tuple[str, str] | None
    ) -> dict[str, str]:
        if basic_auth is not None:
            user, secret = basic_auth
            register_secret(secret)
            raw = base64.b64encode(f"{user}:{secret}".encode()).decode("ascii")
            register_secret(raw)
            return {"Authorization": f"Basic {raw}"}
        chosen = token if token is not None else self.token
        if chosen is not None:
            register_secret(chosen)
            return {"Authorization": f"{self.auth_scheme} {chosen}"}
        if self.header_file is not None:
            return _parse_header_file(self.header_file)
        return {}

    def _once(
        self,
        method: str,
        url: str,
        body: bytes | None,
        headers: Mapping[str, str],
        timeout: float,
        stream_to: Path | None,
        may_follow: bool,
    ) -> tuple[int, dict[str, str], bytes, int | None]:
        request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
        shown = sanitize_url(url)
        try:
            try:
                response = self._opener.open(request, timeout=timeout)
            except urllib.error.HTTPError as exc:
                response = exc
            with contextlib.closing(response):
                status = int(getattr(response, "status", None) or response.code)
                resp_headers: dict[str, str] = {}
                for name, value in response.headers.items():
                    key = name.lower()
                    resp_headers[key] = (
                        f"{resp_headers[key]}, {value}" if key in resp_headers else value
                    )
                if status in REDIRECT_STATUSES and may_follow and "location" in resp_headers:
                    return status, resp_headers, b"", None
                if stream_to is not None:
                    return status, resp_headers, b"", _stream(response, stream_to)
                return status, resp_headers, response.read(), None
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise HttpError(
                f"{method} {shown}: {type(exc).__name__}: {redact_text(str(reason))}"
            ) from None

    @staticmethod
    def _decode(headers: Mapping[str, str], raw: bytes) -> Any:
        if raw and "json" in headers.get("content-type", "").lower():
            try:
                decoded = json.loads(raw)
            except ValueError:
                return raw
            _register_sensitive_values(decoded)
            return decoded
        return raw


def _stream(response: Any, destination: Path) -> int:
    total = 0
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        while chunk := response.read(65536):
            handle.write(chunk)
            total += len(chunk)
    return total


# --------------------------------------------------------------------------------------------
# GitHub App JWT, installation tokens, git environment
# --------------------------------------------------------------------------------------------


def b64url(data: bytes) -> str:
    """Base64url without padding (RFC 7515)."""
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def make_app_jwt(
    client_id: str,
    key_file: Path,
    *,
    now: Callable[[], float] = time.time,
    openssl: str = "openssl",
    timeout: float = 30.0,
) -> str:
    """Build a GitHub App JWT: RS256, ``iat`` now-60, ``exp`` now+540, ``iss`` the client id.

    The signature comes from ``openssl dgst -sha256 -sign``; the key stays in its file.
    """
    if not client_id:
        raise SpikeError("the GitHub App client id is not set")
    moment = int(now())
    header = b64url(b'{"alg":"RS256","typ":"JWT"}')
    payload = b64url(
        json.dumps(
            {"iat": moment - 60, "exp": moment + 540, "iss": client_id}, separators=(",", ":")
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    try:
        done = subprocess.run(
            [openssl, "dgst", "-sha256", "-sign", str(key_file)],
            input=signing_input,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SpikeError(f"openssl could not sign the JWT: {type(exc).__name__}") from None
    if done.returncode != 0 or not done.stdout:
        raise SpikeError(f"openssl failed to sign the JWT (exit {done.returncode})")
    token = f"{header}.{payload}.{b64url(done.stdout)}"
    register_secret(token)
    return token


@dataclass
class InstallationToken:
    """A minted installation token. ``repr`` and ``summary`` never show the value."""

    token: str = field(repr=False)
    expires_at: str | None = None
    permissions: dict[str, str] | None = None
    repository_selection: str | None = None

    def summary(self) -> dict[str, Any]:
        return redact(
            {
                "token": self.token,
                "expires_at": self.expires_at,
                "permissions": self.permissions,
                "repository_selection": self.repository_selection,
            }
        )


def mint_installation_token(
    api: HttpClient,
    installation_id: str,
    jwt: str,
    *,
    permissions: Mapping[str, str] | None = None,
    repositories: Sequence[str] | None = None,
) -> InstallationToken:
    """``POST /app/installations/{id}/access_tokens`` with the App JWT; raise on any non-201."""
    body: dict[str, Any] = {}
    if permissions is not None:
        body["permissions"] = dict(permissions)
    if repositories is not None:
        body["repositories"] = list(repositories)
    response = api.request(
        "POST", f"/app/installations/{installation_id}/access_tokens", json_body=body, token=jwt
    )
    if response.status != 201 or not isinstance(response.body, dict):
        raise HttpError(
            f"installation token request answered {response.status}: {response.message() or '-'}"
        )
    token = response.body.get("token")
    if not isinstance(token, str) or not token:
        raise HttpError("installation token response has no token")
    register_secret(token)
    return InstallationToken(
        token=token,
        expires_at=response.body.get("expires_at"),
        permissions=response.body.get("permissions"),
        repository_selection=response.body.get("repository_selection"),
    )


def with_installation_token_env(
    token: str,
    base_env: Mapping[str, str] | None = None,
    *,
    username: str = "x-access-token",
) -> dict[str, str]:
    """Return a copy of the environment that gives git a token for one call (contract 1.4).

    Uses ``GIT_CONFIG_COUNT``: ``http.extraHeader`` carries ``Authorization: Basic`` and
    ``credential.helper`` is emptied, so the token reaches neither a URL nor ``.git/config``
    nor the keychain. Existing ``GIT_CONFIG_*`` entries are replaced.
    """
    env = dict(os.environ if base_env is None else base_env)
    for name in [n for n in env if n.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
        del env[name]
    basic = base64.b64encode(f"{username}:{token}".encode()).decode("ascii")
    header = f"Authorization: Basic {basic}"
    for secret in (token, basic, header):
        register_secret(secret)
    env.update(
        {
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "http.extraHeader",
            "GIT_CONFIG_VALUE_0": header,
            "GIT_CONFIG_KEY_1": "credential.helper",
            "GIT_CONFIG_VALUE_1": "",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return env


@dataclass
class CommandResult:
    """Outcome of a ``git`` call. ``stdout`` and ``stderr`` are already redacted."""

    args: list[str]
    returncode: int
    stdout: str
    stderr: str
    elapsed_s: float

    @property
    def ok(self) -> bool:
        return self.returncode == 0


_GIT_ENV_DROP = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_CONFIG_COUNT",
    "GIT_ASKPASS",
    "SSH_ASKPASS",
)


def sanitized_git_env(
    base_urls: Sequence[str] = (), base_env: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Environment for git: no user or system config, no prompts, no proxy for a local fake.

    The installation token travels in ``http.extraHeader``, so a user ``url.<x>.insteadOf``,
    ``http.proxy`` or ``core.hooksPath`` must never apply to a spike git call.
    """
    env = dict(os.environ if base_env is None else base_env)
    for name in _GIT_ENV_DROP:
        env.pop(name, None)
    for name in [n for n in env if n.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
        del env[name]
    env.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    if any(urllib.parse.urlsplit(base).hostname in LOCAL_HOSTS for base in base_urls):
        env["NO_PROXY"] = env["no_proxy"] = ",".join(LOCAL_HOSTS)
    return env


def run_git(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    token: str | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float,
    input_text: str | None = None,
) -> CommandResult:
    """Run ``git <args>``; with ``token`` the credentials go through the environment only.

    Arguments that look like secrets or URLs with user info are refused (they would show up in
    ``ps``). The timeout is required; on expiry :class:`SpikeError` is raised.
    """
    for arg in args:
        if looks_like_secret(arg) or re.search(r"://[^/@\s]*@", arg):
            raise SpikeError(
                "a git argument contains credentials; pass them through the environment"
            )
    base_env = sanitized_git_env() if env is None else env
    call_env = with_installation_token_env(token, base_env) if token else dict(base_env)
    call_env.setdefault("GIT_TERMINAL_PROMPT", "0")
    started = time.monotonic()
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=call_env,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise SpikeError(f"git {args[0] if args else ''} timed out after {timeout}s") from None
    except OSError as exc:
        raise SpikeError(f"git could not be started: {type(exc).__name__}") from None
    return CommandResult(
        args=list(args),
        returncode=done.returncode,
        stdout=redact_text(done.stdout),
        stderr=redact_text(done.stderr),
        elapsed_s=time.monotonic() - started,
    )


# --------------------------------------------------------------------------------------------
# Evidence
# --------------------------------------------------------------------------------------------


def iso_utc(epoch: float) -> str:
    """Format a Unix time as ``2026-12-17T05:00:00Z``."""
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Step:
    """One observation. ``ok`` is None for a step that is recorded but not judged."""

    name: str
    request: dict[str, Any]
    observed: Any = None
    expected: Any = None
    ok: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "request": self.request,
            "observed": self.observed,
            "expected": self.expected,
            "ok": self.ok,
        }


def suggest_verdict(steps: Sequence[Step]) -> str:
    """Default rule: all judged steps ok -> 확인; one failed -> 불일치; none judged -> 미확인."""
    judged = [s.ok for s in steps if s.ok is not None]
    if not judged:
        return UNCONFIRMED
    return CONFIRMED if all(judged) else MISMATCH


@dataclass
class EvidenceResult:
    """What ``run_<item>`` returns. The CLI adds ``started`` and ``finished`` when it writes."""

    item: str
    steps: list[Step] = field(default_factory=list)
    verdict_suggestion: str = UNCONFIRMED
    notes: str = ""

    def add_step(
        self,
        name: str,
        *,
        method: str = "",
        url: str = "",
        status: int | None = None,
        observed: Any = None,
        expected: Any = None,
        ok: bool | None = None,
    ) -> Step:
        """Append a step. Use ``method="GIT"`` or ``"LOCAL"`` and a short ``url`` text for
        steps that are not HTTP calls."""
        step = Step(
            name=name,
            request={"method": method, "url": sanitize_url(url) if url else "", "status": status},
            observed=observed,
            expected=expected,
            ok=ok,
        )
        self.steps.append(step)
        return step

    def add_response(
        self,
        name: str,
        response: HttpResponse,
        *,
        method: str,
        observed: Any = None,
        expected: Any = None,
        ok: bool | None = None,
    ) -> Step:
        """Append a step for an HTTP answer; adds ``retry-after`` and ``x-ratelimit-*``."""
        extra = response.rate_limit()
        merged = observed if observed is not None else {}
        if extra and isinstance(merged, dict):
            merged = {**merged, "rate_limit_headers": extra}
        return self.add_step(
            name,
            method=method,
            url=response.url,
            status=response.status,
            observed=merged,
            expected=expected,
            ok=ok,
        )

    def finish(self) -> EvidenceResult:
        """Set ``verdict_suggestion`` from the steps with :func:`suggest_verdict`."""
        self.verdict_suggestion = suggest_verdict(self.steps)
        return self

    def to_record(self, started: float, finished: float) -> dict[str, Any]:
        return {
            "item": self.item.upper(),
            "started": iso_utc(started),
            "finished": iso_utc(finished),
            "steps": [step.to_dict() for step in self.steps],
            "verdict_suggestion": self.verdict_suggestion,
            "notes": self.notes,
        }


class EvidenceRecorder:
    """Writes ``<spike_dir>/evidence/<item>.json`` with redaction forced right before writing."""

    def __init__(self, spike_dir: Path, *, now: Callable[[], float] = time.time) -> None:
        self.directory = Path(spike_dir) / "evidence"
        self.now = now

    def path_for(self, item: str) -> Path:
        return self.directory / f"{item.lower()}.json"

    def write(
        self, result: EvidenceResult, *, started: float, finished: float | None = None
    ) -> Path:
        """Redact, check, and atomically write one record (mode 0600). Returns its path."""
        if result.verdict_suggestion not in VERDICTS:
            raise SpikeError(f"verdict_suggestion must be one of {VERDICTS}")
        end = self.now() if finished is None else finished
        record = redact(result.to_record(started, end))
        text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        assert_no_secrets(text)
        if self.directory.is_symlink():
            raise SpikeError("the evidence directory is a symbolic link")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not _is_within(self.directory.resolve(), self.directory.parent.resolve()):
            raise SpikeError("the evidence directory resolves outside SPIKE_DIR")
        target = self.path_for(result.item)
        handle, tmp_name = tempfile.mkstemp(dir=self.directory, prefix=f".{target.name}.")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(text)
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise
        return target

    def read(self, item: str) -> dict[str, Any] | None:
        """Return the stored record, or None if there is none or it is unreadable."""
        try:
            data = json.loads(self.path_for(item).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None


# --------------------------------------------------------------------------------------------
# Run context and item loading
# --------------------------------------------------------------------------------------------


def _default_log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


@dataclass
class RunContext:
    """Services handed to ``run_<item>``. ``now`` and ``sleep`` are injectable for tests."""

    cfg: SpikeConfig
    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    now: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    log: Callable[[str], None] = _default_log

    def info(self, message: str) -> None:
        """Log a line after redaction."""
        self.log(redact_text(message))

    def api_client(
        self,
        *,
        token: str | None = None,
        auth_scheme: str = "Bearer",
        header_file: Path | None = None,
    ) -> HttpClient:
        """Client for ``cfg.api_base`` (REST API)."""
        return HttpClient(
            self.cfg.api_base,
            timeout=self.cfg.timeout,
            token=token,
            auth_scheme=auth_scheme,
            header_file=header_file,
        )

    def web_client(self) -> HttpClient:
        """Client for ``cfg.web_base`` (device flow and refresh endpoints); JSON answers."""
        return HttpClient(
            self.cfg.web_base,
            timeout=self.cfg.timeout,
            default_headers={"Accept": "application/json"},
        )

    def secret(self, name: str) -> str:
        """Read the secret registered under ``--secret-env``/``--secret-file`` ``name``."""
        source = self.cfg.secrets.get(name)
        if source is None:
            raise SpikeError(f"no secret named {name!r}; use --secret-env or --secret-file")
        return read_secret(source, self.environ, repo_root=self.cfg.repo_root)

    def work_dir(self, prefix: str) -> Path:
        """Create a new 0700 directory ``<SPIKE_DIR>/<prefix>-XXXX`` and return it."""
        if self.cfg.spike_dir is None:
            raise ConfigError("SPIKE_DIR is not set")
        return Path(tempfile.mkdtemp(prefix=f"{prefix}-", dir=self.cfg.spike_dir))

    def app_jwt(self) -> str:
        """GitHub App JWT signed with the key file (default ``<SPIKE_DIR>/app-key.pem``)."""
        key_file = self.cfg.effective_app_key_file
        if key_file is None:
            raise ConfigError("no app key file; set SPIKE_DIR or --app-key-file")
        return make_app_jwt(self.cfg.client_id, key_file, now=self.now, timeout=self.cfg.timeout)

    def installation_token(
        self,
        *,
        permissions: Mapping[str, str] | None = None,
        repositories: Sequence[str] | None = None,
    ) -> InstallationToken:
        """Mint an installation token (optionally narrowed) for ``cfg.installation_id``."""
        if not self.cfg.installation_id:
            raise ConfigError("the installation id is not set")
        return mint_installation_token(
            self.api_client(),
            self.cfg.installation_id,
            self.app_jwt(),
            permissions=permissions,
            repositories=repositories,
        )

    def git(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        token: str | None = None,
        timeout: float | None = None,
    ) -> CommandResult:
        """Run git with the token (if any) in the environment only."""
        return run_git(
            args,
            cwd=cwd,
            token=token,
            env=sanitized_git_env((self.cfg.git_base, self.cfg.api_base)),
            timeout=timeout or self.cfg.timeout * 4,
        )


@dataclass
class ItemHooks:
    """The functions of one item module."""

    item: str
    module: ModuleType
    run: Callable[[SpikeConfig, RunContext], EvidenceResult]
    describe: Callable[[], str]
    add_arguments: Callable[[Any], None] | None


def item_function_names(item: str) -> tuple[str, str]:
    """Return ``("run_<item>", "describe_<item>")`` for an item id in any case."""
    key = item.lower()
    return f"run_{key}", f"describe_{key}"


def load_item(item: str) -> ItemHooks:
    """Import the module of ``item`` (lazily) and return its functions.

    Raises :class:`ConfigError` for an unknown item and :class:`SpikeError` when the module or
    one of the two required functions is missing.
    """
    key = item.lower()
    if key not in ITEM_MODULES:
        raise ConfigError(f"unknown item {item!r}")
    name = ITEM_MODULES[key]
    qualified = name if "." in name else f"{PACKAGE}.{name}"
    try:
        module = importlib.import_module(qualified)
    except ModuleNotFoundError as exc:
        if exc.name != qualified:
            raise
        raise SpikeError(f"module {qualified} for item {key} does not exist yet") from None
    run_name, describe_name = item_function_names(key)
    run = getattr(module, run_name, None)
    describe = getattr(module, describe_name, None)
    if not callable(run) or not callable(describe):
        raise SpikeError(f"{qualified} must define {run_name}(cfg, ctx) and {describe_name}()")
    add_arguments = getattr(module, "add_arguments", None)
    return ItemHooks(key, module, run, describe, add_arguments if callable(add_arguments) else None)
