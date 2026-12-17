"""The trash of deleted decks in local mode.

Layout below ``<data_dir>/local/trash/``::

    <root deck slug>-<UTC time>/        one trash item, like ``korean-1a2b3c4d-20261217T005000Z``
        trash.json                      manifest: name, path, time, note count, decks
        decks/<slug>/deck.json          the deck folders, byte for byte as they were
        decks/<slug>/notes/<xx>/<note_id>.json

A trash item holds one deck and all its sub decks. Only the deck folder is moved here. The
event log is never touched: the cards of a trashed deck become orphans (contract 7.8), so
they leave the queue and the deck list while their history stays in the log and the stats.
Media files stay where they are.

Crash safety. A delete first copies the folders into a hidden staging folder, writes the
manifest and renames the staging folder to its final name (the commit point). Only then it
removes the originals. A crash before the commit leaves the deck untouched. A crash after it
leaves the deck and a complete trash item, never less than before. A restore works the same
way in the other direction. A permanent delete renames the item to a hidden name first, so a
half removed item never shows up in the list.

Links are never followed: only regular files and folders are copied, and every name that
comes from a request is checked against a strict pattern and against the trash folder.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import stat
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview import ids
from sunreeview.app.deckstore import DECK_SEP, DeckInfo, DeckStore, deck_path_of
from sunreeview.store import fsutil
from sunreeview.store.fsutil import replace_file

MANIFEST = "trash.json"
TRASH_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}-[0-9]{8}T[0-9]{6}Z(?:-[0-9]{1,3})?")
_MANIFEST_MAX_BYTES = 4 * 1024 * 1024
_NOTE_FILE = re.compile(r"([a-z2-7]{16})\.json")
_RESTORE_SUFFIX = " (복원)"


class TrashError(ValueError):
    """Base of the errors of this module."""


class TrashNotFoundError(TrashError):
    """There is no such trash item."""


class TrashBrokenError(TrashError):
    """The trash item cannot be read (a damaged or hand-made folder)."""


@dataclass(frozen=True, slots=True)
class TrashedDeck:
    """One deck folder that goes to the trash."""

    deck_id: str
    slug: str
    path: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrashEntry:
    trash_id: str
    name: str
    deleted_at: str
    notes: int
    decks: int
    broken: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "trash_id": self.trash_id,
            "name": self.name,
            "deleted_at": self.deleted_at,
            "notes": self.notes,
            "decks": self.decks,
            "broken": self.broken,
        }


@dataclass(frozen=True, slots=True)
class RestoreResult:
    name: str
    renamed: bool
    decks: int
    notes_restored: int
    notes_skipped: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "renamed": self.renamed,
            "decks": self.decks,
            "notes_restored": self.notes_restored,
            "notes_skipped": self.notes_skipped,
        }


# ----- file helpers ---------------------------------------------------------------------


def _is_real_dir(path: Path) -> bool:
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _copy_tree(src: Path, dst: Path) -> int:
    """Copy folders and regular files. Links and other entries are skipped. Return files."""
    dst.mkdir(parents=True, exist_ok=False)
    copied = 0
    with os.scandir(src) as scan:
        entries = sorted(scan, key=lambda e: e.name)
    for entry in entries:
        if entry.is_symlink():
            continue
        if entry.is_dir(follow_symlinks=False):
            copied += _copy_tree(Path(entry.path), dst / entry.name)
        elif entry.is_file(follow_symlinks=False):
            shutil.copyfile(entry.path, dst / entry.name, follow_symlinks=False)
            copied += 1
    return copied


def _write_json(path: Path, value: Any) -> None:
    data = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    try:
        with open(tmp, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        replace_file(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _fsync_dir(path: Path) -> None:
    if fsutil.IS_WINDOWS:  # a directory cannot be opened for a flush there
        return
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _check_trash_root(trash_root: Path) -> None:
    if os.path.lexists(trash_root) and not _is_real_dir(trash_root):
        raise TrashError("the trash folder is not a plain folder")


def _entry_dir(trash_root: Path, trash_id: str) -> Path:
    """The folder of an item. Raise ``TrashNotFoundError`` for any id that is not one."""
    if not isinstance(trash_id, str) or TRASH_ID_RE.fullmatch(trash_id) is None:
        raise TrashNotFoundError("There is no such trash item.")
    path = trash_root / trash_id
    if not _is_real_dir(path) or path.resolve().parent != trash_root.resolve():
        raise TrashNotFoundError("There is no such trash item.")
    return path


def _count_notes(entry: Path) -> int:
    total = 0
    decks = entry / "decks"
    if not _is_real_dir(decks):
        return 0
    for deck in os.scandir(decks):
        notes = Path(deck.path) / "notes"
        if deck.is_symlink() or not _is_real_dir(notes):
            continue
        for shard in os.scandir(notes):
            if shard.is_symlink() or not shard.is_dir(follow_symlinks=False):
                continue
            total += sum(
                1
                for f in os.scandir(shard.path)
                if f.is_file(follow_symlinks=False) and _NOTE_FILE.fullmatch(f.name)
            )
    return total


def _read_manifest(entry: Path) -> dict[str, Any]:
    path = entry / MANIFEST
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MANIFEST_MAX_BYTES:
            raise TrashBrokenError("the manifest is not a normal file")
        data = json.loads(path.read_bytes().decode("utf-8"))
        if not isinstance(data, dict) or data.get("format_version") != 1:
            raise TrashBrokenError("the manifest has an unknown format")
        path_parts = data["path"]
        if not isinstance(path_parts, list) or not path_parts:
            raise TrashBrokenError("the manifest has no deck path")
        if not all(isinstance(p, str) and p for p in path_parts):
            raise TrashBrokenError("the manifest has a bad deck path")
        decks = data["decks"]
        if not isinstance(decks, list) or not decks:
            raise TrashBrokenError("the manifest has no decks")
        for d in decks:
            if (
                ids.DECK_ID_RE.fullmatch(d["deck_id"]) is None
                or ids.DECK_SLUG_RE.fullmatch(d["slug"]) is None
                or not all(isinstance(p, str) and p for p in d["path"])
            ):
                raise TrashBrokenError("the manifest lists a bad deck")
        if not isinstance(data["deleted_at"], str) or not isinstance(data["notes"], int):
            raise TrashBrokenError("the manifest has bad fields")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TrashBrokenError("the manifest cannot be read") from exc
    return data


# ----- delete ---------------------------------------------------------------------------


def _new_trash_id(trash_root: Path, slug: str, moment: dt.datetime) -> str:
    stamp = moment.astimezone(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    base = f"{slug[: 62 - 17]}-{stamp}".strip("-")
    candidate, n = base, 1
    while os.path.lexists(trash_root / candidate):
        n += 1
        candidate = f"{base}-{n}"
    if TRASH_ID_RE.fullmatch(candidate) is None:
        candidate = f"deck-{stamp}" if n == 1 else f"deck-{stamp}-{n}"
    return candidate


def _take_out(
    trash_root: Path, decks_root: Path, decks: Sequence[TrashedDeck], trash_id: str
) -> None:
    """Take the originals out of the live folder after the commit, each with one rename.

    A rename cannot half-remove a deck. When one fails, the earlier ones are put back and the
    new trash item is dropped, so the deck is neither lost nor in two places. The renamed
    folders get a hidden name that ``list_entries`` cleans up if a crash stops the removal.
    """
    moved: list[tuple[Path, Path]] = []
    try:
        for deck in decks:
            src = decks_root / deck.slug
            if not _is_real_dir(src):
                raise TrashError("a deck folder is not a plain folder")
            hidden = trash_root / f".purge-{trash_id}-{deck.slug}"
            shutil.rmtree(hidden, ignore_errors=True)
            os.rename(src, hidden)
            moved.append((hidden, src))
    except BaseException:
        for hidden, src in reversed(moved):
            os.rename(hidden, src)
        shutil.rmtree(trash_root / trash_id, ignore_errors=True)
        raise
    for hidden, _ in moved:
        shutil.rmtree(hidden, ignore_errors=True)


def move_to_trash(
    trash_root: Path,
    decks_root: Path,
    decks: Sequence[TrashedDeck],
    *,
    notes: int,
    deleted_at: dt.datetime,
) -> TrashEntry:
    """Move the deck folders to a new trash item. ``decks[0]`` is the root deck.

    Copy, commit by rename, then remove the originals (see the module text).
    """
    if not decks:
        raise TrashError("nothing to delete")
    _check_trash_root(trash_root)
    trash_root.mkdir(parents=True, exist_ok=True)
    root = decks[0]
    for deck in decks:
        src = decks_root / deck.slug
        if ids.DECK_SLUG_RE.fullmatch(deck.slug) is None or not _is_real_dir(src):
            raise TrashError("a deck folder is missing or not a plain folder")
    trash_id = _new_trash_id(trash_root, root.slug, deleted_at)
    staging = trash_root / f".tmp-{trash_id}-{os.getpid()}"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        (staging / "decks").mkdir(parents=True)
        for deck in decks:
            _copy_tree(decks_root / deck.slug, staging / "decks" / deck.slug)
        manifest = {
            "format_version": 1,
            "trash_id": trash_id,
            "deleted_at": deleted_at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "name": DECK_SEP.join(root.path),
            "path": list(root.path),
            "notes": notes,
            "decks": [{"deck_id": d.deck_id, "slug": d.slug, "path": list(d.path)} for d in decks],
        }
        _write_json(staging / MANIFEST, manifest)
        _fsync_dir(staging)
        os.rename(staging, trash_root / trash_id)  # the commit point
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    _fsync_dir(trash_root)
    _take_out(trash_root, decks_root, decks, trash_id)
    return TrashEntry(
        trash_id,
        manifest["name"],
        manifest["deleted_at"],
        notes,
        len(decks),
    )


# ----- list and purge -------------------------------------------------------------------


def _entry_of(trash_root: Path, trash_id: str) -> TrashEntry:
    folder = trash_root / trash_id
    try:
        data = _read_manifest(folder)
    except TrashBrokenError:
        return TrashEntry(trash_id, trash_id, "", _count_notes(folder), 0, broken=True)
    return TrashEntry(
        trash_id,
        DECK_SEP.join(data["path"]),
        data["deleted_at"],
        data["notes"],
        len(data["decks"]),
    )


def list_entries(trash_root: Path) -> list[TrashEntry]:
    """All items, newest first. Hidden leftovers of a crashed purge are cleaned up here."""
    if not _is_real_dir(trash_root):
        return []
    items: list[TrashEntry] = []
    with os.scandir(trash_root) as scan:
        names = sorted(e.name for e in scan if e.is_dir(follow_symlinks=False))
    for name in names:
        if name.startswith(".purge-"):
            shutil.rmtree(trash_root / name, ignore_errors=True)
        elif TRASH_ID_RE.fullmatch(name):
            items.append(_entry_of(trash_root, name))
    return sorted(items, key=lambda e: (e.deleted_at, e.trash_id), reverse=True)


def purge(trash_root: Path, trash_id: str) -> None:
    """Remove one item for good. Only the trash folder is touched."""
    folder = _entry_dir(trash_root, trash_id)
    hidden = trash_root / f".purge-{trash_id}"
    shutil.rmtree(hidden, ignore_errors=True)
    os.rename(folder, hidden)
    shutil.rmtree(hidden, ignore_errors=True)


# ----- restore --------------------------------------------------------------------------


def _iter_note_files(deck_dir: Path) -> Iterator[tuple[Path, str]]:
    notes = deck_dir / "notes"
    if not _is_real_dir(notes):
        return
    for shard in sorted(os.scandir(notes), key=lambda e: e.name):
        if shard.is_symlink() or not shard.is_dir(follow_symlinks=False):
            continue
        for f in sorted(os.scandir(shard.path), key=lambda e: e.name):
            m = _NOTE_FILE.fullmatch(f.name)
            if m and f.is_file(follow_symlinks=False):
                yield Path(f.path), m.group(1)


def _restored_name(store: DeckStore, parent: tuple[str, ...], name: str) -> tuple[str, bool]:
    """The name for the restored root deck: the old one, or ``name (복원)``, ``name (복원 2)``."""
    candidate, n = name, 1
    while store.find_deck((*parent, candidate), fold=True) is not None:
        n += 1
        candidate = f"{name}{_RESTORE_SUFFIX}" if n == 2 else f"{name} (복원 {n - 1})"
    return candidate, candidate != name


def restore(store: DeckStore, trash_root: Path, trash_id: str) -> RestoreResult:
    """Put an item back as live decks. The caller reloads the store and the cache after.

    A deck with the same name is never overwritten: the restored deck gets a safe name.
    A note whose id is live again (the same file was imported meanwhile) stays where it is.
    """
    folder = _entry_dir(trash_root, trash_id)
    manifest = _read_manifest(folder)
    trashed = sorted(manifest["decks"], key=lambda d: (len(d["path"]), d["path"]))
    root_path = tuple(manifest["path"])
    if tuple(trashed[0]["path"]) != root_path:
        raise TrashBrokenError("the root deck is not first in the manifest")
    parent_path = store.match_case(root_path[:-1])  # an existing parent keeps its spelling
    for d in trashed:
        deck_dir = folder / "decks" / d["slug"]
        if not _is_real_dir(deck_dir) or not (deck_dir / "deck.json").is_file():
            raise TrashBrokenError("a deck folder of the item is missing")
    name, renamed = _restored_name(store, parent_path, root_path[-1])
    parent = store.ensure_deck(deck_path_of(parent_path)) if parent_path else None
    decks_root = store.repo.root / "decks"
    decks_root.mkdir(parents=True, exist_ok=True)
    used_ids = set(store.decks)
    used_slugs = {d.slug for d in store.decks.values()} | set(store.repo.list_dir("decks"))
    id_map: dict[str, str] = {}
    slug_map: dict[str, str] = {}
    for d in trashed:
        new_id = d["deck_id"]
        while new_id in used_ids:
            new_id = ids.new_base32_id()
        used_ids.add(new_id)
        id_map[d["deck_id"]] = new_id
        slug = d["slug"]
        n = 1
        while slug in used_slugs:
            n += 1
            slug = f"{d['slug'][:55]}-r{n}"
        used_slugs.add(slug)
        slug_map[d["slug"]] = slug

    staging = trash_root / f".restore-{trash_id}-{os.getpid()}"
    shutil.rmtree(staging, ignore_errors=True)
    restored = skipped = 0
    try:
        staging.mkdir(parents=True)
        for d in trashed:
            target = staging / slug_map[d["slug"]]
            _copy_tree(folder / "decks" / d["slug"], target)
            for path, note_id in _iter_note_files(target):
                if note_id in store.notes:
                    path.unlink()
                    skipped += 1
                else:
                    restored += 1
            meta = json.loads((target / "deck.json").read_bytes().decode("utf-8"))
            meta["deck_id"] = id_map[d["deck_id"]]
            if tuple(d["path"]) == root_path:
                meta["name"] = name
                meta["parent"] = parent.deck_id if parent else None
            else:
                old_parent = meta.get("parent")
                meta["parent"] = id_map.get(old_parent) if isinstance(old_parent, str) else None
            _write_json(target / "deck.json", meta)
        placed: list[Path] = []
        try:
            for d in trashed:  # commit: each deck folder appears with one rename
                dest = decks_root / slug_map[d["slug"]]
                os.rename(staging / slug_map[d["slug"]], dest)
                placed.append(dest)
        except BaseException:
            for dest in placed:  # the item still holds everything, so undo the half result
                shutil.rmtree(dest, ignore_errors=True)
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    _fsync_dir(decks_root)
    purge(trash_root, trash_id)
    return RestoreResult(
        DECK_SEP.join((*parent_path, name)), renamed, len(trashed), restored, skipped
    )


def decks_of(store: DeckStore, deck_id: str) -> list[TrashedDeck]:
    """The deck and its sub decks as trash entries, root first."""
    infos: list[DeckInfo] = store.subtree(deck_id)
    return [TrashedDeck(d.deck_id, d.slug, d.path) for d in infos]
