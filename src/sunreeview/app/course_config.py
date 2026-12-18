"""Course settings of the app: which course the learner joins, and the teacher mode.

A double-click app has no environment variables and no command line, so the two facts that
belong to the course are kept in files of the data folder (2026-12-18 decision):

* ``course.json``: ``operator_repo`` (``owner/name`` of the records repository) and
  ``client_id`` (the public client id of the GitHub OAuth App). Priority per field: the
  environment variables of the old setup, then ``course.json``, then the bundled
  ``course_defaults.json`` (a teacher may ship a build with both values filled in).
* ``ops.json``: ``records_repo`` of the teacher mode. ``ops-token`` (mode 0600) holds the
  optional GitHub token that lets the teacher run the validator at once.

Values are checked where they enter. Only the standard library is used; files are written the
way ``syncstate.atomic_write`` does (temporary file, flush, rename, binary mode, LF).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview.app.records_sync import REPO_SPEC_RE
from sunreeview.app.syncstate import atomic_write

__all__ = [
    "CLIENT_ID_ENV",
    "COURSE_FILE",
    "DEFAULTS_PATH",
    "OPS_FILE",
    "OPS_TOKEN_ENV",
    "OPS_TOKEN_FILE",
    "REPO_ENV",
    "CourseConfigError",
    "CourseSettings",
    "OpsSettings",
    "clear_ops",
    "load_course",
    "load_ops",
    "parse_client_id",
    "parse_repo",
    "parse_token",
    "read_ops_token",
    "save_course",
    "save_ops",
]

CLIENT_ID_ENV = "SUNREEVIEW_GITHUB_CLIENT_ID"
REPO_ENV = "SUNREEVIEW_OPERATOR_REPO"
OPS_TOKEN_ENV = "SUNREEVIEW_GITHUB_TOKEN"
COURSE_FILE = "course.json"
OPS_FILE = "ops.json"
OPS_TOKEN_FILE = "ops-token"
DEFAULTS_PATH = Path(__file__).with_name("course_defaults.json")

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._]{1,64}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,255}$")
_BAD_NAMES = {".", ".."}

SOURCE_ENV = "env"
SOURCE_FILE = "file"
SOURCE_DEFAULTS = "defaults"


class CourseConfigError(ValueError):
    """A value was refused. ``code`` is stable; ``message`` never repeats the value."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def parse_repo(text: object) -> str:
    """``owner/name`` only. A URL, a path or anything with a second slash is refused."""
    value = text.strip() if isinstance(text, str) else ""
    if REPO_SPEC_RE.fullmatch(value) is None or value.split("/")[1] in _BAD_NAMES:
        raise CourseConfigError("bad_repo", "The repository must be written as owner/name.")
    return value


def parse_client_id(text: object) -> str:
    value = text.strip() if isinstance(text, str) else ""
    if CLIENT_ID_RE.fullmatch(value) is None:
        raise CourseConfigError(
            "bad_client_id", "The client id has only letters, digits, dots and underscores."
        )
    return value


def parse_token(text: object) -> str:
    value = text.strip() if isinstance(text, str) else ""
    if TOKEN_RE.fullmatch(value) is None:
        raise CourseConfigError("bad_token", "The token is not in the shape GitHub gives out.")
    return value


@dataclass(frozen=True, slots=True)
class CourseSettings:
    """The course values in force and where each one came from (env, file, defaults, None)."""

    operator_repo: str | None
    client_id: str | None
    repo_source: str | None
    client_id_source: str | None

    @property
    def ready(self) -> bool:
        return self.operator_repo is not None and self.client_id is not None


@dataclass(frozen=True, slots=True)
class OpsSettings:
    """The teacher mode: off (``records_repo`` None) or on for one records repository."""

    records_repo: str | None
    has_token: bool
    token_from_env: bool


def _read_object(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _valid(parse: Any, value: object) -> str | None:
    try:
        return str(parse(value))
    except CourseConfigError:
        return None


def _pick(parse: Any, layers: list[tuple[str, object]]) -> tuple[str | None, str | None]:
    """The first layer whose value passes ``parse``; a bad value falls through to the next."""
    for source, raw in layers:
        value = _valid(parse, raw)
        if value is not None:
            return value, source
    return None, None


def load_course(
    data_dir: Path,
    env: Mapping[str, str] | None = None,
    defaults_path: Path = DEFAULTS_PATH,
) -> CourseSettings:
    """Resolve both fields. A missing or damaged file counts as empty; nothing is raised."""
    env = os.environ if env is None else env
    saved = _read_object(Path(data_dir) / COURSE_FILE)
    shipped = _read_object(defaults_path)
    repo, repo_source = _pick(
        parse_repo,
        [
            (SOURCE_ENV, env.get(REPO_ENV)),
            (SOURCE_FILE, saved.get("operator_repo")),
            (SOURCE_DEFAULTS, shipped.get("operator_repo")),
        ],
    )
    client_id, client_id_source = _pick(
        parse_client_id,
        [
            (SOURCE_ENV, env.get(CLIENT_ID_ENV)),
            (SOURCE_FILE, saved.get("client_id")),
            (SOURCE_DEFAULTS, shipped.get("client_id")),
        ],
    )
    return CourseSettings(repo, client_id, repo_source, client_id_source)


def _write_json(path: Path, body: dict[str, str]) -> None:
    text = json.dumps(body, ensure_ascii=True, indent=2) + "\n"
    atomic_write(path, text.encode("utf-8"), 0o600)


def save_course(data_dir: Path, operator_repo: object, client_id: object = None) -> None:
    """Check both values, then write ``course.json``. Nothing is written when one is bad."""
    body = {"operator_repo": parse_repo(operator_repo)}
    if client_id is not None and client_id != "":
        body["client_id"] = parse_client_id(client_id)
    _write_json(Path(data_dir) / COURSE_FILE, body)


def read_ops_token(data_dir: Path, env: Mapping[str, str] | None = None) -> str | None:
    """The operator token: the environment variable first, then the 0600 file."""
    env = os.environ if env is None else env
    from_env = _valid(parse_token, env.get(OPS_TOKEN_ENV))
    if from_env is not None:
        return from_env
    try:
        raw = (Path(data_dir) / OPS_TOKEN_FILE).read_text("utf-8")
    except OSError:
        return None
    return _valid(parse_token, raw)


def load_ops(data_dir: Path, env: Mapping[str, str] | None = None) -> OpsSettings:
    env = os.environ if env is None else env
    repo = _valid(parse_repo, _read_object(Path(data_dir) / OPS_FILE).get("records_repo"))
    from_env = _valid(parse_token, env.get(OPS_TOKEN_ENV)) is not None
    has_file = (Path(data_dir) / OPS_TOKEN_FILE).is_file()
    return OpsSettings(repo, from_env or has_file, from_env)


def save_ops(
    data_dir: Path, records_repo: object, token: object = None, *, set_token: bool = False
) -> None:
    """Write ``ops.json`` and, when ``set_token``, the token file (empty text deletes it).

    Both values are checked before the first write.
    """
    repo = parse_repo(records_repo)
    clean = parse_token(token) if set_token and token not in (None, "") else None
    folder = Path(data_dir)
    _write_json(folder / OPS_FILE, {"records_repo": repo})
    if set_token and clean is None:
        with contextlib.suppress(FileNotFoundError):
            (folder / OPS_TOKEN_FILE).unlink()
    elif clean is not None:
        atomic_write(folder / OPS_TOKEN_FILE, (clean + "\n").encode("ascii"), 0o600)


def clear_ops(data_dir: Path) -> None:
    """Turn the teacher mode off: remove ``ops.json`` and the token (it is forgotten with it)."""
    for name in (OPS_FILE, OPS_TOKEN_FILE):
        with contextlib.suppress(FileNotFoundError):
            (Path(data_dir) / name).unlink()
