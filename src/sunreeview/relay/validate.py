"""Submission validation of the relay (contract 11.2 V01-V16, 11.3, 11.4 step 4).

This module holds no rule of its own where the common modules already have it. It calls

* ``store.contentrepo`` for the path rules (V01, V02, V03) and ``Course.check_versions`` (V14),
* ``events.parse_line`` for the line rules (V04, V05, V10) and ``events.validate_device_stream``
  for ``seq``, ``ts`` and ``undo`` (V07, V08, V09),
* ``store.profile`` for ``profile.json`` (V11) and the consent and sync gate (V13).

What is added here is the glue for a request that carries base offsets: the prefix check (V06),
the idempotent resend, the part number and size rules, and the folder limits (V10).

The input is data only. Nothing in a request is executed. The result is a ``Plan`` (the new
bytes of the files to commit) or a ``Rejection`` (code, path, line, detail of 11.4).
Roster rules (V12) are decided by the caller, which passes ``hold`` for a learner that is not
on the roster. V15 holds by construction: paths are relative to the learner folder, so one
submission can name one learner only. V16 (a report of odd patterns) is not implemented.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from sunreeview import events as ev
from sunreeview.store import contentrepo as cr
from sunreeview.store import profile as pf

SUBMIT_FORMAT_VERSION = 1
SHA256_RE = re.compile(r"[0-9a-f]{64}")
MAX_FILES = 3_000

HTTP_STATUS: Mapping[str, int] = {
    "E_AUTH": 401,
    "E_ROSTER": 403,
    "E_ERASED": 403,
    "E_SYNC_OFF": 403,
    "E_PATH": 422,
    "E_AUTHOR": 422,
    "E_SCHEMA": 422,
    "E_SEQ": 422,
    "E_TS": 422,
    "E_SIZE": 422,
    "E_APPEND": 422,
    "E_CONSENT": 426,
    "E_FORMAT": 426,
    "E_STALE": 409,
    "E_BUSY": 503,
}
"""Contract 11.3: HTTP status of every rejection code (profile R)."""


class Rejection(Exception):
    """A submission was refused. The body of the answer is ``to_body()``."""

    def __init__(
        self, code: str, detail: str, *, path: str | None = None, line: int | None = None
    ) -> None:
        self.code = code
        self.detail = detail
        self.path = path
        self.line = line
        super().__init__(f"{code}: {detail}")

    @property
    def status(self) -> int:
        return HTTP_STATUS.get(self.code, 422)

    def to_body(self) -> dict[str, Any]:
        return {"code": self.code, "path": self.path, "line": self.line, "detail": self.detail}


class LearnerFolder(Protocol):
    """The stored folder ``learners/<id>/`` of one learner (branch tip), read only."""

    def read(self, rel: str) -> bytes | None: ...

    def sizes(self) -> dict[str, int]: ...


@dataclass(frozen=True, slots=True)
class Plan:
    writes: dict[str, bytes] = field(default_factory=dict)
    """Relative path to the complete new bytes of every file that changes."""
    accepted: dict[str, dict[str, int]] = field(default_factory=dict)
    """Event file path to ``{"size": new size}``, also for an already applied resend."""
    profile: pf.Profile | None = None
    """The profile in effect after the submission (stored or new). ``None`` if there is none."""
    new_lines: int = 0


@dataclass(frozen=True, slots=True)
class _Entry:
    path: str
    base_size: int
    base_sha: str
    append: bytes


@dataclass(frozen=True, slots=True)
class _Applied:
    entry: _Entry
    existing: bytes
    fresh: bytes
    dev: str
    name: ev.PartName


# ---------------------------------------------------------------------------
# Body
# ---------------------------------------------------------------------------


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _no_constants(name: str) -> Any:
    raise ValueError(f"{name} is not allowed")


def parse_body(raw: bytes) -> dict[str, Any]:
    """Decode a request body. Duplicate keys, NaN and non-objects are ``E_SCHEMA``."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raise Rejection("E_SCHEMA", "body starts with a byte order mark")
    try:
        data = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_no_duplicates, parse_constant=_no_constants
        )
    except (ValueError, RecursionError) as exc:
        raise Rejection("E_SCHEMA", f"body is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise Rejection("E_SCHEMA", "body must be a JSON object")
    return data


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_entries(body: Mapping[str, Any]) -> tuple[list[_Entry], Any]:
    unknown = set(body) - {"format_version", "files", "profile"}
    if unknown:
        raise Rejection("E_SCHEMA", f"unknown key {sorted(unknown)[0]!r}")
    version = body.get("format_version")
    if not _is_int(version) or version != SUBMIT_FORMAT_VERSION:
        raise Rejection("E_FORMAT", f"format_version must be {SUBMIT_FORMAT_VERSION}")
    files = body.get("files")
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise Rejection("E_SCHEMA", "files must be a list")
    entries: list[_Entry] = []
    for item in files:
        if not isinstance(item, dict) or set(item) != {"path", "base", "append"}:
            raise Rejection("E_SCHEMA", "a file needs exactly path, base and append")
        path, base, append = item["path"], item["base"], item["append"]
        if not isinstance(path, str):
            raise Rejection("E_SCHEMA", "path must be a string")
        if not isinstance(base, dict) or set(base) != {"size", "sha256"}:
            raise Rejection("E_SCHEMA", "base needs exactly size and sha256", path=path)
        size, sha = base["size"], base["sha256"]
        if not _is_int(size) or size < 0:
            raise Rejection("E_SCHEMA", "base.size must be a non-negative integer", path=path)
        if not isinstance(sha, str) or SHA256_RE.fullmatch(sha) is None:
            raise Rejection("E_SCHEMA", "base.sha256 must be 64 lower case hex digits", path=path)
        if not isinstance(append, str):
            raise Rejection("E_SCHEMA", "append must be a string", path=path)
        try:
            raw = append.encode("utf-8")
        except UnicodeEncodeError:
            raise Rejection("E_SCHEMA", "append is not valid UTF-8", path=path) from None
        entries.append(_Entry(path, size, sha, raw))
    return entries, body.get("profile")


# ---------------------------------------------------------------------------
# Paths (V01, V02, V03)
# ---------------------------------------------------------------------------


def check_rel_path(learner_id: int, path: object) -> str:
    """Check a path relative to the learner folder. Returns ``profile`` or ``event``.

    A path that names another learner is ``E_AUTHOR``. Anything outside the two V01
    expressions, ``..`` and absolute paths are ``E_PATH``.
    """
    if not isinstance(path, str):
        raise Rejection("E_PATH", "path must be a string")
    full = path if path.startswith("learners/") else f"learners/{learner_id}/{path}"
    try:
        kind = cr.check_learner_change(full, cr.LEARNER_FILE_MODE, author_id=learner_id)
    except cr.RepoPathError as exc:
        raise Rejection(exc.code, exc.detail, path=path) from None
    if full == path:
        raise Rejection("E_PATH", "paths are relative to the learner folder", path=path)
    return kind


def _split_event_rel(learner_id: int, rel: str) -> tuple[str, ev.PartName]:
    parsed = ev.parse_event_path(f"learners/{learner_id}/{rel}")
    return parsed.device_id, parsed.name


# ---------------------------------------------------------------------------
# Main entry
# ---------------------------------------------------------------------------


def _line_of(existing: bytes, index: int) -> int:
    """File line number (1-based) of the ``index``-th (0-based) fresh line."""
    return existing.count(b"\n") + index + 1


def _profile_problem(exc: pf.ProfileError) -> Rejection:
    return Rejection(exc.code, _field_text(exc.field, exc.detail), path="profile.json")


def _field_text(field_name: str | None, detail: str) -> str:
    return f"{field_name}: {detail}" if field_name else detail


def validate_submission(
    learner_id: int,
    body: Mapping[str, Any],
    folder: LearnerFolder,
    course: cr.Course,
    limits: ev.Limits,
    *,
    now_ms: int,
    hold: bool = False,
) -> Plan:
    """Validate one ``POST /v1/sync`` body against the stored folder. Raises ``Rejection``."""
    entries, raw_profile = _parse_entries(body)
    if sum(len(e.append) for e in entries) > limits.submit_bytes:
        raise Rejection("E_SIZE", f"more than {limits.submit_bytes} bytes in one submission")
    if sum(e.append.count(b"\n") for e in entries) > limits.submit_lines:
        raise Rejection("E_SIZE", f"more than {limits.submit_lines} lines in one submission")

    # -- paths ------------------------------------------------------------
    seen: set[str] = set()
    for entry in entries:
        kind = check_rel_path(learner_id, entry.path)
        if kind != "event":
            raise Rejection("E_PATH", "send profile.json in the profile field", path=entry.path)
        if entry.path in seen:
            raise Rejection("E_PATH", "path appears twice", path=entry.path)
        seen.add(entry.path)
    try:
        cr.check_no_case_collisions(seen)
    except cr.RepoPathError as exc:
        raise Rejection("E_PATH", exc.detail) from None

    # -- profile (V11) ----------------------------------------------------
    sizes = folder.sizes()
    stored_raw = folder.read("profile.json")
    stored: pf.Profile | None = None
    if stored_raw is not None:
        try:
            stored = pf.Profile.loads(stored_raw, strict=False, max_bytes=max(len(stored_raw), 1))
        except pf.ProfileError:
            raise Rejection("E_SCHEMA", "the stored profile.json is unreadable") from None
    writes: dict[str, bytes] = {}
    profile = stored
    if raw_profile is not None:
        try:
            if isinstance(raw_profile, str):
                new = pf.Profile.loads(raw_profile, max_bytes=limits.profile_bytes)
            else:
                new = pf.Profile.from_dict(raw_profile)
            new_raw = new.to_bytes(max_bytes=limits.profile_bytes)
            if new_raw != stored_raw:  # an identical resend is already applied
                pf.check_write(stored, new, folder_id=learner_id)
                writes["profile.json"] = new_raw
                profile = new
        except pf.ProfileError as exc:
            raise _profile_problem(exc) from None
        except (KeyError, TypeError):
            raise Rejection("E_SCHEMA", "profile is malformed", path="profile.json") from None

    # -- base offsets and the idempotent resend (V06) ---------------------
    applied: list[_Applied] = []
    for entry in sorted(entries, key=lambda e: e.path):
        existing = folder.read(entry.path) or b""
        if (
            entry.base_size > len(existing)
            or hashlib.sha256(existing[: entry.base_size]).hexdigest() != entry.base_sha
        ):
            raise Rejection("E_APPEND", "base is not a prefix of the stored file", path=entry.path)
        tail = existing[entry.base_size :]
        if tail == b"":
            fresh = entry.append
        elif tail.startswith(entry.append):
            fresh = b""  # the same request was applied before
        elif entry.append.startswith(tail):
            fresh = entry.append[len(tail) :]  # applied in part before
        else:
            raise Rejection("E_STALE", "the stored file is ahead of base", path=entry.path)
        dev, name = _split_event_rel(learner_id, entry.path)
        applied.append(_Applied(entry, existing, fresh, dev, name))
    changing = [a for a in applied if a.fresh]

    # -- consent and sync gate (V13) --------------------------------------
    if changing:
        try:
            pf.check_accepts_events(profile, course.min_consent)
        except pf.ProfileError as exc:
            raise Rejection(exc.code, _field_text(exc.field, exc.detail)) from None

    # -- lines (V04, V05, V10, V14) ---------------------------------------
    new_events: dict[str, dict[ev.PartName, list[tuple[Any, int]]]] = {}
    for a in changing:
        path = a.entry.path
        if not a.fresh.endswith(b"\n"):
            raise Rejection("E_SCHEMA", "append must end with LF", path=path)
        new_size = len(a.existing) + len(a.fresh)
        if new_size >= limits.part_bytes + limits.line_bytes:
            raise Rejection("E_SIZE", f"file would reach {new_size} bytes", path=path)
        for index, raw in enumerate(a.fresh.split(b"\n")[:-1]):
            line_no = _line_of(a.existing, index)
            try:
                event = ev.parse_line(raw, device_id=a.dev, limits=limits)
                course.check_versions(event.v, course.format_version)
            except ev.EventError as exc:
                raise Rejection(exc.code, _where(exc), path=path, line=line_no) from None
            except cr.RepoFormatError as exc:
                raise Rejection(exc.code, exc.detail, path=path, line=line_no) from None
            new_events.setdefault(a.dev, {}).setdefault(a.name, []).append((event, line_no))

    # -- device streams (V07, V08, V09) and part numbers ------------------
    by_dev: dict[str, dict[ev.PartName, str]] = {}
    for rel in sizes:
        if rel.startswith("events/"):
            dev, name = _split_event_rel(learner_id, rel)
            by_dev.setdefault(dev, {})[name] = rel
    for a in applied:
        by_dev.setdefault(a.dev, {})[a.name] = a.entry.path
    if len(by_dev) > limits.devices_per_learner:
        raise Rejection("E_SIZE", f"more than {limits.devices_per_learner} devices")
    applied_by_path = {a.entry.path: a for a in applied}
    for dev in new_events:
        _check_part_numbers(by_dev[dev])
        stream: list[tuple[Any, str, int, bool]] = []
        for name in sorted(by_dev[dev]):
            rel = by_dev[dev][name]
            here = applied_by_path.get(rel)
            stored_bytes = here.existing if here is not None else (folder.read(rel) or b"")
            stream.extend(_parse_stored(stored_bytes, dev, rel))
            stream.extend(
                (event, rel, line_no, True) for event, line_no in new_events[dev].get(name, [])
            )
        _check_stream(stream, dev, now_ms, limits)

    # -- folder total (V10) -----------------------------------------------
    total = dict(sizes)
    for a in changing:
        total[a.entry.path] = len(a.existing) + len(a.fresh)
    if "profile.json" in writes:
        total["profile.json"] = len(writes["profile.json"])
    cap = limits.pending_branch_bytes if hold else limits.learner_bytes
    if sum(total.values()) > cap:
        raise Rejection("E_SIZE", f"the learner folder would exceed {cap} bytes")

    accepted: dict[str, dict[str, int]] = {}
    for a in applied:
        size = len(a.existing) + len(a.fresh)
        accepted[a.entry.path] = {"size": size}
        if a.fresh:
            writes[a.entry.path] = a.existing + a.fresh
    return Plan(writes, accepted, profile, sum(a.fresh.count(b"\n") for a in changing))


def _where(exc: ev.EventError) -> str:
    return _field_text(exc.field, exc.detail)


def _check_part_numbers(parts: Mapping[ev.PartName, str]) -> None:
    """Part numbers of a month must run 1, 2, ... without holes (6.9)."""
    months: dict[tuple[int, int], list[int]] = {}
    for name in parts:
        months.setdefault((name.year, name.month), []).append(name.part)
    for (year, month), numbers in months.items():
        if sorted(numbers) != list(range(1, len(numbers) + 1)):
            path = next(rel for n, rel in parts.items() if (n.year, n.month) == (year, month))
            raise Rejection(
                "E_PATH", f"part numbers of {year:04d}-{month:02d} have a hole", path=path
            )


def _parse_stored(data: bytes, dev: str, rel: str) -> list[tuple[Any, str, int, bool]]:
    out: list[tuple[Any, str, int, bool]] = []
    for number, raw in enumerate(data.split(b"\n")[:-1], start=1):
        try:
            out.append((ev.parse_line(raw, device_id=dev), rel, number, False))
        except ev.EventError:
            raise Rejection(
                "E_SCHEMA", "a stored line is unreadable", path=rel, line=number
            ) from None
    return out


def _check_stream(
    stream: list[tuple[Any, str, int, bool]], dev: str, now_ms: int, limits: ev.Limits
) -> None:
    """Run V07-V09 over the whole device stream. Report the first new line that breaks it."""
    events = [item[0] for item in stream]
    try:
        ev.validate_device_stream(events, dev, received_ms=now_ms, limits=limits)
        return
    except ev.EventError as first:
        error = first
    # Find the shortest prefix that fails: the rules only look back, so failure is monotonic.
    lo, hi = 1, len(events)
    while lo < hi:
        mid = (lo + hi) // 2
        try:
            ev.validate_device_stream(events[:mid], dev, received_ms=now_ms, limits=limits)
            lo = mid + 1
        except ev.EventError as exc:
            error, hi = exc, mid
    _, rel, line_no, _is_new = stream[lo - 1]
    raise Rejection(error.code, _where(error), path=rel, line=line_no)
