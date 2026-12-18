"""Single-instance lock and app data folder (requirement 6, lifecycle step 1).

The lock is an OS file lock on ``<app data>/sunreeview/instance.lock``. The OS drops it when
the process dies, so a crashed run never leaves a stale lock. The running instance also writes
``instance.json`` (pid and port, never a token) so a second run can point to it. This lock is
not the writer lock of the event log.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import IO, Any

from sunreeview.store.fsutil import replace_file

if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
    import msvcrt
else:
    import fcntl

DATA_DIR_ENV = "SUNREEVIEW_DATA_DIR"
LOCK_NAME = "instance.lock"
INFO_NAME = "instance.json"
FOCUS_NAME = "focus.request"


def app_data_dir(env: Mapping[str, str] | None = None, platform: str | None = None) -> Path:
    """Return the ``sunreeview`` folder inside the OS app data folder.

    ``SUNREEVIEW_DATA_DIR`` replaces the whole folder (used by tests and portable runs).
    """
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    override = env.get(DATA_DIR_ENV)
    if override:
        return Path(override)
    home = Path(env.get("HOME") or env.get("USERPROFILE") or Path.home())
    if platform == "darwin":
        # The folder name of the app bundle. The default macOS volume ignores case, so an
        # older "sunreeview" folder is the same folder.
        return home / "Library" / "Application Support" / "sunReeview"
    if platform == "win32":
        base = env.get("APPDATA")
        return (Path(base) if base else home / "AppData" / "Roaming") / "sunreeview"
    xdg = env.get("XDG_DATA_HOME")
    return (Path(xdg) if xdg else home / ".local" / "share") / "sunreeview"


def request_focus(data_dir: Path) -> bool:
    """Ask the running instance to bring its window forward. True when the request was written.

    A second start has no launch value (it is one-time and belongs to the first run), so it
    cannot open the running server. It leaves a marker file in the owner-only data folder
    instead; the running window reads it with ``take_focus_request``.
    """
    try:
        (data_dir / FOCUS_NAME).write_text("1\n", encoding="utf-8", newline="\n")
    except OSError:
        return False
    return True


def take_focus_request(data_dir: Path) -> bool:
    """True once for each ``request_focus`` call; the marker is removed."""
    try:
        (data_dir / FOCUS_NAME).unlink()
    except OSError:
        return False
    return True


class InstanceLock:
    """Non-blocking whole-app lock. Use ``acquire()`` then ``release()``."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._handle: IO[bytes] | None = None

    @property
    def lock_path(self) -> Path:
        return self.data_dir / LOCK_NAME

    @property
    def info_path(self) -> Path:
        return self.data_dir / INFO_NAME

    def acquire(self) -> bool:
        """Take the lock. Returns False when another process holds it."""
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle = open(self.lock_path, "a+b")  # kept open for the life of the process
        try:
            if sys.platform == "win32":  # pragma: no cover
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        with contextlib.suppress(OSError):
            self.info_path.unlink()
        try:
            if sys.platform == "win32":  # pragma: no cover
                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        except OSError:  # pragma: no cover - closing the handle drops the lock anyway
            pass
        self._handle.close()
        self._handle = None

    def write_info(self, port: int) -> None:
        """Record where the running instance listens. Holds no secret."""
        tmp = self.info_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8", newline="\n"
        )
        replace_file(tmp, self.info_path)

    def read_info(self) -> dict[str, Any] | None:
        """Return the info of the instance that holds the lock, or None if unreadable."""
        try:
            data = json.loads(self.info_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if isinstance(data, dict) and isinstance(data.get("port"), int):
            return data
        return None
