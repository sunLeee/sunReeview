"""Small file-system helpers that behave the same on POSIX and Windows.

* ``O_BINARY``: pass it to ``os.open`` for every data file. On Windows the C runtime opens a
  descriptor in text mode otherwise and ``os.write`` turns each LF into CR LF, which the
  contract forbids (6.10: UTF-8, LF only; 2026-12-17 decision: Windows support). It is ``0``
  where the flag does not exist.
* ``CREATE_NO_WINDOW``: pass it as ``creationflags`` to every ``subprocess.run`` that starts a
  console program (git, openssl, LaTeX). The windowed app has no console, so Windows opens a
  new visible console window for each such child without it. It is ``0`` (the default) where
  the flag does not exist.
* ``replace_file``: ``os.replace`` that retries a short while on Windows, where a rename over
  a file that another handle has open (a reader, a virus scanner) raises ``PermissionError``.
* ``full_fsync`` and ``fsync_dir``: durable flushes, ``F_FULLFSYNC`` on macOS (6.10 rule 3).
* ``write_all`` and ``atomic_write``: write every byte of a buffer, and replace a file in one
  step (temporary file, flush, rename, directory flush). Every data file that must survive a
  crash is written through ``atomic_write``.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

try:  # POSIX only; typed ``Any`` because it does not exist on Windows.
    import fcntl as _fcntl_module

    fcntl: Any = _fcntl_module
except ImportError:  # pragma: no cover - exercised only on Windows
    fcntl = None

__all__ = [
    "CREATE_NO_WINDOW",
    "IS_WINDOWS",
    "O_BINARY",
    "REPLACE_ATTEMPTS",
    "REPLACE_DELAY_S",
    "atomic_write",
    "fsync_dir",
    "full_fsync",
    "replace_file",
    "write_all",
]

IS_WINDOWS: bool = sys.platform == "win32"
"""Read as ``fsutil.IS_WINDOWS`` so a test can switch the Windows branches on a POSIX host."""

O_BINARY: int = getattr(os, "O_BINARY", 0)
"""``os.O_BINARY`` on Windows, ``0`` elsewhere."""

CREATE_NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)
"""``subprocess.CREATE_NO_WINDOW`` on Windows, ``0`` elsewhere."""

REPLACE_ATTEMPTS = 8
REPLACE_DELAY_S = 0.025

_F_FULLFSYNC = 51
"""``F_FULLFSYNC`` on macOS (``fcntl`` exposes it, the number is the fallback)."""


def replace_file(src: str | Path, dst: str | Path) -> None:
    """Rename ``src`` over ``dst``; on Windows retry briefly while another handle blocks it."""
    attempt = 0
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            attempt += 1
            if not IS_WINDOWS or attempt >= REPLACE_ATTEMPTS:
                raise
            time.sleep(REPLACE_DELAY_S * attempt)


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
    if IS_WINDOWS:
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


def write_all(fd: int, data: bytes) -> None:
    """Write every byte of ``data``; ``os.write`` may take only part of it."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def atomic_write(path: Path, data: bytes, mode: int = 0o644, *, durable: bool = True) -> None:
    """Write ``data`` through a temporary file, flush it and rename it over ``path``.

    A crash leaves the old or the new file, never half of one, and a failure removes the
    temporary file. ``durable=False`` skips both flushes for a caller that flushes the folder
    itself or can rebuild the file (a test or bulk path); the rename is still atomic.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, mode)
    try:
        try:
            write_all(fd, data)
            if durable:
                full_fsync(fd)
        finally:
            os.close(fd)
        replace_file(tmp, path)
        if durable:
            fsync_dir(path.parent)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
