"""Deck repository and records repository files (contract 4 and 5).

This module computes and checks every path of the two repositories and reads and writes
the files whose format 4 and 5 fix:

* path rules (4.2): lowercase ASCII ids, ``..``, absolute paths, symbolic links, case
  collisions and Windows reserved names are rejected with ``E_PATH``;
* deck repository (4.1, 4.3): note file paths from ``note_id``, note JSON, collision
  handling with ``salt``, moving a note between decks, ``aliases.json`` (4.4), media names;
* records repository (4.1, 5.1, 5.2): ``course.json``, ``roster.yml`` and the learner folder
  layout, plus the path and file-mode checks of V01 and V03.

Only the standard library is used. ``roster.yml`` is read by a small parser for the YAML
subset the contract uses (see ``Roster.loads``); it is not a YAML parser.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sunreeview import ids
from sunreeview.events import (
    DEFAULT_LIMITS,
    PROFILE_PATH_RE,
    Limits,
    PartName,
    parse_event_path,
    part_file_name,
)
from sunreeview.events import EventError as _EventError
from sunreeview.store import gitattributes
from sunreeview.store.fsutil import replace_file
from sunreeview.store.profile import Profile

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class RepoPathError(ValueError):
    """A path broke the path rules. ``code`` is ``E_PATH`` (or ``E_AUTHOR`` for V02)."""

    def __init__(self, detail: str, *, code: str = "E_PATH") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


class RepoFormatError(ValueError):
    """A repository file is malformed. ``code`` is ``E_SCHEMA`` or ``E_FORMAT``."""

    def __init__(self, detail: str, *, code: str = "E_SCHEMA") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


# ---------------------------------------------------------------------------
# Path rules (contract 4.2, V01, V03)
# ---------------------------------------------------------------------------

MAX_COMPONENT_BYTES = 255
MEDIA_NAME_MAX_BYTES = 120
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_FORBIDDEN_CHARS = frozenset('\\:*?"<>|')
_SHARD_RE = re.compile(r"[a-z2-7]{2}")
_NOTE_FILE_RE = re.compile(r"([a-z2-7]{16})\.json")
LEARNER_FILE_MODE = "100644"


def is_reserved_name(name: str) -> bool:
    """True for a Windows reserved device name, with or without an extension (4.2 rule 3).

    Windows ignores spaces before the dot (``nul .txt``) and treats the superscript digits
    as digits (``COM\u00b2``). The base name is therefore compared after NFKC, casefold and
    stripping trailing spaces.
    """
    base = unicodedata.normalize("NFKC", name.split(".", 1)[0]).rstrip(" ").casefold()
    return base in ids.WINDOWS_RESERVED_NAMES


def _visible(name: str) -> str:
    """Casefold ``name`` without invisible format characters (what git compares on HFS+)."""
    kept = "".join(ch for ch in name if unicodedata.category(ch) != "Cf")
    return unicodedata.normalize("NFKC", kept).casefold()


def is_git_name(name: str) -> bool:
    """True for a path component that git refuses in a tree: ``.git`` in any case, ``git~1``.

    A tree entry with such a name makes ``git add`` fail for the whole repository, and a file
    written below ``.git`` would land in the repository's own metadata folder.
    """
    return _visible(name) in (".git", "git~1")


def check_relpath(rel: str) -> tuple[str, ...]:
    """Check a repository relative path and return its components.

    Rejected: empty paths, absolute paths (leading ``/`` or ``\\``, drive letters),
    backslashes, ``.`` and ``..`` and empty components, control characters, the characters
    ``: * ? " < > |``, names that end in a dot or a space, names over 255 bytes, text that
    is not NFC, Windows reserved names (``con``, ``nul``, ``com1``, with any extension) and
    the names git refuses (``.git`` in any case, ``git~1``).
    """
    if not isinstance(rel, str) or rel == "":
        raise RepoPathError("empty path")
    if rel.startswith(("/", "\\")):
        raise RepoPathError(f"absolute path: {rel!r}")
    if _CONTROL_RE.search(rel):
        raise RepoPathError("path contains a control character")
    try:
        rel.encode("utf-8")
    except UnicodeEncodeError:
        raise RepoPathError("path is not valid UTF-8") from None
    if not unicodedata.is_normalized("NFC", rel):
        raise RepoPathError(f"path is not NFC: {rel!r}")
    parts = tuple(rel.split("/"))
    for part in parts:
        if part in ("", ".", ".."):
            raise RepoPathError(f"path escape or empty component in {rel!r}")
        if any(ch in _FORBIDDEN_CHARS for ch in part):
            raise RepoPathError(f"forbidden character in component {part!r}")
        if part.endswith((".", " ")):
            raise RepoPathError(f"component ends with a dot or a space: {part!r}")
        if len(part.encode("utf-8")) > MAX_COMPONENT_BYTES:
            raise RepoPathError("component is longer than 255 bytes")
        if is_reserved_name(part):
            raise RepoPathError(f"reserved name: {part!r}")
        if is_git_name(part):
            raise RepoPathError(f"git metadata name: {part!r}")
    return parts


def _fold(rel: str) -> str:
    """Case-insensitive, normalisation-insensitive form used to find collisions (M9)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", rel).casefold())


def find_case_collisions(paths: Iterable[str]) -> list[tuple[str, str]]:
    """Return pairs of paths that collide on a case-insensitive file system.

    Two paths collide when they fold to the same text, or when one folds to a directory
    prefix of the other (a file and a folder with the same name). The result is sorted.
    """
    unique = sorted(set(paths))
    by_fold: dict[str, str] = {}
    out: list[tuple[str, str]] = []
    for path in unique:
        key = _fold(path)
        other = by_fold.get(key)
        if other is not None:
            out.append((other, path))
        else:
            by_fold[key] = path
    for path in unique:
        key = _fold(path)
        parts = key.split("/")
        for i in range(1, len(parts)):
            prefix = "/".join(parts[:i])
            holder = by_fold.get(prefix)
            if holder is not None:
                out.append((holder, path))
    return sorted(set(out))


def check_no_case_collisions(paths: Iterable[str]) -> None:
    collisions = find_case_collisions(paths)
    if collisions:
        a, b = collisions[0]
        raise RepoPathError(f"case collision between {a!r} and {b!r}")


def check_learner_change(path: str, mode: str | None, *, author_id: int | str | None = None) -> str:
    """V01, V02 and V03 for one changed path of a learner submission.

    ``mode`` is the git file mode of the new file as text, or ``None`` for a deleted file.
    Only ``100644`` is accepted: deletions, renames-by-delete, executables, symbolic links
    (``120000``) and submodules (``160000``) are ``E_PATH``. The path must be a profile
    file or an event file of a learner folder. If ``author_id`` is given it must equal the
    folder id, otherwise ``E_AUTHOR``. Returns ``"profile"`` or ``"event"``.
    """
    if mode != LEARNER_FILE_MODE:
        raise RepoPathError(f"file mode {mode!r} is not allowed, only {LEARNER_FILE_MODE}")
    if not isinstance(path, str) or _CONTROL_RE.search(path) or ".." in path.split("/"):
        raise RepoPathError(f"invalid path {path!r}")
    match = PROFILE_PATH_RE.fullmatch(path)
    kind = "profile"
    folder_id: str
    if match is not None:
        folder_id = match.group("id")
    else:
        try:
            folder_id = parse_event_path(path).github_id
        except _EventError:
            raise RepoPathError(f"path {path!r} is outside the learner folders") from None
        kind = "event"
    if author_id is not None and str(author_id) != folder_id:
        raise RepoPathError(
            f"path id {folder_id} differs from author id {author_id}", code="E_AUTHOR"
        )
    return kind


def check_learner_changes(
    changes: Iterable[tuple[str, str | None]], *, author_id: int | str
) -> None:
    """Run ``check_learner_change`` on a whole change set and look for case collisions."""
    paths: list[str] = []
    for path, mode in changes:
        check_learner_change(path, mode, author_id=author_id)
        paths.append(path)
    check_no_case_collisions(paths)


# ---------------------------------------------------------------------------
# Path builders
# ---------------------------------------------------------------------------


def _need(pattern: re.Pattern[str], value: object, what: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise RepoPathError(f"invalid {what}: {value!r}")
    return value


def deck_slug_checked(slug: str) -> str:
    _need(ids.DECK_SLUG_RE, slug, "deck_slug")
    if is_reserved_name(slug):
        raise RepoPathError(f"deck_slug {slug!r} is a reserved name")
    return slug


def note_relpath(deck_slug: str, nid: str) -> str:
    """``decks/<deck-slug>/notes/<note_id first 2>/<note_id>.json`` (4.1)."""
    deck_slug_checked(deck_slug)
    _need(ids.NOTE_ID_RE, nid, "note_id")
    return ids.note_relpath(deck_slug, nid)


def parse_note_relpath(rel: str) -> tuple[str, str]:
    """Return ``(deck_slug, note_id)`` of a note file path or raise ``RepoPathError``.

    The shard folder must equal the first two characters of the note_id.
    """
    parts = check_relpath(rel)
    if len(parts) != 5 or parts[0] != "decks" or parts[2] != "notes":
        raise RepoPathError(f"not a note path: {rel!r}")
    slug, shard, name = parts[1], parts[3], parts[4]
    deck_slug_checked(slug)
    match = _NOTE_FILE_RE.fullmatch(name)
    if match is None or _SHARD_RE.fullmatch(shard) is None or match.group(1)[:2] != shard:
        raise RepoPathError(f"note file is not in its shard folder: {rel!r}")
    return slug, match.group(1)


def deck_json_relpath(deck_slug: str) -> str:
    return f"decks/{deck_slug_checked(deck_slug)}/deck.json"


def preset_relpath(preset_id: str) -> str:
    return f"presets/{_need(ids.PRESET_ID_RE, preset_id, 'preset_id')}.json"


NOTETYPE_FILES = ("notetype.json", "style.css")
TEMPLATE_FILES = ("front.html", "back.html", "browser_front.html", "browser_back.html")


def notetype_relpath(notetype_id: str, name: str = "notetype.json") -> str:
    _need(ids.NOTETYPE_ID_RE, notetype_id, "notetype_id")
    if name not in NOTETYPE_FILES:
        raise RepoPathError(f"unknown notetype file {name!r}")
    return f"notetypes/{notetype_id}/{name}"


def template_relpath(notetype_id: str, template_id: str, name: str) -> str:
    _need(ids.NOTETYPE_ID_RE, notetype_id, "notetype_id")
    _need(ids.TEMPLATE_ID_RE, template_id, "template_id")
    if name not in TEMPLATE_FILES:
        raise RepoPathError(f"unknown template file {name!r}")
    return f"notetypes/{notetype_id}/templates/{template_id}/{name}"


def learner_relpath(github_id: int | str) -> str:
    return f"learners/{_need(ids.GITHUB_ID_RE, str(github_id), 'github_id')}"


def profile_relpath(github_id: int | str) -> str:
    return f"{learner_relpath(github_id)}/profile.json"


def device_dir_relpath(github_id: int | str, device_id: str) -> str:
    _need(ids.ANY_DEVICE_ID_RE, device_id, "device_id")
    return f"{learner_relpath(github_id)}/events/{device_id}"


def event_file_relpath(
    github_id: int | str, device_id: str, year: int, month: int, part: int = 1
) -> str:
    """``learners/<id>/events/<device>/<YYYY-MM>[.pN].jsonl`` (4.1, 6.9)."""
    try:
        name = part_file_name(year, month, part)
    except _EventError as exc:
        raise RepoPathError(str(exc)) from None
    rel = f"{device_dir_relpath(github_id, device_id)}/{name}"
    parse_event_path(rel)  # the same expression the validator uses
    return rel


# ---------------------------------------------------------------------------
# Media names (4.2 rule 4)
# ---------------------------------------------------------------------------


def normalize_media_name(name: str) -> str:
    """NFC and lowercase a media file name. Folders and unsafe characters are rejected."""
    if not isinstance(name, str) or name == "":
        raise RepoPathError("empty media name")
    folded = unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).lower())
    if "/" in folded:
        raise RepoPathError(f"media name has a folder part: {name!r}")
    if folded in {".", ".."} or _CONTROL_RE.search(folded) or is_git_name(folded):
        raise RepoPathError(f"unsafe media name: {name!r}")
    if any(ch in _FORBIDDEN_CHARS for ch in folded) or folded.endswith((".", " ")):
        raise RepoPathError(f"unsafe media name: {name!r}")
    try:
        folded.encode("utf-8")
    except UnicodeEncodeError:
        raise RepoPathError("media name is not valid UTF-8") from None
    return folded


def _split_ext(name: str) -> tuple[str, str]:
    stem, dot, ext = name.rpartition(".")
    if not dot or stem == "":
        return name, ""
    return stem, "." + ext


def _suffixed(name: str, data: bytes) -> str:
    """``stem-<sha1 first 8>.ext``, with the stem cut so the whole name fits in 120 bytes."""
    digest = hashlib.sha1(data, usedforsecurity=False).hexdigest()[:8]
    stem, ext = _split_ext(name)
    room = MEDIA_NAME_MAX_BYTES - len(f"-{digest}{ext}".encode())
    stem_bytes = stem.encode("utf-8")[: max(room, 1)]
    stem = stem_bytes.decode("utf-8", errors="ignore").rstrip(". ")
    return f"{stem or 'media'}-{digest}{ext}"


def plan_media_names(items: Sequence[tuple[str, bytes]]) -> dict[str, str]:
    """Map original media names to their stored names (4.2 rule 4).

    Names are NFC and lowercase. One rule decides which names clash: the fold of
    ``find_case_collisions`` (NFC, casefold, NFC). Names with the same fold are one group,
    so ``\u00df.png`` and ``ss.png`` are in one group although ``str.lower`` keeps them apart
    (CI-52). If a group holds several contents, every file in it gets
    ``stem-<sha1 first 8>.ext`` (sha1 of the file content), so the result does not depend on
    the order of ``items``. Files of one group with the same content share one stored file,
    named by the smallest normalised name of the group for that content. A name over
    120 bytes or a Windows reserved name also gets the suffix. The hash is taken over content
    because the contract does not say. No two stored names may share a fold.
    """
    folds: dict[str, str] = {}
    sha1_of: dict[str, str] = {}
    data_of: dict[str, bytes] = {}
    group_contents: dict[str, set[str]] = {}
    group_unsafe: dict[str, bool] = {}
    canonical: dict[tuple[str, str], str] = {}
    for original, data in items:
        sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()
        if sha1_of.setdefault(original, sha1) != sha1:
            raise RepoPathError(f"media name {original!r} is given twice with different content")
        if original in data_of:
            continue
        data_of[original] = data
        norm = normalize_media_name(original)
        fold = _fold(norm)
        folds[original] = fold
        group_contents.setdefault(fold, set()).add(sha1)
        if len(norm.encode("utf-8")) > MEDIA_NAME_MAX_BYTES or is_reserved_name(norm):
            group_unsafe[fold] = True
        best = canonical.get((fold, sha1))
        if best is None or norm < best:
            canonical[(fold, sha1)] = norm
    out: dict[str, str] = {}
    for original in data_of:
        fold = folds[original]
        name = canonical[(fold, sha1_of[original])]
        if len(group_contents[fold]) > 1 or group_unsafe.get(fold, False):
            out[original] = _suffixed(name, data_of[original])
        else:
            out[original] = name
    owners: dict[str, tuple[str, str]] = {}
    for original, stored in out.items():
        key = _fold(stored)
        owner = owners.setdefault(key, (stored, sha1_of[original]))
        if owner[0] != stored:
            raise RepoPathError(f"media names {owner[0]!r} and {stored!r} differ only in case")
        if owner[1] != sha1_of[original]:
            raise RepoPathError(f"media name {stored!r} is taken by different content")
    return out


def media_relpath(stored_name: str) -> str:
    """``media/<name>`` for a name from ``plan_media_names``."""
    if normalize_media_name(stored_name) != stored_name:
        raise RepoPathError(f"media name is not normalised: {stored_name!r}")
    if len(stored_name.encode("utf-8")) > MEDIA_NAME_MAX_BYTES:
        raise RepoPathError("media name is longer than 120 bytes")
    rel = f"media/{stored_name}"
    check_relpath(rel)
    return rel


# ---------------------------------------------------------------------------
# JSON helpers
# ---------------------------------------------------------------------------


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise RepoFormatError(f"duplicate key {key!r}")
        out[key] = value
    return out


def _no_constants(name: str) -> Any:
    raise RepoFormatError(f"invalid JSON constant {name}")


def _load_json(raw: str | bytes, what: str) -> Any:
    if isinstance(raw, bytes):
        if raw.startswith(b"\xef\xbb\xbf"):
            raise RepoFormatError(f"{what} starts with a byte order mark")
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise RepoFormatError(f"{what} is not valid UTF-8") from None
    try:
        return json.loads(raw, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except RepoFormatError:
        raise
    except (ValueError, RecursionError) as exc:
        raise RepoFormatError(f"{what} is not valid JSON: {exc}") from exc


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_keys(
    obj: object, what: str, keys: Sequence[str], strict: bool, *, optional: Sequence[str] = ()
) -> Mapping[str, Any]:
    if not isinstance(obj, dict):
        raise RepoFormatError(f"{what} must be an object")
    missing = [k for k in keys if k not in obj and k not in optional]
    if missing:
        raise RepoFormatError(f"{what} is missing keys {missing}")
    if strict:
        unknown = sorted(set(obj) - set(keys))
        if unknown:
            raise RepoFormatError(f"{what} has unknown keys {unknown}")
    return obj


def _text_ok(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


# ---------------------------------------------------------------------------
# Note files (4.3)
# ---------------------------------------------------------------------------

NOTE_FORMAT_VERSION = 1
NOTE_KEYS = ("format_version", "note_id", "anki_guid", "notetype", "pos", "fields", "tags")
_TAG_BAD_RE = re.compile(r"\s")


@dataclass(frozen=True, slots=True)
class Note:
    """A note file. ``fields`` maps field_id to a one-line string, ``tags`` is a set."""

    note_id: str
    anki_guid: str
    notetype: str
    pos: int
    fields: Mapping[str, str]
    tags: tuple[str, ...] = ()
    format_version: int = NOTE_FORMAT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": self.format_version,
            "note_id": self.note_id,
            "anki_guid": self.anki_guid,
            "notetype": self.notetype,
            "pos": self.pos,
            "fields": dict(sorted(self.fields.items())),
            "tags": sorted(set(self.tags)),
        }

    def dumps(self) -> str:
        """Canonical text: sorted keys, 2-space indent, one line per field, tags inline."""
        data = self.to_dict()
        Note.from_dict(data)
        lines = ["{"]
        keys = sorted(data)
        for i, key in enumerate(keys):
            value = data[key]
            comma = "," if i < len(keys) - 1 else ""
            name = json.dumps(key, ensure_ascii=False)
            if key == "fields" and value:
                inner = ",\n".join(
                    f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}"
                    for k, v in value.items()
                )
                lines.append(f"  {name}: {{\n{inner}\n  }}{comma}")
            else:
                lines.append(f"  {name}: {json.dumps(value, ensure_ascii=False)}{comma}")
        lines.append("}")
        return "\n".join(lines) + "\n"

    @classmethod
    def from_dict(cls, data: object, *, strict: bool = True) -> Note:
        top = _check_keys(data, "note", NOTE_KEYS, strict)
        version = top["format_version"]
        if not _is_int(version) or version != NOTE_FORMAT_VERSION:
            raise RepoFormatError(
                f"note format_version must be {NOTE_FORMAT_VERSION}", code="E_FORMAT"
            )
        nid = top["note_id"]
        if not isinstance(nid, str) or ids.NOTE_ID_RE.fullmatch(nid) is None:
            raise RepoFormatError(f"invalid note_id {nid!r}")
        guid = top["anki_guid"]
        problem = ids.guid_problem(guid)
        if problem is not None:
            raise RepoFormatError(f"anki_guid: {problem}")
        ntid = top["notetype"]
        if not isinstance(ntid, str) or ids.NOTETYPE_ID_RE.fullmatch(ntid) is None:
            raise RepoFormatError(f"invalid notetype {ntid!r}")
        pos = top["pos"]
        if not _is_int(pos) or not 0 <= pos <= 2**53 - 1:
            raise RepoFormatError("pos must be a non-negative integer")
        raw_fields = top["fields"]
        if not isinstance(raw_fields, dict):
            raise RepoFormatError("fields must be an object")
        for fid, text in raw_fields.items():
            if ids.FIELD_ID_RE.fullmatch(fid) is None:
                raise RepoFormatError(f"invalid field_id {fid!r}")
            if not isinstance(text, str) or not _text_ok(text):
                raise RepoFormatError(f"field {fid} must be a string")
        raw_tags = top["tags"]
        if not isinstance(raw_tags, list):
            raise RepoFormatError("tags must be a list")
        for tag in raw_tags:
            if (
                not isinstance(tag, str)
                or tag == ""
                or _TAG_BAD_RE.search(tag)
                or not _text_ok(tag)
            ):
                raise RepoFormatError(f"invalid tag {tag!r}")
        return cls(
            note_id=nid,
            anki_guid=guid,
            notetype=ntid,
            pos=pos,
            fields=dict(sorted(raw_fields.items())),
            tags=tuple(sorted(set(raw_tags))),
        )

    @classmethod
    def loads(cls, raw: str | bytes, *, strict: bool = True) -> Note:
        return cls.from_dict(_load_json(raw, "note file"), strict=strict)


@dataclass(slots=True)
class NoteIndex:
    """Every note file of a deck repository: id to record and id to relative path."""

    records: dict[str, ids.NoteRecord] = field(default_factory=dict)
    paths: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PutResult:
    note_id: str
    relpath: str
    salt: int
    created: bool
    guid: str
    guid_replaced: bool


# ---------------------------------------------------------------------------
# Safe file access
# ---------------------------------------------------------------------------


class RepoRoot:
    """A repository directory with symlink-safe, escape-safe file access.

    Every method takes a ``/`` separated path relative to the root. A path is refused when
    it fails ``check_relpath``, when any existing component is a symbolic link, or when a
    component differs from an existing entry only by case (so a case-insensitive file
    system cannot merge two names).
    """

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(os.path.realpath(root))
        if not self.root.is_dir():
            raise RepoPathError(f"repository root is not a directory: {root}")

    def resolve(self, rel: str, *, create_parents: bool = False) -> Path:
        parts = check_relpath(rel)
        current = self.root
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            exact = False
            if current.is_dir() and not current.is_symlink():
                for entry in os.listdir(current):
                    if entry == part:
                        exact = True
                    elif _fold(entry) == _fold(part):
                        raise RepoPathError(f"case collision: {part!r} and {entry!r}")
            nxt = current / part
            if exact:
                info = os.lstat(nxt)
                if stat.S_ISLNK(info.st_mode):
                    raise RepoPathError(f"symbolic link in path: {rel!r}")
                if not last and not stat.S_ISDIR(info.st_mode):
                    raise RepoPathError(f"{part!r} is not a directory in {rel!r}")
            elif create_parents and not last:
                os.mkdir(nxt)
            current = nxt
        if os.path.commonpath([self.root, current]) != str(self.root):  # pragma: no cover
            raise RepoPathError(f"path leaves the repository: {rel!r}")
        return current

    def exists(self, rel: str) -> bool:
        return os.path.lexists(self.resolve(rel))

    def read_bytes(self, rel: str) -> bytes:
        path = self.resolve(rel)
        if not stat.S_ISREG(os.lstat(path).st_mode):
            raise RepoPathError(f"not a regular file: {rel!r}")
        return path.read_bytes()

    def write_bytes(self, rel: str, data: bytes) -> Path:
        """Write atomically (temporary file and rename). Parent folders are created."""
        path = self.resolve(rel, create_parents=True)
        if os.path.lexists(path) and not stat.S_ISREG(os.lstat(path).st_mode):
            raise RepoPathError(f"refusing to overwrite a non-regular file: {rel!r}")
        tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
        try:
            with open(tmp, "xb") as handle:
                handle.write(data)
            replace_file(tmp, path)
        finally:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        return path

    def remove(self, rel: str) -> None:
        path = self.resolve(rel)
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode):
            raise RepoPathError(f"not a regular file: {rel!r}")
        os.unlink(path)

    def list_dir(self, rel: str) -> list[str]:
        """Sorted entry names of a folder (empty when it does not exist)."""
        path = self.resolve(rel)
        if not os.path.lexists(path):
            return []
        if not stat.S_ISDIR(os.lstat(path).st_mode):
            raise RepoPathError(f"not a folder: {rel!r}")
        return sorted(os.listdir(path))


# ---------------------------------------------------------------------------
# Deck repository
# ---------------------------------------------------------------------------

ALIASES_RELPATH = "aliases.json"


Problem = Callable[[str, Exception | None], None]
"""Receives a problem message and the exception behind it, if any."""


class ContentRepo(RepoRoot):
    """A deck repository (contract 4.1): notes, ``aliases.json`` and their rules."""

    # -- aliases (4.4) ----------------------------------------------------

    def aliases(self) -> ids.Aliases:
        """Read ``aliases.json``. A missing file means no aliases."""
        if not self.exists(ALIASES_RELPATH):
            return ids.Aliases.empty()
        return ids.Aliases.loads(self.read_bytes(ALIASES_RELPATH))

    def write_aliases(self, aliases: ids.Aliases) -> None:
        self.write_bytes(ALIASES_RELPATH, aliases.dumps().encode("utf-8"))

    def resolve_cards(self, keys: Iterable[str]) -> dict[str, str]:
        """Follow ``aliases.json`` for each card_key. Event files are never rewritten (4.4)."""
        aliases = self.aliases()
        return {key: aliases.resolve_card(key) for key in keys}

    # -- notes (4.3) ------------------------------------------------------

    def note_path(self, deck_slug: str, nid: str) -> Path:
        return self.resolve(note_relpath(deck_slug, nid))

    def _walk_notes(self, problem: Problem) -> Iterator[tuple[str, str, Note]]:
        def names(rel: str) -> list[str]:
            try:
                return self.list_dir(rel)
            except RepoPathError as exc:
                problem(f"{rel}: {exc.detail}", exc)
                return []

        def is_dir(rel: str) -> bool:
            try:
                found = stat.S_ISDIR(os.lstat(self.resolve(rel)).st_mode)
            except RepoPathError as exc:
                problem(f"{rel}: {exc.detail}", exc)
                return False
            if not found:
                problem(f"{rel}: not a folder", None)
            return found

        for deck in names("decks"):
            deck_rel = f"decks/{deck}"
            try:
                deck_slug_checked(deck)
            except RepoPathError as exc:
                problem(f"{deck_rel}: {exc.detail}", exc)
                continue
            if not is_dir(deck_rel):
                continue
            for shard in names(f"{deck_rel}/notes"):
                shard_rel = f"{deck_rel}/notes/{shard}"
                if _SHARD_RE.fullmatch(shard) is None:
                    problem(f"{shard_rel}: not a shard folder", None)
                    continue
                if not is_dir(shard_rel):
                    continue
                for name in names(shard_rel):
                    rel = f"{shard_rel}/{name}"
                    try:
                        slug, nid = parse_note_relpath(rel)
                        if not stat.S_ISREG(os.lstat(self.resolve(rel)).st_mode):
                            raise RepoPathError(f"not a regular file: {rel!r}")
                        note = Note.loads(self.read_bytes(rel))
                        if note.note_id != nid:
                            raise RepoFormatError(f"note_id {note.note_id} differs from file name")
                    except (RepoPathError, RepoFormatError, ids.IdError) as exc:
                        problem(f"{rel}: {exc}", exc)
                        continue
                    yield slug, rel, note

    def scan_notes(self) -> NoteIndex:
        """Read every note file. The first problem raises; a note_id in two decks is a problem."""

        def fail(message: str, exc: Exception | None) -> None:
            if isinstance(exc, RepoPathError | RepoFormatError):
                raise exc
            raise RepoFormatError(message)

        return self._index(self._walk_notes(fail), fail)

    @staticmethod
    def _index(walk: Iterable[tuple[str, str, Note]], problem: Callable[[str], None]) -> NoteIndex:
        index = NoteIndex()
        for _slug, rel, note in walk:
            if note.note_id in index.paths:
                problem(
                    f"{rel}: note_id {note.note_id} also exists at {index.paths[note.note_id]}",
                    None,
                )
                continue
            index.records[note.note_id] = ids.NoteRecord(note.anki_guid, note.notetype)
            index.paths[note.note_id] = rel
        return index

    def put_note(
        self,
        deck_slug: str,
        *,
        guid: str,
        notetype: str,
        fields: Mapping[str, str],
        tags: Iterable[str] = (),
        pos: int = 0,
        update: bool = False,
        index: NoteIndex | None = None,
        hash_fn: ids.HashFn | None = None,
        rand_u64: int | None = None,
    ) -> PutResult:
        """Add a note, or find the note that already has this guid and notetype.

        The note_id comes from the guid with the ``salt`` rule of 4.3, so importing the same
        input twice gives the same files. An unusable guid (empty, over 255 bytes, invalid
        UTF-8) is replaced by a fresh one (``guid_replaced``). A note that already exists is
        left alone, even in another deck, unless ``update`` is true; then its file is
        rewritten in place. Pass an ``index`` to avoid scanning the repository each time;
        it is updated in place.
        """
        deck_slug_checked(deck_slug)
        usable, replaced = ids.sanitize_guid(guid, rand_u64)
        idx = index if index is not None else self.scan_notes()
        kwargs: dict[str, Any] = {} if hash_fn is None else {"hash_fn": hash_fn}
        nid, salt = ids.allocate_note_id(usable, notetype, idx.records, **kwargs)
        note = Note(nid, usable, notetype, pos, dict(fields), tuple(tags))
        text = note.dumps().encode("utf-8")
        existing_rel = idx.paths.get(nid)
        if existing_rel is not None:
            if update:
                self.write_bytes(existing_rel, text)
            return PutResult(nid, existing_rel, salt, False, usable, replaced)
        rel = note_relpath(deck_slug, nid)
        if self.exists(rel):  # pragma: no cover - the index would have found it
            raise RepoFormatError(f"{rel} exists but is not in the index")
        self.write_bytes(rel, text)
        idx.records[nid] = ids.NoteRecord(usable, notetype)
        idx.paths[nid] = rel
        return PutResult(nid, rel, salt, True, usable, replaced)

    def read_note(self, rel: str) -> Note:
        _slug, nid = parse_note_relpath(rel)
        note = Note.loads(self.read_bytes(rel))
        if note.note_id != nid:
            raise RepoFormatError(f"note_id {note.note_id} differs from file name {nid}")
        return note

    def move_note(self, nid: str, to_deck: str, *, index: NoteIndex | None = None) -> str:
        """Move a note file to another deck. The note_id and the file content stay the same."""
        deck_slug_checked(to_deck)
        idx = index if index is not None else self.scan_notes()
        old = idx.paths.get(nid)
        if old is None:
            raise RepoFormatError(f"no note with note_id {nid}")
        new = note_relpath(to_deck, nid)
        if new == old:
            return old
        if self.exists(new):
            raise RepoFormatError(f"{new} already exists")
        self.write_bytes(new, self.read_bytes(old))
        self.remove(old)
        shard_dir = old.rsplit("/", 1)[0]
        if not self.list_dir(shard_dir):
            os.rmdir(self.resolve(shard_dir))
        idx.paths[nid] = new
        return new

    # -- whole tree check -------------------------------------------------

    def check_tree(self) -> list[str]:
        """Return every path problem of the working tree (empty means clean).

        Looks at all files except ``.git``: symbolic links, unsafe names, case collisions,
        note files in the wrong shard or with a wrong note_id, a note_id used twice, and
        media names that are not NFC lowercase within 120 bytes.
        """
        problems: list[str] = []
        files: list[str] = []
        stack = [""]
        while stack:
            rel_dir = stack.pop()
            base = self.root / rel_dir if rel_dir else self.root
            for entry in sorted(os.listdir(base)):
                rel = f"{rel_dir}/{entry}" if rel_dir else entry
                if rel == ".git":
                    continue
                try:
                    check_relpath(rel)
                except RepoPathError as exc:
                    problems.append(f"{rel}: {exc.detail}")
                    continue
                info = os.lstat(base / entry)
                if stat.S_ISLNK(info.st_mode):
                    problems.append(f"{rel}: symbolic link")
                elif stat.S_ISDIR(info.st_mode):
                    stack.append(rel)
                elif stat.S_ISREG(info.st_mode):
                    files.append(rel)
                else:
                    problems.append(f"{rel}: not a regular file")
        for a, b in find_case_collisions(files):
            problems.append(f"case collision: {a} and {b}")
        for rel in files:
            if rel.startswith("media/"):
                name = rel[len("media/") :]
                try:
                    ok = normalize_media_name(name) == name and "/" not in name
                except RepoPathError:
                    ok = False
                if not ok or len(name.encode("utf-8")) > MEDIA_NAME_MAX_BYTES:
                    problems.append(f"{rel}: media name is not NFC lowercase within 120 bytes")

        def sink(message: str, _exc: Exception | None) -> None:
            problems.append(message)

        self._index(self._walk_notes(sink), sink)
        return sorted(set(problems))


# ---------------------------------------------------------------------------
# course.json (5.1)
# ---------------------------------------------------------------------------

COURSE_FORMAT_VERSION = 1
TRANSPORTS = ("unset", "relay", "pr")
ENROLLMENT_MODES = ("pending", "closed", "open")
DECK_VISIBILITIES = ("public", "private")
COURSE_ID_RE = re.compile(r"[a-z2-7]{12}")
MIN_CONSENT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[a-z]")
SEMVER_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
RECORDS_REPO_RE = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
HISTORY_PURGE_RE = re.compile(r"[a-z_]{1,32}")
_REF_RE = re.compile(r"[A-Za-z0-9._/-]{1,200}")
_COURSE_KEYS = (
    "format_version",
    "course_id",
    "title",
    "transport",
    "relay_url",
    "records_repo",
    "deck_repos",
    "enrollment_mode",
    "join_public_key",
    "v_max",
    "min_app",
    "min_consent",
    "stale_days",
    "merge_interval_s",
    "limits",
    "retention",
)
_COURSE_OPTIONAL_KEYS = ("join_public_key",)
"""Keys a ``course.json`` may lack (written before the 2026-12-18 decision). Read as ``null``."""
JOIN_PUBLIC_KEY_RE = re.compile(r"[0-9a-f]{64}")
_LIMIT_KEYS = (
    "line_bytes",
    "part_bytes",
    "profile_bytes",
    "devices",
    "submit_lines",
    "submit_bytes",
    "learner_bytes",
    "pending_bytes",
    "ts_future_ms",
)
_DECK_REPO_KEYS = ("url", "visibility", "ref")
_RETENTION_KEYS = ("erasure_sla_days", "history_purge")


@dataclass(frozen=True, slots=True)
class DeckRepoRef:
    url: str
    visibility: str
    ref: str


@dataclass(frozen=True, slots=True)
class CourseLimits:
    """The ``limits`` object of ``course.json`` (11.3). Names follow the JSON keys."""

    line_bytes: int = DEFAULT_LIMITS.line_bytes
    part_bytes: int = DEFAULT_LIMITS.part_bytes
    profile_bytes: int = DEFAULT_LIMITS.profile_bytes
    devices: int = DEFAULT_LIMITS.devices_per_learner
    submit_lines: int = DEFAULT_LIMITS.submit_lines
    submit_bytes: int = DEFAULT_LIMITS.submit_bytes
    learner_bytes: int = DEFAULT_LIMITS.learner_bytes
    pending_bytes: int = DEFAULT_LIMITS.pending_branch_bytes
    ts_future_ms: int = DEFAULT_LIMITS.ts_future_ms

    def to_event_limits(self) -> Limits:
        """The same numbers under the names ``sunreeview.events.Limits`` uses."""
        return Limits(
            line_bytes=self.line_bytes,
            part_bytes=self.part_bytes,
            profile_bytes=self.profile_bytes,
            devices_per_learner=self.devices,
            submit_lines=self.submit_lines,
            submit_bytes=self.submit_bytes,
            learner_bytes=self.learner_bytes,
            pending_branch_bytes=self.pending_bytes,
            ts_future_ms=self.ts_future_ms,
        )


@dataclass(frozen=True, slots=True)
class Retention:
    erasure_sla_days: int | None = None
    history_purge: str = "undecided"


@dataclass(frozen=True, slots=True)
class Course:
    """A parsed ``course.json``. The validator reads only the copy on ``main`` (5.1)."""

    course_id: str
    title: str
    transport: str
    relay_url: str | None
    records_repo: str | None
    deck_repos: tuple[DeckRepoRef, ...]
    enrollment_mode: str
    v_max: int
    min_app: str
    min_consent: str
    stale_days: int
    merge_interval_s: int
    limits: CourseLimits = field(default_factory=CourseLimits)
    retention: Retention = field(default_factory=Retention)
    format_version: int = COURSE_FORMAT_VERSION
    join_public_key: str | None = None
    """Hex Ed25519 public key of the join code (2026-12-18 decision). Public, not a secret."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": self.format_version,
            "course_id": self.course_id,
            "title": self.title,
            "transport": self.transport,
            "relay_url": self.relay_url,
            "records_repo": self.records_repo,
            "deck_repos": [
                {"url": d.url, "visibility": d.visibility, "ref": d.ref} for d in self.deck_repos
            ],
            "enrollment_mode": self.enrollment_mode,
            "join_public_key": self.join_public_key,
            "v_max": self.v_max,
            "min_app": self.min_app,
            "min_consent": self.min_consent,
            "stale_days": self.stale_days,
            "merge_interval_s": self.merge_interval_s,
            "limits": {k: getattr(self.limits, k) for k in _LIMIT_KEYS},
            "retention": {
                "erasure_sla_days": self.retention.erasure_sla_days,
                "history_purge": self.retention.history_purge,
            },
        }

    def dumps(self) -> str:
        data = self.to_dict()
        Course.from_dict(data)
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"

    def check_versions(self, event_v: int, format_version: int) -> None:
        """V14: ``v`` at most ``v_max`` and the same ``format_version``; else ``E_FORMAT``."""
        if event_v > self.v_max:
            raise RepoFormatError(f"v {event_v} is above v_max {self.v_max}", code="E_FORMAT")
        if format_version != self.format_version:
            raise RepoFormatError(
                f"format_version {format_version} differs from {self.format_version}",
                code="E_FORMAT",
            )

    @classmethod
    def from_dict(cls, data: object, *, strict: bool = True) -> Course:
        """Validate a decoded ``course.json``. ``strict`` rejects unknown keys."""
        top = _check_keys(data, "course.json", _COURSE_KEYS, strict, optional=_COURSE_OPTIONAL_KEYS)
        version = top["format_version"]
        if not _is_int(version) or version != COURSE_FORMAT_VERSION:
            raise RepoFormatError(
                f"format_version must be {COURSE_FORMAT_VERSION}", code="E_FORMAT"
            )
        course_id = _regex(top["course_id"], COURSE_ID_RE, "course_id")
        title = top["title"]
        if not isinstance(title, str) or title == "" or not _text_ok(title):
            raise RepoFormatError("title must be a non-empty string")
        transport = _choice(top["transport"], TRANSPORTS, "transport")
        relay_url, records_repo = top["relay_url"], top["records_repo"]
        if transport == "relay":
            if records_repo is not None:
                raise RepoFormatError("records_repo must be null when transport is relay")
            relay_url = _https_url(relay_url, "relay_url")
        elif transport == "pr":
            if relay_url is not None:
                raise RepoFormatError("relay_url must be null when transport is pr")
            records_repo = _regex(records_repo, RECORDS_REPO_RE, "records_repo")
            if ".." in records_repo:
                raise RepoFormatError("records_repo must not contain '..'")
        elif relay_url is not None or records_repo is not None:
            raise RepoFormatError("relay_url and records_repo must be null when transport is unset")
        raw_repos = top["deck_repos"]
        if not isinstance(raw_repos, list):
            raise RepoFormatError("deck_repos must be a list")
        repos: list[DeckRepoRef] = []
        for entry in raw_repos:
            d = _check_keys(entry, "deck_repos[]", _DECK_REPO_KEYS, strict)
            ref = _regex(d["ref"], _REF_RE, "deck_repos[].ref")
            if ".." in ref or ref.startswith(("/", "-")):
                raise RepoFormatError("deck_repos[].ref is not a safe ref name")
            repos.append(
                DeckRepoRef(
                    _https_url(d["url"], "deck_repos[].url"),
                    _choice(d["visibility"], DECK_VISIBILITIES, "deck_repos[].visibility"),
                    ref,
                )
            )
        raw_limits = _check_keys(top["limits"], "limits", _LIMIT_KEYS, strict)
        limits = CourseLimits(**{k: _pos_int(raw_limits[k], f"limits.{k}") for k in _LIMIT_KEYS})
        raw_ret = _check_keys(top["retention"], "retention", _RETENTION_KEYS, strict)
        sla = raw_ret["erasure_sla_days"]
        if sla is not None:
            sla = _pos_int(sla, "retention.erasure_sla_days")
        purge = _regex(raw_ret["history_purge"], HISTORY_PURGE_RE, "retention.history_purge")
        mode = _choice(top["enrollment_mode"], ENROLLMENT_MODES, "enrollment_mode")
        join_key = top.get("join_public_key")
        if join_key is not None:
            join_key = _regex(join_key, JOIN_PUBLIC_KEY_RE, "join_public_key")
        if mode == "open" and join_key is None:
            raise RepoFormatError("enrollment_mode open needs join_public_key")
        return cls(
            course_id=course_id,
            title=title,
            transport=transport,
            relay_url=relay_url,
            records_repo=records_repo,
            deck_repos=tuple(repos),
            join_public_key=join_key,
            enrollment_mode=mode,
            v_max=_pos_int(top["v_max"], "v_max"),
            min_app=_regex(top["min_app"], SEMVER_RE, "min_app"),
            min_consent=_regex(top["min_consent"], MIN_CONSENT_RE, "min_consent"),
            stale_days=_pos_int(top["stale_days"], "stale_days"),
            merge_interval_s=_pos_int(top["merge_interval_s"], "merge_interval_s"),
            limits=limits,
            retention=Retention(sla, purge),
        )

    @classmethod
    def loads(cls, raw: str | bytes, *, strict: bool = True) -> Course:
        return cls.from_dict(_load_json(raw, "course.json"), strict=strict)


def _regex(value: object, pattern: re.Pattern[str], name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise RepoFormatError(f"{name} is invalid: {value!r}")
    return value


def _choice(value: object, allowed: Sequence[str], name: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise RepoFormatError(f"{name} must be one of {list(allowed)}")
    return value


def _pos_int(value: object, name: str) -> int:
    if not _is_int(value) or not isinstance(value, int) or not 1 <= value <= 2**53 - 1:
        raise RepoFormatError(f"{name} must be a positive integer")
    return value


def _https_url(value: object, name: str) -> str:
    if not isinstance(value, str) or _CONTROL_RE.search(value) or " " in value:
        raise RepoFormatError(f"{name} must be an https URL")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise RepoFormatError(f"{name} must be an https URL without credentials")
    return value


# ---------------------------------------------------------------------------
# roster.yml (5.2)
# ---------------------------------------------------------------------------

ROSTER_FORMAT_VERSION = 1
ROSTER_STATUSES = ("active", "paused", "erased")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_KV_RE = re.compile(r"([a-z_]+):(?: +(.*))?")
_ROSTER_ITEM_KEYS = ("github_id", "enrolled", "status", "erased_at")


@dataclass(frozen=True, slots=True)
class RosterEntry:
    github_id: int
    enrolled: date
    status: str
    erased_at: date | None = None


@dataclass(frozen=True, slots=True)
class Roster:
    """The registered learners of ``roster.yml``. The operator is the only writer."""

    learners: tuple[RosterEntry, ...] = ()
    format_version: int = ROSTER_FORMAT_VERSION

    def get(self, github_id: int | str) -> RosterEntry | None:
        gid = int(github_id)
        for entry in self.learners:
            if entry.github_id == gid:
                return entry
        return None

    def status(self, github_id: int | str) -> str | None:
        """The status, or ``None`` when the id is not on the roster (pending approval)."""
        entry = self.get(github_id)
        return None if entry is None else entry.status

    def with_status(
        self, github_id: int | str, status: str, *, on: date, enrolled: date | None = None
    ) -> Roster:
        """Return a roster with ``status`` set. ``erased`` records ``erased_at = on``.

        A new learner needs ``enrolled``. Setting any other status clears ``erased_at``,
        which is what the operator does when a learner rejoins after an erasure (10.5).
        """
        if status not in ROSTER_STATUSES:
            raise RepoFormatError(f"unknown roster status {status!r}")
        gid = int(github_id)
        if ids.GITHUB_ID_RE.fullmatch(str(gid)) is None:
            raise RepoFormatError(f"invalid github_id {github_id!r}")
        erased_at = on if status == "erased" else None
        entries: list[RosterEntry] = []
        found = False
        for entry in self.learners:
            if entry.github_id == gid:
                found = True
                entry = replace(entry, status=status, erased_at=erased_at)
            entries.append(entry)
        if not found:
            if enrolled is None:
                raise RepoFormatError("a new roster entry needs an enrolled date")
            entries.append(RosterEntry(gid, enrolled, status, erased_at))
        return Roster(tuple(entries), self.format_version)

    def dumps(self) -> str:
        lines = [f"format_version: {self.format_version}"]
        if not self.learners:
            lines.append("learners: []")
        else:
            lines.append("learners:")
            for e in self.learners:
                lines.append(f"  - github_id: {e.github_id}")
                lines.append(f"    enrolled: {e.enrolled.isoformat()}")
                lines.append(f"    status: {e.status}")
                if e.erased_at is not None:
                    lines.append(f"    erased_at: {e.erased_at.isoformat()}")
        return "\n".join(lines) + "\n"

    @classmethod
    def loads(cls, raw: str | bytes) -> Roster:
        """Read ``roster.yml``. Only the subset of YAML that the contract uses is accepted.

        Accepted: ``#`` comments, blank lines, a top-level ``format_version: 1``, and
        ``learners:`` followed by a block list of mappings (or ``learners: []``). Each
        mapping has ``github_id`` (integer), ``enrolled`` (``YYYY-MM-DD``), ``status``
        (``active``, ``paused`` or ``erased``) and optionally ``erased_at``. Scalars are
        plain, unquoted words. Tabs, CR, quotes, anchors, flow collections, multiple
        documents, unknown keys, duplicate keys and duplicate ``github_id`` values are
        errors, so a roster that this reader does not fully understand fails closed.
        """
        if isinstance(raw, bytes):
            if raw.startswith(b"\xef\xbb\xbf"):
                raise RepoFormatError("roster.yml starts with a byte order mark")
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise RepoFormatError("roster.yml is not valid UTF-8") from None
        else:
            text = raw
        if "\r" in text or "\t" in text:
            raise RepoFormatError("roster.yml must not contain CR or tab characters")
        return _parse_roster(text)


def _strip_comment(line: str) -> str:
    match = re.search(r"(?:^|\s)#", line)
    return (line[: match.start()] if match else line).rstrip()


def _parse_roster(text: str) -> Roster:
    version: int | None = None
    learners: list[dict[str, str]] | None = None
    in_items = False
    dash_indent: int | None = None
    current: dict[str, str] | None = None

    def kv(body: str, no: int) -> tuple[str, str]:
        match = _KV_RE.fullmatch(body)
        if match is None or match.group(2) is None or match.group(2) == "":
            raise RepoFormatError(f"roster.yml line {no}: expected 'key: value'")
        return match.group(1), match.group(2).strip()

    def put(target: dict[str, str], body: str, no: int) -> None:
        key, value = kv(body, no)
        if key not in _ROSTER_ITEM_KEYS:
            raise RepoFormatError(f"roster.yml line {no}: unknown key {key!r}")
        if key in target:
            raise RepoFormatError(f"roster.yml line {no}: duplicate key {key!r}")
        target[key] = value

    for no, raw_line in enumerate(text.split("\n"), start=1):
        line = _strip_comment(raw_line)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        body = line.lstrip(" ")
        if indent == 0 and not body.startswith("- "):
            in_items = False
            current = None
            match = _KV_RE.fullmatch(body)
            if match is None:
                raise RepoFormatError(f"roster.yml line {no}: unsupported syntax {body!r}")
            key, value = match.group(1), (match.group(2) or "").strip()
            if key == "format_version":
                if version is not None:
                    raise RepoFormatError(f"roster.yml line {no}: duplicate format_version")
                if value != str(ROSTER_FORMAT_VERSION):
                    raise RepoFormatError(
                        f"roster.yml format_version must be {ROSTER_FORMAT_VERSION}",
                        code="E_FORMAT",
                    )
                version = ROSTER_FORMAT_VERSION
            elif key == "learners":
                if learners is not None:
                    raise RepoFormatError(f"roster.yml line {no}: duplicate learners")
                learners = []
                if value == "":
                    in_items = True
                elif value != "[]":
                    raise RepoFormatError(f"roster.yml line {no}: learners must be a block list")
            else:
                raise RepoFormatError(f"roster.yml line {no}: unknown top-level key {key!r}")
            continue
        if not in_items or learners is None:
            raise RepoFormatError(f"roster.yml line {no}: unexpected indented line")
        if body.startswith("- "):
            if dash_indent is None:
                dash_indent = indent
            elif indent != dash_indent:
                raise RepoFormatError(f"roster.yml line {no}: inconsistent list indentation")
            rest = body[2:]
            if len(rest) - len(rest.lstrip(" ")) != 0:
                raise RepoFormatError(f"roster.yml line {no}: use one space after '-'")
            current = {}
            learners.append(current)
            put(current, rest, no)
        else:
            if current is None or dash_indent is None or indent != dash_indent + 2:
                raise RepoFormatError(f"roster.yml line {no}: bad indentation")
            put(current, body, no)

    if version is None:
        raise RepoFormatError("roster.yml has no format_version")
    if learners is None:
        raise RepoFormatError("roster.yml has no learners")
    entries = tuple(_roster_entry(item) for item in learners)
    seen: set[int] = set()
    for entry in entries:
        if entry.github_id in seen:
            raise RepoFormatError(f"roster.yml lists github_id {entry.github_id} twice")
        seen.add(entry.github_id)
    return Roster(entries, version)


def _parse_date(value: str, name: str) -> date:
    if _DATE_RE.fullmatch(value) is None:
        raise RepoFormatError(f"roster.yml {name} must look like 2026-12-17")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise RepoFormatError(f"roster.yml {name} is not a real date: {value}") from None


def _roster_entry(item: Mapping[str, str]) -> RosterEntry:
    for key in ("github_id", "enrolled", "status"):
        if key not in item:
            raise RepoFormatError(f"roster.yml entry is missing {key!r}")
    gid = item["github_id"]
    if ids.GITHUB_ID_RE.fullmatch(gid) is None:
        raise RepoFormatError(f"roster.yml github_id is invalid: {gid!r}")
    status = item["status"]
    if status not in ROSTER_STATUSES:
        raise RepoFormatError(f"roster.yml status must be one of {list(ROSTER_STATUSES)}")
    erased = item.get("erased_at")
    return RosterEntry(
        int(gid),
        _parse_date(item["enrolled"], "enrolled"),
        status,
        None if erased is None else _parse_date(erased, "erased_at"),
    )


@dataclass(frozen=True, slots=True)
class RosterDecision:
    """What the validator does with a submission from a learner (5.2 table, V12).

    ``action`` is ``merge``, ``hold`` (write to the branch only, wait for approval),
    ``enroll`` (not listed and the course is ``open``: the join code decides, 2026-12-18) or
    ``reject``. ``code`` is ``E_ROSTER`` or ``E_ERASED`` for a rejection.
    """

    action: str
    code: str | None = None


def roster_decision(roster: Roster, enrollment_mode: str, github_id: int | str) -> RosterDecision:
    status = roster.status(github_id)
    if status == "active":
        return RosterDecision("merge")
    if status == "erased":
        return RosterDecision("reject", "E_ERASED")
    if status == "paused":
        return RosterDecision("reject", "E_ROSTER")
    if status is None:
        if enrollment_mode == "pending":
            return RosterDecision("hold")
        if enrollment_mode == "closed":
            return RosterDecision("reject", "E_ROSTER")
        if enrollment_mode == "open":
            return RosterDecision("enroll")
        raise RepoFormatError(f"unknown enrollment_mode {enrollment_mode!r}")
    raise RepoFormatError(f"unknown roster status {status!r}")  # pragma: no cover


_ROSTER_ITEM_INDENT_RE = re.compile(r"^( *)- github_id:", re.MULTILINE)


def roster_text_with_learner(raw: bytes, github_id: int, enrolled: date) -> bytes:
    """``roster.yml`` with one more ``active`` learner and every other byte as it was.

    The operator's comments stay. The new entry goes to the end, indented like the first one.
    The result is parsed again, so a roster this reader cannot read is never written.
    """
    roster = Roster.loads(raw)
    if roster.get(github_id) is not None:
        raise RepoFormatError(f"roster.yml already lists github_id {github_id}")
    text = raw.decode("utf-8")
    found = _ROSTER_ITEM_INDENT_RE.search(text)
    indent = found.group(1) if found else "  "
    entry = (
        f"{indent}- github_id: {github_id}\n"
        f"{indent}  enrolled: {enrolled.isoformat()}\n"
        f"{indent}  status: active\n"
    )
    empty = re.compile(r"^learners: \[\][ \t]*$", re.MULTILINE)
    if empty.search(text):
        text = empty.sub("learners:\n" + entry.rstrip("\n"), text, count=1)
    else:
        text = text.rstrip("\n") + "\n" + entry
    out = text.encode("utf-8")
    after = Roster.loads(out)
    if after.get(github_id) is None or len(after.learners) != len(roster.learners) + 1:
        raise RepoFormatError("roster.yml could not take the new learner")
    return out


JOIN_PATH_RE = re.compile(r"learners/(?P<id>[1-9][0-9]{0,15})/join\.json")


# ---------------------------------------------------------------------------
# Records repository
# ---------------------------------------------------------------------------


class RecordsRepo(RepoRoot):
    """A records repository (contract 4.1): ``course.json``, ``roster.yml``, learner folders."""

    def course(self) -> Course:
        return Course.loads(self.read_bytes("course.json"))

    def roster(self) -> Roster:
        return Roster.loads(self.read_bytes("roster.yml"))

    def profile(self, github_id: int | str, *, strict: bool = True) -> Profile | None:
        """Read ``learners/<id>/profile.json``; ``None`` when the learner has none."""
        rel = profile_relpath(github_id)
        if not self.exists(rel):
            return None
        return Profile.loads(self.read_bytes(rel), strict=strict)

    def check_gitattributes(self) -> list[str]:
        return gitattributes.check_gitattributes_file(self.root)

    def device_ids(self, github_id: int | str) -> list[str]:
        """Device ids of a learner: the folder names under ``events/`` (4.1)."""
        names = self.list_dir(f"{learner_relpath(github_id)}/events")
        for name in names:
            _need(ids.ANY_DEVICE_ID_RE, name, "device folder name")
        return names

    def event_files(self, github_id: int | str, device_id: str) -> list[str]:
        """Event file names of one device in time and part order (6.9)."""
        names = self.list_dir(device_dir_relpath(github_id, device_id))
        parsed: list[tuple[PartName, str]] = []
        for name in names:
            try:
                parsed.append(
                    (parse_event_path(f"learners/{github_id}/events/{device_id}/{name}").name, name)
                )
            except _EventError:
                raise RepoPathError(f"not an event file name: {name!r}") from None
        return [name for _part, name in sorted(parsed)]
