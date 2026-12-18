"""Local sync bookkeeping: ``sync-state.json`` and ``device.json`` (contract 9.1, 9.4 step 7, 10.3).

``sync-state.json`` keeps, per device file, the offset and sha256 the server has confirmed, the
time of the last sync, and the list of sealed device ids (10.3 turn-off step 4). The confirmed
offsets may be thrown away: the server's state brings them back. The list of sealed ids exists
only here, so ``SyncState`` never drops it on its own. In profile P (contract 11.5) "confirmed"
means merged: the offset moves when ``main`` of the operator shows the bytes. The file also
keeps the last pull request (``pr``: number, state, labels, rejection codes) and a count of
merged pull requests, for the sync screen.

The own device id is kept in ``device.json``, outside ``sync-state.json`` because that file can
be discarded (9.6 step 6: the exact place was left open, this is the choice). The same file
holds the id a fork resolution is working on (so a crashed run continues with the same new id)
and the erasure request (K4 has no field in ``profile.json``, 10.2).

Every write goes to a temporary file, is flushed with ``full_fsync`` and renamed (9.4 step 7).
Only the standard library is used.
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sunreeview.ids import DEVICE_ID_RE
from sunreeview.store.eventlog import fsync_dir, full_fsync
from sunreeview.store.fsutil import O_BINARY, replace_file

__all__ = ["DeviceInfo", "FileOffset", "SyncState", "atomic_write"]

SYNC_STATE_VERSION = 1


def atomic_write(path: Path, data: bytes, mode: int = 0o644) -> None:
    """Write ``data`` through a temporary file, flush it and rename it over ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, mode)
    try:
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view) :]
            full_fsync(fd)
        finally:
            os.close(fd)
        replace_file(tmp, path)
        fsync_dir(path.parent)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@dataclass(frozen=True, slots=True)
class FileOffset:
    """The server's confirmed copy of one file: its size and the sha256 of those bytes."""

    size: int
    sha256: str


@dataclass(slots=True)
class SyncState:
    """Contents of ``sync-state.json``."""

    files: dict[str, FileOffset] = field(default_factory=dict)
    """Server path (``events/<device>/<name>``) to the confirmed offset."""
    last_sync_at: float | None = None
    sealed_devices: list[str] = field(default_factory=list)
    last_error: dict[str, Any] | None = None
    roster: str | None = None
    """The roster status the server reported last (``active``, ``pending``, ``erased`` ...)."""
    pr: dict[str, Any] | None = None
    """Profile P: the last pull request ``{number, state, labels, codes, url}``."""
    merged_prs: int = 0
    """Profile P: how many pull requests this app saw merged."""
    join_sent: str | None = None
    """sha256 of the ``join.json`` last committed (open enrollment). Neither code nor signature."""

    @classmethod
    def load(cls, path: Path) -> SyncState:
        data = _read_json(path)
        files: dict[str, FileOffset] = {}
        raw_files = data.get("files")
        if isinstance(raw_files, dict):
            for name, entry in raw_files.items():
                if (
                    isinstance(entry, dict)
                    and isinstance(entry.get("size"), int)
                    and isinstance(entry.get("sha256"), str)
                ):
                    files[str(name)] = FileOffset(entry["size"], entry["sha256"])
        sealed = data.get("sealed_devices")
        last = data.get("last_sync_at")
        error = data.get("last_error")
        roster = data.get("roster")
        pr = data.get("pr")
        merged = data.get("merged_prs")
        join_sent = data.get("join_sent")
        return cls(
            files,
            float(last) if isinstance(last, int | float) else None,
            [s for s in sealed if isinstance(s, str) and DEVICE_ID_RE.fullmatch(s)]
            if isinstance(sealed, list)
            else [],
            error if isinstance(error, dict) else None,
            roster if isinstance(roster, str) else None,
            pr if isinstance(pr, dict) and isinstance(pr.get("number"), int) else None,
            merged if isinstance(merged, int) and not isinstance(merged, bool) else 0,
            join_sent if isinstance(join_sent, str) else None,
        )

    def save(self, path: Path) -> None:
        data = {
            "version": SYNC_STATE_VERSION,
            "files": {
                k: {"size": v.size, "sha256": v.sha256} for k, v in sorted(self.files.items())
            },
            "last_sync_at": self.last_sync_at,
            "sealed_devices": sorted(set(self.sealed_devices)),
            "last_error": self.last_error,
            "roster": self.roster,
            "pr": self.pr,
            "merged_prs": self.merged_prs,
            "join_sent": self.join_sent,
        }
        atomic_write(path, (json.dumps(data, sort_keys=True, indent=1) + "\n").encode("utf-8"))

    def seal(self, device_id: str) -> None:
        """Seal a device: its lines after the confirmed offset are never sent (10.3)."""
        if device_id not in self.sealed_devices:
            self.sealed_devices.append(device_id)

    def is_sealed(self, device_id: str) -> bool:
        return device_id in self.sealed_devices

    def confirmed(self, server_path: str) -> int:
        entry = self.files.get(server_path)
        return entry.size if entry is not None else 0


@dataclass(slots=True)
class DeviceInfo:
    """Contents of ``device.json``."""

    device_id: str | None = None
    pending_fork_id: str | None = None
    """The new device id of a fork resolution that has started (retry uses the same id)."""
    erasure_requested_at: str | None = None
    erasure_sent: bool = False

    @classmethod
    def load(cls, path: Path) -> DeviceInfo:
        data = _read_json(path)

        def dev(key: str) -> str | None:
            value = data.get(key)
            return value if isinstance(value, str) and DEVICE_ID_RE.fullmatch(value) else None

        at = data.get("erasure_requested_at")
        return cls(
            dev("device_id"),
            dev("pending_fork_id"),
            at if isinstance(at, str) else None,
            data.get("erasure_sent") is True,
        )

    def save(self, path: Path) -> None:
        data = {
            "device_id": self.device_id,
            "pending_fork_id": self.pending_fork_id,
            "erasure_requested_at": self.erasure_requested_at,
            "erasure_sent": self.erasure_sent,
        }
        atomic_write(path, (json.dumps(data, sort_keys=True, indent=1) + "\n").encode("utf-8"))
