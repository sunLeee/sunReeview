"""Local event log of one device (contract 6.9, 6.10, 9.1, 9.2, 9.6).

The files under ``<data dir>/records/events/<device id>/`` are the source of truth. This
module is their only writer. It provides

* ``LocalLayout``: the paths of the local layout (9.1),
* ``WriterLock``: the writer lock behind a small abstraction (6.10 rule 1),
* ``full_fsync`` and ``fsync_dir``: durable flushes, ``F_FULLFSYNC`` on macOS (6.10 rule 3),
* ``EventLogWriter``: appends canonical lines to the monthly ``YYYY-MM[.pN].jsonl`` files of
  this device, rolls over to the next part before a file reaches 512 KiB, cuts a truncated
  last line before appending, and recovers the last ``seq`` and ``ts`` from the files,
* ``read_device_log`` and ``recover_state``: readers that check ``seq`` continuity across
  part and month boundaries,
* ``compare_with_server`` and friends: pure functions that detect a device fork (9.6), and
  ``resolve_device_fork``, which does steps 3 to 6 of 9.6 (move the unsent lines to a new
  device id, restore the old files to the server's bytes).

Only the standard library is used. The writer lock lives behind ``WriterLock``: ``flock`` on
POSIX and ``msvcrt.locking`` on Windows (6.10 rule 6, K10; 2026-12-17 decision: Windows is
supported). Files are opened in binary mode so Windows never turns LF into CRLF.

Rules the writer keeps (and the tests check):

* Existing bytes are never changed. A file is opened with ``O_APPEND`` and the only other
  write operation is cutting a truncated last line (no LF) before an append.
* Every line is the canonical serialization of ``sunreeview.events``: UTF-8, LF only, no CR.
* ``seq`` grows by exactly 1 and ``ts`` strictly grows, across months and parts.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import os
import sys
import threading
import time
from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import TracebackType
from typing import Any

from sunreeview.events import (
    DEFAULT_LIMITS,
    PART_MAX_NUMBER,
    Event,
    EventError,
    Limits,
    Ovr,
    PartName,
    Rev,
    Undo,
    UnknownEvent,
    check_ts_bounds,
    month_of_ts,
    next_ts,
    parse_jsonl,
    parse_line,
    parse_part_file_name,
    serialize_line,
    should_roll_over,
    split_lines,
    truncate_to_last_lf,
    validate_device_stream,
)
from sunreeview.ids import (
    ANY_DEVICE_ID_RE,
    DEVICE_ID_RE,
    GITHUB_ID_RE,
    IdError,
    event_id,
    new_device_id,
    split_event_id,
)
from sunreeview.store import fsutil
from sunreeview.store.fsutil import O_BINARY, replace_file
from sunreeview.store.lines import parse_stored_line

# Both lock modules are typed ``Any`` because each exists on one platform family only, and
# tests swap in fakes.
try:  # POSIX only. Windows uses ``msvcrt`` below (6.10 rule 6).
    import fcntl as _fcntl_module

    fcntl: Any = _fcntl_module
except ImportError:  # pragma: no cover - exercised only on Windows
    fcntl = None

try:  # Windows only.
    import msvcrt as _msvcrt_module

    msvcrt: Any = _msvcrt_module
except ImportError:
    msvcrt = None

__all__ = [
    "AppendError",
    "AppendResult",
    "DeviceLog",
    "EventLogWriter",
    "ForkComparison",
    "ForkResolution",
    "ForkStatus",
    "LocalLayout",
    "PartInfo",
    "RecoveredState",
    "WriterLock",
    "WriterLockError",
    "common_line_prefix",
    "compare_with_server",
    "compare_with_server_digest",
    "file_digest",
    "full_fsync",
    "fsync_dir",
    "list_devices",
    "list_parts",
    "read_device_log",
    "recover_state",
    "resolve_device_fork",
    "unsent_lines",
]

_FILE_MODE = 0o644
_LOCK_BYTES = 1
"""Length of the byte region that ``msvcrt.locking`` locks at offset 0 of the lock file."""
_F_FULLFSYNC = 51
"""``F_FULLFSYNC`` on macOS (``fcntl`` exposes it, the number is the fallback)."""

_TAIL_CHUNK = 4096


# ---------------------------------------------------------------------------
# Layout (9.1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LocalLayout:
    """Paths under ``<app data>/sunreeview/<github id>/`` (9.1)."""

    data_dir: Path

    @classmethod
    def for_user(cls, app_data: Path, github_id: str) -> LocalLayout:
        """Return the layout of one GitHub id below the app data directory."""
        if GITHUB_ID_RE.fullmatch(github_id) is None:
            raise EventError("E_PATH", f"not a GitHub id: {github_id!r}", field="github_id")
        return cls(Path(app_data) / "sunreeview" / github_id)

    @property
    def records_dir(self) -> Path:
        return self.data_dir / "records"

    @property
    def events_root(self) -> Path:
        return self.records_dir / "events"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / "lock"

    @property
    def sync_state_path(self) -> Path:
        return self.data_dir / "sync-state.json"

    @property
    def cache_path(self) -> Path:
        return self.data_dir / "cache.sqlite"

    def events_dir(self, device_id: str) -> Path:
        """Return the folder of one device's files. Only the own device is ever written."""
        if ANY_DEVICE_ID_RE.fullmatch(device_id) is None:
            raise EventError("E_PATH", f"not a device id: {device_id!r}", field="device_id")
        return self.events_root / device_id


# ---------------------------------------------------------------------------
# Durable flush (6.10 rule 3)
# ---------------------------------------------------------------------------


def full_fsync(fd: int) -> None:
    """Flush ``fd`` to stable storage. macOS needs ``F_FULLFSYNC``; ``fsync`` is not enough."""
    if sys.platform == "darwin" and fcntl is not None:
        code = getattr(fcntl, "F_FULLFSYNC", _F_FULLFSYNC)
        try:
            fcntl.fcntl(fd, code)
            return
        except OSError:
            pass  # the file system does not support it; fall back to fsync
    os.fsync(fd)


def fsync_dir(path: Path) -> None:
    """Flush a directory entry (a new file or folder) to stable storage.

    Windows cannot open a directory with ``os.open`` and has no directory fsync: it is a no-op
    there. NTFS journals the entry itself; the file data was flushed through its own handle.
    """
    if fsutil.IS_WINDOWS:
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        try:
            full_fsync(fd)
        except OSError:
            # Some platforms refuse to flush a directory descriptor. The file data is
            # already durable; the entry flush is best effort there.
            pass
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Writer lock (6.10 rule 1)
# ---------------------------------------------------------------------------


class WriterLockError(OSError):
    """Another process (or another writer in this process) holds the writer lock."""


class AppendError(OSError):
    """The file system refused an append (disk full, I/O error, interrupted flush).

    When the error comes from writing or flushing the line, nothing of it is left: a file
    created for it is removed and a partial line is cut, so the writer can try again. When
    only the flush of the new file's folder failed, the line is on disk and the writer
    already counts it (the message says so).
    """


def _lock_fd(fd: int) -> None:
    """Take the exclusive lock on ``fd`` without waiting. Raise ``OSError`` if it is held."""
    if msvcrt is not None:
        # ``msvcrt.locking`` locks from the current position, so go to the start first.
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, _LOCK_BYTES)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_fd(fd: int) -> None:
    """Drop the lock taken by ``_lock_fd``."""
    if msvcrt is not None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, _LOCK_BYTES)
    elif fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class WriterLock:
    """An exclusive, non-inherited lock on the ``lock`` file of a data directory.

    POSIX uses ``flock``. It is tied to the open file description, so a second
    ``WriterLock`` on the same path is refused even inside one process. Windows uses
    ``msvcrt.locking`` (``LK_NBLCK``) on the first byte of the file; it is tied to the handle,
    so the refusal inside one process is the same. The operating system drops either lock
    when the process dies. Nothing else opens or replaces the lock file, and a lock on it
    does not block ``os.replace`` of other files.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._fd: int | None = None

    @property
    def path(self) -> Path:
        return self._path

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self, timeout: float = 0.0) -> None:
        """Take the lock or raise ``WriterLockError``. Retries for ``timeout`` seconds."""
        if self._fd is not None:
            raise WriterLockError(f"lock already held by this object: {self._path}")
        if msvcrt is None and fcntl is None:
            raise NotImplementedError("writer lock is not implemented on this platform (K10)")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._path, os.O_RDWR | os.O_CREAT | O_BINARY, _FILE_MODE)
        deadline = time.monotonic() + timeout
        try:
            while True:
                try:
                    _lock_fd(fd)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise WriterLockError(
                            f"writer lock is held by another writer: {self._path}"
                        ) from exc
                    time.sleep(0.01)
        except BaseException:
            # Refusal, Ctrl-C during the wait or any other error: the descriptor must not leak.
            # Windows cannot delete or replace a file that a stray handle keeps open.
            os.close(fd)
            raise
        self._fd = fd

    def release(self) -> None:
        """Release the lock. Safe to call twice."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            with contextlib.suppress(OSError):
                _unlock_fd(fd)  # closing the descriptor drops the lock anyway
        finally:
            os.close(fd)

    def __enter__(self) -> WriterLock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


# ---------------------------------------------------------------------------
# Reading a device's files
# ---------------------------------------------------------------------------


def list_devices(events_root: Path) -> list[str]:
    """Return the device ids that have a folder below ``events_root`` (sorted, ASCII order)."""
    if not events_root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in events_root.iterdir()
        if entry.is_dir() and ANY_DEVICE_ID_RE.fullmatch(entry.name)
    )


def list_parts(events_dir: Path) -> list[PartName]:
    """Return the event files of a device folder in order (month, then part).

    Names that are not event files are ignored. Within a month the parts must be
    ``1, 2, ..., N`` without a hole (``E_PATH`` otherwise): a hole would hide lines.
    """
    if not events_dir.is_dir():
        return []
    names: list[PartName] = []
    for entry in events_dir.iterdir():
        try:
            name = parse_part_file_name(entry.name)
        except EventError:
            continue
        if entry.is_file() and not entry.is_symlink():
            names.append(name)
    names.sort()
    expected: dict[tuple[int, int], int] = {}
    for name in names:
        month = (name.year, name.month)
        want = expected.get(month, 0) + 1
        if name.part != want:
            raise EventError(
                "E_PATH",
                f"part gap in {name.year:04d}-{name.month:02d}: {name} but part {want} is missing",
            )
        expected[month] = name.part
    return names


@dataclass(frozen=True, slots=True)
class PartInfo:
    """One event file as read from disk."""

    name: PartName
    path: Path
    size: int
    complete_size: int
    """Bytes up to and including the last LF. ``size - complete_size`` is a truncated line."""
    events: int


@dataclass(frozen=True, slots=True)
class DeviceLog:
    """All complete lines of one device, in file order, after the continuity checks."""

    device_id: str
    parts: tuple[PartInfo, ...]
    events: tuple[Event | UnknownEvent, ...]

    @property
    def last_seq(self) -> int:
        return self.events[-1].seq if self.events else 0

    @property
    def last_ts(self) -> int | None:
        return self.events[-1].ts if self.events else None


def _read_part(
    path: Path, device_id: str, *, strict: bool, limits: Limits
) -> tuple[PartInfo, list[Event | UnknownEvent]]:
    data = path.read_bytes()
    try:
        parsed = parse_jsonl(data, device_id=device_id, strict=strict, limits=limits)
    except EventError as exc:
        raise EventError(
            exc.code, f"{path.name}: {exc.detail}", field=exc.field, line_no=exc.line_no
        ) from None
    info = PartInfo(
        name=parse_part_file_name(path.name),
        path=path,
        size=len(data),
        complete_size=len(data) - len(parsed.truncated_tail),
        events=len(parsed.events),
    )
    return info, list(parsed.events)


def read_device_log(
    events_dir: Path,
    device_id: str,
    *,
    strict: bool = True,
    limits: Limits = DEFAULT_LIMITS,
) -> DeviceLog:
    """Read and check every file of one device (any device, own or foreign).

    Truncated last lines are ignored (6.1 rule 6). The first bad line raises
    ``EventError`` naming the file and line. ``seq`` must run 1, 2, 3, ... across all
    months and parts, ``ts`` must strictly increase (``E_SEQ``, ``E_TS``).
    """
    infos: list[PartInfo] = []
    events: list[Event | UnknownEvent] = []
    for name in list_parts(events_dir):
        info, found = _read_part(events_dir / str(name), device_id, strict=strict, limits=limits)
        infos.append(info)
        events.extend(found)
    validate_device_stream(events, device_id, limits=limits)
    return DeviceLog(device_id, tuple(infos), tuple(events))


@dataclass(frozen=True, slots=True)
class RecoveredState:
    """What the writer restores at start (6.10 rule 4)."""

    last_seq: int
    last_ts: int | None
    latest: PartName | None
    """The newest event file (it may be empty), or ``None`` for a new device."""


def recover_state(
    events_dir: Path,
    device_id: str,
    *,
    strict: bool = False,
    limits: Limits = DEFAULT_LIMITS,
) -> RecoveredState:
    """Read the last ``seq`` and ``ts`` of a device from its newest non-empty files.

    Only the newest non-empty file and the one before it are read, so the cost does not
    grow with the history. The newest file must continue the previous one (``seq`` plus
    one, larger ``ts``), and the first file of a device must start at ``seq`` 1. Use
    ``read_device_log`` for a check of the whole history. ``strict=False`` lets a newer
    event kind of the same device through, because the writer only needs ``seq`` and ``ts``.
    """
    parts = list_parts(events_dir)
    if not parts:
        return RecoveredState(0, None, None)
    found: list[list[Event | UnknownEvent]] = []
    for name in reversed(parts):
        _, events = _read_part(events_dir / str(name), device_id, strict=strict, limits=limits)
        if events:
            found.append(events)
            if len(found) == 2:
                break
    if not found:
        return RecoveredState(0, None, parts[-1])
    newest = found[0]
    previous = found[1] if len(found) == 2 else None
    start = newest[0].seq
    if previous is None:
        if start != 1:
            raise EventError("E_SEQ", f"first line of the device has seq {start}, expected 1")
        validate_device_stream(newest, device_id, limits=limits)
    else:
        validate_device_stream(previous, device_id, start_seq=previous[0].seq, limits=limits)
        if start != previous[-1].seq + 1:
            raise EventError(
                "E_SEQ", f"part starts at seq {start}, expected {previous[-1].seq + 1}"
            )
        validate_device_stream(
            newest, device_id, start_seq=start, prev_ts=previous[-1].ts, limits=limits
        )
    return RecoveredState(newest[-1].seq, newest[-1].ts, parts[-1])


# ---------------------------------------------------------------------------
# Writer (6.10)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AppendResult:
    """Where an appended line landed. Offsets are what ``sync-state.json`` records (9.1)."""

    seq: int
    ts: int
    part: PartName
    path: Path
    offset: int
    """Byte offset of the line in its file."""
    length: int
    """Length of the line including its LF."""


class EventLogWriter:
    """Append-only writer of one device's monthly JSONL files.

    The writer takes the lock of ``layout`` for its whole life and refuses to start while
    another writer holds it. ``append`` writes one canonical line, then flushes it with
    ``full_fsync``. A new file also flushes its directory. A failed write is rolled back
    to the previous size.

    ``clock`` returns the current time in UTC milliseconds. ``durable=False`` skips the
    flushes; it exists for tests that write thousands of lines and must not be used by the app.
    """

    def __init__(
        self,
        layout: LocalLayout,
        device_id: str,
        *,
        limits: Limits = DEFAULT_LIMITS,
        clock: Callable[[], int] | None = None,
        durable: bool = True,
        lock_timeout: float = 0.0,
    ) -> None:
        if DEVICE_ID_RE.fullmatch(device_id) is None:
            raise EventError(
                "E_PATH",
                f"a writer needs an own device id (d-...): {device_id!r}",
                field="device_id",
            )
        self._layout = layout
        self._device_id = device_id
        self._limits = limits
        self._clock = clock if clock is not None else _wall_clock_ms
        self._durable = durable
        self._lock_timeout = lock_timeout
        self._lock = WriterLock(layout.lock_path)
        self._mutex = threading.Lock()
        self._events_dir = layout.events_dir(device_id)
        self._last_seq = 0
        self._last_ts: int | None = None
        self._latest: PartName | None = None
        self._open = False

    # -- lifecycle ---------------------------------------------------------

    def open(self) -> EventLogWriter:
        """Take the lock and recover ``seq`` and ``ts`` from the files (6.10 rules 1 and 4)."""
        if self._open:
            raise WriterLockError("writer is already open")
        self._lock.acquire(self._lock_timeout)
        try:
            parts = list_parts(self._events_dir)
            if parts:
                # Cut a truncated last line now, before any append (6.10 rule 2).
                self._repair_tail_path(self._events_dir / str(parts[-1]))
            state = recover_state(self._events_dir, self._device_id, limits=self._limits)
        except BaseException:
            self._lock.release()
            raise
        self._last_seq, self._last_ts, self._latest = state.last_seq, state.last_ts, state.latest
        self._open = True
        return self

    def close(self) -> None:
        """Release the lock. Safe to call twice."""
        self._open = False
        self._lock.release()

    def __enter__(self) -> EventLogWriter:
        return self.open()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- state -------------------------------------------------------------

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def events_dir(self) -> Path:
        return self._events_dir

    @property
    def last_seq(self) -> int:
        """``seq`` of the last line written (0 for a device without lines)."""
        return self._last_seq

    @property
    def last_ts(self) -> int | None:
        return self._last_ts

    @property
    def next_seq(self) -> int:
        return self._last_seq + 1

    def next_ts(self, max_cached_ts: int | None = None) -> int:
        """Return the ``ts`` for the next line (6.2): now, last ts + 1, cache max + 1."""
        return next_ts(self._clock(), self._last_ts, max_cached_ts)

    # -- appending ---------------------------------------------------------

    def append_new(
        self, build: Callable[[int, int], Event], *, max_cached_ts: int | None = None
    ) -> AppendResult:
        """Build an event with the next ``seq`` and ``ts`` and append it.

        ``build(seq, ts)`` returns the event. The ``ts`` follows the 6.2 writing rule.
        """
        with self._mutex:
            self._require_open()
            seq, ts = self.next_seq, self.next_ts(max_cached_ts)
            return self._append_locked(build(seq, ts))

    def append(self, event: Event) -> AppendResult:
        """Append one event with ``seq`` equal to ``next_seq`` and a ``ts`` above the last one."""
        with self._mutex:
            self._require_open()
            return self._append_locked(event)

    def _require_open(self) -> None:
        if not self._open:
            raise WriterLockError("writer is not open")

    def retime_future_lines(self, sent_sizes: Mapping[str, int] | None = None) -> int:
        """Rewrite the ``ts`` of unsent lines that a wrong clock put in the future (6.2).

        A clock that ran ahead for a while leaves lines whose ``ts`` the server rejects
        (``E_TS``, more than ``ts_future_ms`` after receipt). Every later line is at least
        one above the previous ``ts``, so the clock being fixed does not help. The contract
        lets the app rewrite the ``ts`` of lines that were not sent yet, in order, so this
        does it: lines whose ``ts`` is beyond half of ``ts_future_ms`` after now get new,
        strictly increasing values that end at or near now. Order, ``seq`` and every other
        field stay as they are, and so does each file name.

        ``sent_sizes`` maps an event file name to the number of bytes the server holds. Bytes
        before that size are never changed. A future line inside them raises ``E_TS``.
        Returns the number of lines rewritten (0 means nothing was touched). The caller must
        rebuild the cache afterwards, because the cached rows still hold the old ``ts``.
        """
        with self._mutex:
            self._require_open()
            return self._retime_locked(sent_sizes or {})

    def _retime_locked(self, sent_sizes: Mapping[str, int]) -> int:
        now = self._clock()
        # Half of the allowed lead: the renumbered lines then stay inside the limit.
        limit = now + self._limits.ts_future_ms // 2
        if self._last_ts is None or self._last_ts <= limit:
            return 0
        # Newest files first, until one holds a line that is fine. Lines only grow in ts, so
        # the future lines are a suffix of the log.
        files: list[tuple[Path, list[bytes], list[int]]] = []
        for name in reversed(list_parts(self._events_dir)):
            path = self._events_dir / str(name)
            raw_lines, _ = split_lines(path.read_bytes())
            stamps = [
                parse_line(raw, device_id=self._device_id, strict=True, limits=self._limits).ts
                for raw in raw_lines
            ]
            files.append((path, raw_lines, stamps))
            if any(ts <= limit for ts in stamps):
                break
        files.reverse()
        previous = max((ts for _, _, stamps in files for ts in stamps if ts <= limit), default=None)
        future = sum(ts > limit for _, _, stamps in files for ts in stamps)
        first = now - future + 1 if previous is None else max(previous + 1, now - future + 1)
        check_ts_bounds(first, None, self._limits)
        if first + future - 1 > now + self._limits.ts_future_ms:
            raise EventError("E_TS", f"{future} lines do not fit below now plus the allowed lead")

        rewritten: list[tuple[Path, bytes]] = []
        new_ts = first
        for path, raw_lines, stamps in files:
            sent = sent_sizes.get(path.name, 0)
            offset = 0
            out: list[bytes] = []
            changed = False
            for raw, ts in zip(raw_lines, stamps, strict=True):
                offset += len(raw) + 1
                if ts <= limit:
                    out.append(raw + b"\n")
                    continue
                if offset <= sent:
                    raise EventError(
                        "E_TS", f"{path.name}: a line in the future was already sent to the server"
                    )
                event = parse_line(raw, device_id=self._device_id, strict=True, limits=self._limits)
                out.append(
                    serialize_line(
                        dataclasses.replace(event, ts=new_ts),  # type: ignore[type-var]
                        device_id=self._device_id,
                        limits=self._limits,
                    )
                )
                new_ts += 1
                changed = True
            if changed:
                rewritten.append((path, b"".join(out)))
        # Oldest file first: a crash in between leaves ``ts`` increasing, and a retry finishes.
        for path, data in rewritten:
            _write_file_atomic(path, data, durable=self._durable)
        if rewritten and self._durable:
            fsync_dir(self._events_dir)
        self._last_ts = new_ts - 1
        return future

    def _append_locked(self, event: Event) -> AppendResult:
        if event.seq != self._last_seq + 1:
            raise EventError("E_SEQ", f"expected seq {self._last_seq + 1}, got {event.seq}")
        if self._last_ts is not None and event.ts <= self._last_ts:
            raise EventError("E_TS", f"seq {event.seq}: ts must be greater than {self._last_ts}")
        check_ts_bounds(event.ts, None, self._limits)
        line = serialize_line(event, device_id=self._device_id, limits=self._limits)
        if b"\r" in line or line.count(b"\n") != 1 or not line.endswith(b"\n"):
            raise EventError("E_FORMAT", "a line must end with exactly one LF and contain no CR")

        name, created_dir = self._choose_part(event.ts, len(line))
        path = self._events_dir / str(name)
        if created_dir:
            self._events_dir.mkdir(parents=True, exist_ok=True)
        creating = self._latest != name
        flags = os.O_WRONLY | os.O_APPEND | O_BINARY
        flags |= os.O_CREAT | os.O_EXCL if creating else 0
        fd = os.open(path, flags, _FILE_MODE)
        try:
            size = os.fstat(fd).st_size
            try:
                _write_all(fd, line)
                if self._durable:
                    full_fsync(fd)
            except BaseException as exc:
                # Undo a partial write so the file keeps ending with a complete line.
                with contextlib.suppress(OSError):
                    os.ftruncate(fd, size)
                if creating:
                    # A file this call created is removed: an empty leftover would make
                    # every later append fail on ``O_EXCL``. Windows cannot delete an open
                    # file, so close it first.
                    os.close(fd)
                    fd = -1
                    with contextlib.suppress(OSError):
                        os.unlink(path)
                if isinstance(exc, OSError):
                    raise AppendError(exc.errno, f"append failed: {exc.strerror or exc}") from exc
                raise
        finally:
            if fd >= 0:
                os.close(fd)
        # The line is durable in its file: the writer state follows now, so a failure of the
        # directory flush below can never make the next append reuse this seq.
        self._latest = name
        self._last_seq, self._last_ts = event.seq, event.ts
        if creating and self._durable:
            try:
                fsync_dir(self._events_dir)
                if created_dir:
                    fsync_dir(self._events_dir.parent)
            except OSError as exc:
                raise AppendError(
                    exc.errno, f"the line was written but its folder was not flushed: {exc}"
                ) from exc
        return AppendResult(event.seq, event.ts, name, path, size, len(line))

    def _choose_part(self, ts: int, line_len: int) -> tuple[PartName, bool]:
        """Pick the file for a line: the newest part, the next part, or a new month.

        Returns the name and whether the device folder must be created. A truncated last
        line of the newest file is cut first so its size is the size of complete lines.
        """
        year, month = month_of_ts(ts)
        latest = self._latest
        if latest is None:
            return PartName(year, month, 1), not self._events_dir.exists()
        if (year, month) <= (latest.year, latest.month):
            # Same month, or a clock that went back: never write an older month file.
            path = self._events_dir / str(latest)
            size = self._repair_tail_path(path)
            if not should_roll_over(size, line_len, self._limits) or size == 0:
                return latest, False
            if latest.part >= PART_MAX_NUMBER:
                raise EventError(
                    "E_SIZE", f"{latest.year:04d}-{latest.month:02d} has no free part left"
                )
            return PartName(latest.year, latest.month, latest.part + 1), False
        self._repair_tail_path(self._events_dir / str(latest))
        return PartName(year, month, 1), False

    def _repair_tail_path(self, path: Path) -> int:
        """Cut bytes after the last LF (6.10 rule 2) and return the resulting size.

        A file that ends with LF (or is empty) is not touched. A file without any LF
        becomes empty: its only content is a truncated line, which readers ignore.
        """
        try:
            fd = os.open(path, os.O_RDWR | O_BINARY)
        except FileNotFoundError:
            return 0
        try:
            size = os.fstat(fd).st_size
            keep = _complete_size(fd, size)
            if keep != size:
                os.ftruncate(fd, keep)
                if self._durable:
                    full_fsync(fd)
            return keep
        finally:
            os.close(fd)


def _wall_clock_ms() -> int:
    return time.time_ns() // 1_000_000


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def _complete_size(fd: int, size: int) -> int:
    """Return the offset just after the last LF in the first ``size`` bytes (0 if none)."""
    end = size
    while end > 0:
        start = max(0, end - _TAIL_CHUNK)
        # ``os.pread`` does not exist on Windows; seek and read work everywhere here.
        os.lseek(fd, start, os.SEEK_SET)
        chunk = os.read(fd, end - start)
        cut = chunk.rfind(b"\n")
        if cut >= 0:
            return start + cut + 1
        end = start
    return 0


# ---------------------------------------------------------------------------
# Device fork detection (9.4 step 4, 9.6) - pure functions
# ---------------------------------------------------------------------------


class ForkStatus(Enum):
    """Result of comparing a local device file with the server's copy of it."""

    IN_SYNC = "in_sync"
    """Both files have the same bytes. Nothing to send."""
    LOCAL_AHEAD = "local_ahead"
    """The server file is a byte prefix of the local file. Send the tail (9.4 step 5)."""
    DIVERGED = "diverged"
    """The server file is not a byte prefix of the local file: a device fork (9.6)."""


@dataclass(frozen=True, slots=True)
class ForkComparison:
    """Outcome of ``compare_with_server``.

    ``tail_offset`` is where the unsent bytes start when the status is ``LOCAL_AHEAD``
    (the server's size). ``common_lines`` and ``common_bytes`` describe the longest common
    prefix of complete lines (9.6 step 1); the local lines after it are the unsent lines
    (``unsent_lines``). ``server_ahead`` is true when the server has bytes after the
    common prefix, for example after restoring a backup. That is also a fork, because
    writing on would reuse ``seq`` values the server already has.
    """

    status: ForkStatus
    server_size: int
    local_size: int
    """Size of the local complete lines (a truncated last line is not counted)."""
    common_lines: int
    common_bytes: int
    tail_offset: int | None
    server_ahead: bool


def file_digest(data: bytes) -> tuple[int, str]:
    """Return ``(size, sha256 hex)``, the pair 9.4 step 4 compares."""
    return len(data), hashlib.sha256(data).hexdigest()


def common_line_prefix(local: bytes, server: bytes) -> tuple[int, int]:
    """Return ``(lines, bytes)`` of the longest common prefix of complete lines (9.6 step 1)."""
    local_lines, _ = split_lines(local)
    server_lines, _ = split_lines(server)
    count = 0
    size = 0
    for mine, theirs in zip(local_lines, server_lines, strict=False):
        if mine != theirs:
            break
        count += 1
        size += len(mine) + 1
    return count, size


def compare_with_server(local: bytes, server: bytes) -> ForkComparison:
    """Compare a local device file with the server's copy of it (9.4 step 4, 9.6).

    The server copy is the base (V06). It must be a byte prefix of the local file. A
    truncated last local line (no LF) is not part of the comparison. A server file that
    is not empty and does not end with LF is not a valid base and counts as diverged.

    * identical bytes: ``IN_SYNC``
    * server is a proper prefix: ``LOCAL_AHEAD``, send the bytes from ``len(server)``
    * anything else, including a server that is longer than the local file: ``DIVERGED``
    """
    mine = truncate_to_last_lf(local)
    lines, size = common_line_prefix(mine, server)
    server_valid = server == b"" or server.endswith(b"\n")
    if server_valid and mine.startswith(server):
        status = ForkStatus.IN_SYNC if len(mine) == len(server) else ForkStatus.LOCAL_AHEAD
        return ForkComparison(
            status=status,
            server_size=len(server),
            local_size=len(mine),
            common_lines=lines,
            common_bytes=size,
            tail_offset=len(server) if status is ForkStatus.LOCAL_AHEAD else None,
            server_ahead=False,
        )
    return ForkComparison(
        status=ForkStatus.DIVERGED,
        server_size=len(server),
        local_size=len(mine),
        common_lines=lines,
        common_bytes=size,
        tail_offset=None,
        server_ahead=len(server) > size,
    )


def compare_with_server_digest(local: bytes, server_size: int, server_sha256: str) -> ForkStatus:
    """Decide the status from the server's ``(size, sha256)`` without its bytes.

    The server file is a prefix of the local complete lines when the local bytes up to
    ``server_size`` hash to ``server_sha256``. A size that does not fall on a line end
    of the local file is a fork.
    """
    mine = truncate_to_last_lf(local)
    if server_size < 0 or server_size > len(mine):
        return ForkStatus.DIVERGED
    head = mine[:server_size]
    if hashlib.sha256(head).hexdigest() != server_sha256.lower():
        return ForkStatus.DIVERGED
    if server_size and not head.endswith(b"\n"):
        return ForkStatus.DIVERGED
    return ForkStatus.IN_SYNC if server_size == len(mine) else ForkStatus.LOCAL_AHEAD


def unsent_lines(local: bytes, server: bytes) -> list[bytes]:
    """Return the local complete lines (LF kept) after the common prefix (9.6 step 2).

    For ``IN_SYNC`` the list is empty, for ``LOCAL_AHEAD`` it is the tail to send, and
    for ``DIVERGED`` it is what must move to a new device id. The caller owns the
    renumbering of the moved lines (9.6 steps 3 and 4).
    """
    mine = truncate_to_last_lf(local)
    _, size = common_line_prefix(mine, server)
    rest = mine[size:]
    return [part + b"\n" for part in rest.split(b"\n")[:-1]] if rest else []


# ---------------------------------------------------------------------------
# Device fork resolution (9.6 steps 3 to 6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ForkResolution:
    """What ``resolve_device_fork`` did. ``forked`` is False when there was nothing to do."""

    forked: bool
    old_device_id: str
    new_device_id: str | None
    moved_lines: int
    """Unsent lines now in the new device (not counting copies)."""
    retargeted_undos: int
    """Moved ``undo`` lines that now point at an already-sent line of the old device by ``td``."""
    dropped_lines: int
    """Unsent ``undo`` lines left out: no ``rev``/``ovr`` target, or the server already has one."""
    seq_map: Mapping[int, int]
    """Old ``seq`` of every moved line to its new ``seq``."""
    restored_files: tuple[str, ...]
    """Old device files whose bytes were replaced by the server's copy (or created)."""
    removed_files: tuple[str, ...]
    """Old device files the server does not have, now deleted."""


def _remap_event(e: Event, seq: int, moved_map: Mapping[int, int], old: str, new: str) -> Event:
    """Return ``e`` with its new ``seq`` and with ``undo.tgt`` and ``pe`` pointing at new seqs.

    An ``undo`` without ``td`` whose target moved gets the target's new ``seq``. One whose
    target stays in the old device (already sent) points at that line with ``td`` (CI-18):
    the old device keeps the original line, so the undo cancels it exactly.
    """
    if isinstance(e, Undo):
        if e.td is not None:
            return dataclasses.replace(e, seq=seq)
        if e.tgt in moved_map:
            return dataclasses.replace(e, seq=seq, tgt=moved_map[e.tgt])
        return dataclasses.replace(e, seq=seq, td=old)
    if isinstance(e, Rev | Ovr) and e.pe is not None:
        try:
            dev, pe_seq = split_event_id(e.pe)
        except IdError:
            dev, pe_seq = "", 0
        if dev == old and pe_seq in moved_map:
            return dataclasses.replace(e, seq=seq, pe=event_id(new, moved_map[pe_seq]))
    return dataclasses.replace(e, seq=seq)


def _merge_ranges(ranges: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Sort inclusive ranges and join those that overlap or touch."""
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def _hits(merged: list[tuple[int, int]], lo: int, hi: int) -> bool:
    """Tell whether the inclusive range ``lo..hi`` shares a number with the merged ranges."""
    at = bisect_left(merged, (hi + 1,)) - 1  # the last range that starts at or before hi
    return at >= 0 and merged[at][1] >= lo


def _write_file_atomic(path: Path, data: bytes, *, durable: bool) -> None:
    """Write ``data`` to ``path`` through a temporary file, flush it and rename it over."""
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, _FILE_MODE)
    try:
        try:
            _write_all(fd, data)
            if durable:
                full_fsync(fd)
        finally:
            os.close(fd)
        replace_file(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def resolve_device_fork(
    layout: LocalLayout,
    old_device_id: str,
    server_files: Mapping[str, bytes],
    *,
    new_device_id_: str | None = None,
    other_undo_ranges: Iterable[tuple[int, int]] = (),
    limits: Limits = DEFAULT_LIMITS,
    durable: bool = True,
) -> ForkResolution:
    """Resolve a device fork: steps 3 to 6 of 9.6. Detection is ``plan_upload`` (9.4 step 4).

    ``server_files`` maps a file name of the old device to the bytes the server holds (the
    lines of the other install). The caller needs these bytes anyway to know the common
    prefix. ``other_undo_ranges`` are the ``(tgt, to)`` ranges that undo lines of *other*
    devices (``td`` equal to the old device) already cover on the server; the caller knows
    them from the foreign files it holds. The function takes the writer lock of ``layout``:
    no ``EventLogWriter`` of this data directory may be open (``WriterLockError`` otherwise,
    and nothing changes).

    0. A file is a fork when ``compare_with_server`` says ``DIVERGED`` for the server's bytes
       as they are (CI-17). A server file without a final LF, one that is longer than the
       local file, and one the device does not have are forks, like ``plan_upload`` finds.
    1. For every file, the longest common line prefix with the server's complete lines is
       found (``unsent_lines``); the local lines after it are the unsent lines, in file order.
    2. A new own device id is made (or ``new_device_id_`` is used, see below). The unsent lines
       are written to it through the normal writer: ``seq`` renumbered from 1, ``ts`` kept,
       the files chosen by ``ts`` as always.
    3. In moved lines, ``undo.tgt`` and ``pe`` get the new ``seq``. An unsent ``undo`` of an
       already-sent ``rev`` or ``ovr`` (it stays in the old device) is written with ``td`` set
       to the old device and the old ``tgt`` (CI-18, choice C), so it cancels the original
       line. It is dropped when the server already holds an ``undo`` of that target. An
       ``undo`` whose target is no ``rev``/``ovr`` line has no effect (6.6) and is dropped.
       ``undo`` with ``td`` of another device and ``pe`` of already-sent lines are kept as they
       are. A ``td`` range of the old device itself that reaches a moved line is dropped.
    4. The old device files are replaced by the server's complete lines (through a temporary
       file, flush and rename); old files the server does not have are deleted.

    The new lines are written before the old files change, so a crash cannot lose lines. A
    retry with the same ``new_device_id_`` (the caller keeps it) finds the lines already there
    and only completes what is missing. The caller must store the new device id and use it for
    all later writes; the old id must never be written again.

    Returns ``ForkResolution(forked=False, ...)`` without touching anything when no file
    diverges and the server has nothing the device lacks.
    """
    if DEVICE_ID_RE.fullmatch(old_device_id) is None:
        raise EventError("E_PATH", f"not an own device id: {old_device_id!r}", field="device_id")
    for name in server_files:
        parse_part_file_name(name)
    server = {name: truncate_to_last_lf(data) for name, data in server_files.items()}
    old_dir = layout.events_dir(old_device_id)
    local = {str(part): (old_dir / str(part)).read_bytes() for part in list_parts(old_dir)}
    names = sorted(
        set(local) | set(server),
        key=lambda n: (lambda p: (p.year, p.month, p.part))(parse_part_file_name(n)),
    )

    # Judge with the server's bytes as they are: cutting a fragment first would hide it (CI-17).
    diverged = [
        n
        for n in names
        if compare_with_server(local.get(n, b""), server_files.get(n, b"")).status
        is ForkStatus.DIVERGED
    ]
    if not diverged:
        return ForkResolution(False, old_device_id, None, 0, 0, 0, {}, (), ())

    new_id = new_device_id() if new_device_id_ is None else new_device_id_
    if DEVICE_ID_RE.fullmatch(new_id) is None or new_id == old_device_id:
        raise EventError("E_PATH", f"not a usable new device id: {new_id!r}", field="device_id")

    # Parse the local lines once (the writer never wrote anything but canonical lines).
    by_seq: dict[int, Event] = {}
    unsent: list[Event] = []
    for name in names:
        mine = truncate_to_last_lf(local.get(name, b""))
        sent = mine[: common_line_prefix(mine, server.get(name, b""))[1]]
        for part, bucket in ((sent, None), (mine[len(sent) :], unsent)):
            for raw in part.split(b"\n")[:-1]:
                parsed = parse_line(raw, device_id=old_device_id, strict=True, limits=limits)
                assert not isinstance(parsed, UnknownEvent)
                by_seq[parsed.seq] = parsed
                if bucket is not None:
                    bucket.append(parsed)
    moved_old = {e.seq for e in unsent}
    moved_sorted = sorted(moved_old)

    # What the server already undoes in the old device. A moved undo of such a target adds
    # nothing (the cancel set is a union) and only raises a double_undo warning, so it is
    # dropped. The other install may be a newer app (14.2): a line of an unknown kind or one
    # that does not parse cannot be an undo this app knows, so the scan skips it.
    server_undone: list[tuple[int, int]] = list(other_undo_ranges)
    for data in server.values():
        for raw in data.split(b"\n")[:-1]:
            try:
                line = parse_stored_line(raw, old_device_id, limits)
            except EventError:
                continue
            if isinstance(line, Undo) and line.td in (None, old_device_id):
                server_undone.append((line.tgt, line.to if line.to is not None else line.tgt))
    undone = _merge_ranges(server_undone)

    kept: list[Event] = []
    retargeted = 0
    dropped = 0
    for e in unsent:
        if isinstance(e, Undo) and e.td in (None, old_device_id):
            if e.td is not None and e.to is None and e.tgt < e.seq:
                e = dataclasses.replace(e, td=None)  # td of this very device: use the plain form
            lo, hi = e.tgt, e.to if e.to is not None else e.tgt
            at = bisect_left(moved_sorted, lo)
            if e.td is not None and (
                e.to is None or (at < len(moved_sorted) and moved_sorted[at] <= hi)
            ):
                # A target in the future, or a range that reaches moved lines and would need
                # splitting. No writer makes either; nothing is lost that could have effect.
                dropped += 1
                continue
            if e.td is None and not isinstance(by_seq.get(e.tgt), Rev | Ovr):
                dropped += 1  # no target, or one that cannot be undone: it has no effect
                continue
            if e.tgt not in moved_old:
                if _hits(undone, lo, hi):
                    dropped += 1  # the server already holds an undo of this target
                    continue
                retargeted += e.td is None
        kept.append(e)

    # Moved lines keep their old relative order, so ``ts`` still strictly grows.
    moved_map = {e.seq: i for i, e in enumerate(kept, start=1)}
    new_events = [_remap_event(e, moved_map[e.seq], moved_map, old_device_id, new_id) for e in kept]
    expected = [serialize_line(e, device_id=new_id, limits=limits) for e in new_events]

    with EventLogWriter(layout, new_id, limits=limits, durable=durable) as writer:
        existing = read_device_log(layout.events_dir(new_id), new_id, strict=False, limits=limits)
        have = [serialize_line(e, device_id=new_id, limits=limits) for e in existing.events]  # type: ignore[arg-type]
        if have != expected[: len(have)]:
            raise EventError("E_PATH", f"device id {new_id} already holds other lines")
        for event in new_events[len(have) :]:
            writer.append(event)
        # The new lines are durable. Now the old files go back to the server's state.
        restored: list[str] = []
        removed: list[str] = []
        old_dir.mkdir(parents=True, exist_ok=True)
        for name in names:
            path = old_dir / name
            want = server.get(name)
            if want is None:
                if path.exists():
                    path.unlink()
                    removed.append(name)
            elif local.get(name) != want:
                _write_file_atomic(path, want, durable=durable)
                restored.append(name)
        if durable:
            fsync_dir(old_dir)
    return ForkResolution(
        True,
        old_device_id,
        new_id,
        len(moved_map),
        retargeted,
        dropped,
        moved_map,
        tuple(restored),
        tuple(removed),
    )
