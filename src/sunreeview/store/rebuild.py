"""Rebuild and incremental update of the cache from the event files (contract 8.2, 8.3, 9.4).

``update_cache`` is the one entry point. It runs the steps of 8.2:

* B1 read each event file, without a truncated last line,
* B2 validate every line; a broken line in the middle of a file is an error, and that line
  and the rest of that file are left out (8.3 rule 9, B10: the quarantine list is the
  ``issues`` table),
* B3 to B7 fold (``sunreeview.store.fold``): deduplicate by ``(device, seq)``, compute the
  undo cancel set, sort by ``(ts, device, seq)``, fold registers, derive counters and bury,
* B8 write the tables and compute the digest,
* B9 compare the digest of the tables with the digest of the fold; a mismatch means a full
  rebuild (B12).

Incremental update (8.3 rule 4): for every file the cache keeps ``(size, sha256 of the
consumed prefix)``. If the bytes on disk still start with that prefix, only the new complete
lines are read. Otherwise (a file was rewritten or removed) the whole cache is rebuilt from
scratch. Lines already in the cache are read from the ``events`` table, not parsed from the
files again.

New lines are folded incrementally (8.3 rule 5, ``sunreeview.store.incremental``): the cache
keeps, for every stored line, the register groups it can write to. A new line refolds only
those groups, from all lines of the group, and replaces the rows they own. The undo plan
(a global set operation) is recomputed from the undo lines alone. A changed ``aliases.json``
changes the groups of lines, so then the whole stored table is folded again (without reading
any file). ``update_cache(check=True)`` compares the result with a fresh fold of all lines
(B9); a full rebuild always does.

This module also holds the local part of the sync procedure (9.4): comparing own files with
the server's ``(size, sha256)`` (``plan_upload``) and storing the files of other devices that
the server sent (``receive_remote_file``). Both only touch files; no network code lives here.

Only the standard library is used.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview.events import (
    DEFAULT_LIMITS,
    EventError,
    Limits,
    parse_part_file_name,
    split_lines,
    truncate_to_last_lf,
)
from sunreeview.ids import ANY_DEVICE_ID_RE, DEVICE_ID_RE, Aliases
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import incremental as inc
from sunreeview.store.eventlog import ForkStatus, compare_with_server_digest, full_fsync
from sunreeview.store.fsutil import O_BINARY, replace_file
from sunreeview.store.lines import parse_stored_line

__all__ = [
    "AppUpdateNeeded",
    "CacheMismatchError",
    "EventFile",
    "RebuildReport",
    "UploadPlan",
    "list_event_files",
    "parse_stored_line",
    "plan_upload",
    "rebuild_digest",
    "receive_remote_file",
    "update_cache",
]


class AppUpdateNeeded(RuntimeError):
    """A line has an event ``v`` newer than this app knows. The rebuild stops (8.3 rule 7)."""

    def __init__(self, path: str, line_no: int, detail: str) -> None:
        self.path = path
        self.line_no = line_no
        super().__init__(f"app update needed: {path} line {line_no}: {detail}")


class CacheMismatchError(RuntimeError):
    """A full rebuild produced tables whose digest differs from the fold. This is a bug."""


class _NeedFull(Exception):
    """Internal: the incremental path cannot be trusted, rebuild everything (B12)."""


@dataclass(frozen=True, slots=True)
class EventFile:
    """One event file on disk."""

    device: str
    name: str
    path: Path


@dataclass(frozen=True, slots=True)
class RebuildReport:
    """What ``update_cache`` did. Counters describe this call only."""

    mode: str
    """``full`` (cache built from scratch), ``incremental`` or ``unchanged``."""
    fallback_full: bool
    """True when an incremental update was refused and replaced by a full rebuild (B12)."""
    files_seen: int
    files_read: int
    """Files of which at least one byte after the stored prefix was read."""
    lines_read: int
    """Lines parsed from files in this call (new lines, plus a bad line tried again)."""
    bytes_read: int
    """Bytes parsed from files in this call (without the prefix hash check)."""
    new_events: int
    refolded: bool
    unknown_skipped: int
    bad_lines: int
    """Files that hold a broken line in the middle (B10)."""
    integrity_errors: int
    cards_written: int
    digest: str
    groups_refolded: int = 0
    """Register groups folded again by the incremental path (8.3 rule 5)."""
    events_refolded: int = 0
    """Lines parsed and folded again. It depends on the touched groups, not on the history."""


# ---------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------


def list_event_files(events_root: Path) -> list[EventFile]:
    """Return the event files below ``events_root/<device id>/`` in ``(device, name)`` order.

    Names that are not event files, folders that are not device ids and symbolic links are
    ignored here. ``verify`` L0 reports them.
    """
    out: list[EventFile] = []
    if not events_root.is_dir():
        return out
    for dev_dir in sorted(events_root.iterdir(), key=lambda p: p.name):
        if dev_dir.is_symlink() or not dev_dir.is_dir():
            continue
        if ANY_DEVICE_ID_RE.fullmatch(dev_dir.name) is None:
            continue
        for entry in sorted(dev_dir.iterdir(), key=lambda p: p.name):
            if entry.is_symlink() or not entry.is_file():
                continue
            try:
                parse_part_file_name(entry.name)
            except EventError:
                continue
            out.append(EventFile(dev_dir.name, entry.name, entry))
    return out


# ---------------------------------------------------------------------------
# update_cache
# ---------------------------------------------------------------------------


def _sha(data: bytes | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def _aliases_sha(aliases: Aliases) -> str:
    return _sha(aliases.dumps().encode("utf-8"))


def _deck_sha(deck_cards: list[str]) -> str:
    return _sha("\n".join(deck_cards).encode("utf-8"))


def update_cache(
    conn: sqlite3.Connection,
    events_root: Path,
    *,
    aliases: Aliases | None = None,
    deck_cards: Iterable[str] = (),
    full: bool = False,
    check: bool = False,
    limits: Limits = DEFAULT_LIMITS,
    parsed: list[inc.NewLine] | None = None,
) -> RebuildReport:
    """Bring the cache up to date with the event files below ``events_root``.

    ``full=True`` throws the cache away and rebuilds it (integer card ids are then the
    ranks in ``sorted(card_key)``). Otherwise only new lines are read when every stored
    file prefix still matches, and only the register groups they touch are folded again
    (8.3 rule 5). A mismatch, a vanished file or a failed check falls back to a full rebuild.
    The whole call is one transaction: when it raises, the cache is as before.

    ``aliases`` and ``deck_cards`` stand for the deck checkout (the card universe). A change of
    the aliases folds the stored lines again, a change of the deck rewrites the deck-only
    card rows; neither re-reads any file.

    ``check=True`` is B9 for the incremental path: the tables are compared with a fold of
    all stored lines, which costs as much as a full fold. A full rebuild always does it.

    ``parsed``, when given, is filled with the lines this call parsed from the files, so a
    caller that reads a fresh cache (every line is new) need not parse the stored bodies
    again. It is cleared first and holds the lines of the call that finally ran.

    Raises ``AppUpdateNeeded`` for a line with a newer event ``v`` (8.3 rule 7).
    """
    alias_table = Aliases.empty() if aliases is None else aliases
    deck_list = sorted(set(deck_cards))
    sink: list[inc.NewLine] = [] if parsed is None else parsed
    sink.clear()
    if full:
        return _update(conn, events_root, alias_table, deck_list, True, False, check, limits, sink)
    try:
        return _update(conn, events_root, alias_table, deck_list, False, False, check, limits, sink)
    except _NeedFull:
        sink.clear()
        return _update(conn, events_root, alias_table, deck_list, True, True, check, limits, sink)


def _load_all(conn: sqlite3.Connection, limits: Limits) -> list[inc.NewLine]:
    """Parse every stored line (the table is the cache of the parsed files)."""
    return [
        inc.NewLine(file_id, line_no, dev, parse_stored_line(body.encode("utf-8"), dev, limits))
        for file_id, line_no, dev, body in conn.execute(
            "SELECT file_id, line_no, device, body FROM events"
        )
    ]


def _update(
    conn: sqlite3.Connection,
    events_root: Path,
    aliases: Aliases,
    deck_list: list[str],
    full: bool,
    fallback: bool,
    check: bool,
    limits: Limits,
    sink: list[inc.NewLine],
) -> RebuildReport:
    with ca.transact(conn):
        fresh = ca.init_schema(conn, reset=full)
        if not fresh and ca.get_meta(conn, "digest") is None:
            fresh = True  # an unfinished or foreign database: nothing in it can be trusted
            ca.init_schema(conn, reset=True)
        full_mode = fresh
        stored = {
            (dev, name): (file_id, size, sha, lines)
            for file_id, dev, name, size, sha, lines in conn.execute(
                "SELECT file_id, device, name, size, prefix_sha256, lines FROM files"
            )
        }
        files = list_event_files(events_root)
        on_disk = {(f.device, f.name) for f in files}
        if not full_mode and not set(stored) <= on_disk:
            raise _NeedFull("an event file disappeared")

        files_read = lines_read = bytes_read = 0
        new_lines: list[inc.NewLine] = []
        bad: dict[str, str] = {}
        for f in files:
            data = f.path.read_bytes()
            entry = stored.get((f.device, f.name))
            if entry is None:
                file_id = conn.execute(
                    "INSERT INTO files (device, name, size, prefix_sha256, lines)"
                    " VALUES (?, ?, 0, ?, 0)",
                    (f.device, f.name, _sha(b"")),
                ).lastrowid
                assert file_id is not None
                size, line_no = 0, 0
            else:
                file_id, size, sha, line_no = entry
                if len(data) < size or _sha(memoryview(data)[:size]) != sha:
                    raise _NeedFull(f"{f.device}/{f.name} no longer starts with its stored prefix")
            tail, _ = split_lines(data[size:])
            if not tail:
                continue
            files_read += 1
            rows: list[tuple[Any, ...]] = []
            groups: list[tuple[str, int, int]] = []
            offset = size
            for raw in tail:
                lines_read += 1
                try:
                    event = parse_stored_line(raw, f.device, limits)
                except EventError as exc:
                    if exc.code == "E_FORMAT" and exc.field == "v":
                        raise AppUpdateNeeded(
                            f"{f.device}/{f.name}", line_no + 1, exc.detail
                        ) from None
                    bad[f"{f.device}/{f.name}"] = f"line {line_no + 1}: {exc.code}: {exc.detail}"
                    break
                line_no += 1
                offset += len(raw) + 1
                bytes_read += len(raw) + 1
                rows.append(
                    (
                        file_id,
                        line_no,
                        f.device,
                        event.seq,
                        event.ts,
                        event.k,
                        getattr(event, "pe", None),
                        raw.decode("utf-8"),
                    )
                )
                groups.extend(
                    (g, file_id, line_no) for g in fo.event_groups(f.device, event, aliases)
                )
                new_lines.append(inc.NewLine(file_id, line_no, f.device, event))
            conn.executemany(
                "INSERT INTO events (file_id, line_no, device, seq, ts, k, pe, body)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.executemany("INSERT INTO evgroup (grp, file_id, line_no) VALUES (?, ?, ?)", groups)
            conn.execute(
                "UPDATE files SET size = ?, prefix_sha256 = ?, lines = ? WHERE file_id = ?",
                (offset, _sha(memoryview(data)[:offset]), line_no, file_id),
            )
        sink.extend(new_lines)
        new_events = len(new_lines)

        alias_sha = _aliases_sha(aliases)
        deck_sha = _deck_sha(deck_list)
        stored_bad = {
            ref: detail
            for ref, detail in conn.execute(
                "SELECT ref, detail FROM issues WHERE kind = 'bad_line'"
            )
        }
        aliases_changed = not full_mode and ca.get_meta(conn, "aliases_sha") != alias_sha
        deck_changed = ca.get_meta(conn, "deck_sha") != deck_sha
        refold_all = full_mode or aliases_changed
        changed = refold_all or new_events > 0 or deck_changed or stored_bad != bad
        if not changed:
            return RebuildReport(
                mode="unchanged",
                fallback_full=fallback,
                files_seen=len(files),
                files_read=files_read,
                lines_read=lines_read,
                bytes_read=bytes_read,
                new_events=0,
                refolded=False,
                unknown_skipped=_issue_count(conn, "unknown_skipped"),
                bad_lines=len(bad),
                integrity_errors=_issue_kind_count(conn, "integrity"),
                cards_written=0,
                digest=ca.get_meta(conn, "digest") or "",
            )

        if refold_all:
            # A full rebuild, or new aliases (they change which group a line belongs to).
            lines = new_lines if full_mode else _load_all(conn, limits)
            if not full_mode:
                conn.execute("DELETE FROM evgroup")
                conn.executemany(
                    "INSERT INTO evgroup (grp, file_id, line_no) VALUES (?, ?, ?)",
                    [
                        (g, nl.file_id, nl.line_no)
                        for nl in lines
                        for g in fo.event_groups(nl.device, nl.event, aliases)
                    ],
                )
            state = fo.fold(((nl.device, nl.event) for nl in lines), aliases)
            issues: dict[tuple[str, str], str] = {("bad_line", ref): d for ref, d in bad.items()}
            for kind, refs in (
                ("integrity", state.integrity_errors),
                ("dangling_undo", state.dangling_undos),
                ("double_undo", state.double_undos),
                ("invalid_undo", state.invalid_undos),
            ):
                for ref in refs:
                    issues[(kind, ref)] = kind
            if state.unknown_skipped:
                issues[("unknown_skipped", "count")] = str(state.unknown_skipped)
            stats = ca.write_state(conn, state, full=full_mode, deck_cards=deck_list, issues=issues)
            inc.sync_cancel(conn, state.cancelled)
            digest = ca.cache_digest(conn)
            # B9: the tables must dump to the same digest as the fold.
            if digest != fo.digest(state):
                if not full_mode:
                    raise _NeedFull("digest of the tables differs from the fold")
                raise CacheMismatchError("a full rebuild does not match the fold: this is a bug")
            unknown = state.unknown_skipped
            integrity = len(state.integrity_errors)
            cards_written = stats.cards_written
            groups_refolded = 0
            events_refolded = len(lines)
        else:
            inc.sync_deck(conn, deck_list)
            inc.sync_issue_kind(conn, "bad_line", {ref: detail for ref, detail in bad.items()})
            rstats = inc.refold(
                conn, new_lines, aliases=aliases, deck_cards=deck_list, limits=limits
            )
            digest = ca.cache_digest(conn)
            if check:
                state = fo.fold(((nl.device, nl.event) for nl in _load_all(conn, limits)), aliases)
                if digest != fo.digest(state):
                    raise _NeedFull("digest of the tables differs from the fold")
            unknown = rstats.unknown_skipped
            integrity = rstats.integrity_errors
            cards_written = rstats.cards_written
            groups_refolded = rstats.groups_refolded
            events_refolded = rstats.events_refolded
        ca.set_meta(conn, "digest", digest)
        ca.set_meta(conn, "aliases_sha", alias_sha)
        ca.set_meta(conn, "deck_sha", deck_sha)
        return RebuildReport(
            mode="full" if full_mode else "incremental",
            fallback_full=fallback,
            files_seen=len(files),
            files_read=files_read,
            lines_read=lines_read,
            bytes_read=bytes_read,
            new_events=new_events,
            refolded=refold_all or groups_refolded > 0,
            unknown_skipped=unknown,
            bad_lines=len(bad),
            integrity_errors=integrity,
            cards_written=cards_written,
            digest=digest,
            groups_refolded=groups_refolded,
            events_refolded=events_refolded,
        )


def _issue_count(conn: sqlite3.Connection, kind: str) -> int:
    row = conn.execute("SELECT detail FROM issues WHERE kind = ?", (kind,)).fetchone()
    return int(row[0]) if row else 0


def _issue_kind_count(conn: sqlite3.Connection, kind: str) -> int:
    return int(conn.execute("SELECT count(*) FROM issues WHERE kind = ?", (kind,)).fetchone()[0])


def rebuild_digest(
    events_root: Path,
    *,
    aliases: Aliases | None = None,
    deck_cards: Iterable[str] = (),
    limits: Limits = DEFAULT_LIMITS,
) -> str:
    """Rebuild a throwaway in-memory cache from the files and return its digest (8.4)."""
    conn = ca.connect()
    try:
        return update_cache(
            conn, events_root, aliases=aliases, deck_cards=deck_cards, full=True, limits=limits
        ).digest
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Local part of the sync procedure (9.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UploadPlan:
    """Result of comparing the own device files with the server's state (9.4 steps 4 to 6)."""

    tails: tuple[tuple[str, int, bytes], ...]
    """``(file name, offset, bytes)`` of every file whose server copy is a proper prefix."""
    diverged: tuple[str, ...]
    """File names whose server copy is not a prefix of the local file, or that exist only
    on the server. A device fork (9.6): the caller must not send anything."""

    @property
    def in_sync(self) -> bool:
        return not self.tails and not self.diverged


def plan_upload(events_dir: Path, server_files: Mapping[str, tuple[int, str]]) -> UploadPlan:
    """Compare the files of the own device with the server's ``(size, sha256)`` (9.4 step 4).

    ``server_files`` maps a file name to the size and sha256 of the server's copy. A file the
    server does not have counts as ``(0, sha256(b""))``. The server copy must be a byte prefix
    of the local complete lines; then the tail from the server's size is to be sent (step 5).
    Anything else is a device fork (step 6, 9.6). Nothing is written.
    """
    local_names: set[str] = set()
    tails: list[tuple[str, int, bytes]] = []
    diverged: list[str] = []
    if events_dir.is_dir():
        for entry in sorted(events_dir.iterdir(), key=lambda p: p.name):
            try:
                parse_part_file_name(entry.name)
            except EventError:
                continue
            if entry.is_symlink() or not entry.is_file():
                continue
            local_names.add(entry.name)
            data = entry.read_bytes()
            size, sha = server_files.get(entry.name, (0, _sha(b"")))
            status = compare_with_server_digest(data, size, sha)
            if status is ForkStatus.DIVERGED:
                diverged.append(entry.name)
            elif status is ForkStatus.LOCAL_AHEAD:
                tails.append((entry.name, size, truncate_to_last_lf(data)[size:]))
    diverged.extend(
        sorted(n for n, (size, _) in server_files.items() if n not in local_names and size)
    )
    return UploadPlan(tuple(tails), tuple(sorted(diverged)))


def receive_remote_file(
    events_root: Path,
    own_device_id: str,
    device_id: str,
    name: str,
    data: bytes,
) -> str:
    """Store the server's copy of another device's event file (9.4 step 8, read-only copy).

    The server is the only source of foreign files, so its bytes replace the local copy.
    Only complete lines are kept (a truncated last piece is cut). The file is written to a
    temporary name and renamed, so a reader never sees half a file. The own device is never
    written here (``EventError`` ``E_PATH``): its files belong to the writer (6.10).

    Returns ``created``, ``extended`` (the old copy is a prefix: the cache reads only the new
    lines), ``replaced`` (the old copy is not a prefix: the cache rebuilds) or ``unchanged``.
    """
    if DEVICE_ID_RE.fullmatch(own_device_id) is None:
        raise EventError("E_PATH", f"not an own device id: {own_device_id!r}", field="device_id")
    if ANY_DEVICE_ID_RE.fullmatch(device_id) is None:
        raise EventError("E_PATH", f"not a device id: {device_id!r}", field="device_id")
    if device_id == own_device_id:
        raise EventError("E_PATH", "files of the own device are never replaced", field="device_id")
    parse_part_file_name(name)
    keep = truncate_to_last_lf(data)
    folder = events_root / device_id
    path = folder / name
    old = path.read_bytes() if path.is_file() and not path.is_symlink() else None
    if old == keep:
        return "unchanged"
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{name}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, 0o644)
    try:
        view = memoryview(keep)
        while view:
            view = view[os.write(fd, view) :]
        full_fsync(fd)
    finally:
        os.close(fd)
    replace_file(tmp, path)
    if old is None:
        return "created"
    return "extended" if keep.startswith(old) else "replaced"
