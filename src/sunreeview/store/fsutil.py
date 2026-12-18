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
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

__all__ = [
    "CREATE_NO_WINDOW",
    "IS_WINDOWS",
    "O_BINARY",
    "REPLACE_ATTEMPTS",
    "REPLACE_DELAY_S",
    "replace_file",
]

IS_WINDOWS: bool = sys.platform == "win32"
"""Read as ``fsutil.IS_WINDOWS`` so a test can switch the Windows branches on a POSIX host."""

O_BINARY: int = getattr(os, "O_BINARY", 0)
"""``os.O_BINARY`` on Windows, ``0`` elsewhere."""

CREATE_NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)
"""``subprocess.CREATE_NO_WINDOW`` on Windows, ``0`` elsewhere."""

REPLACE_ATTEMPTS = 8
REPLACE_DELAY_S = 0.025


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
