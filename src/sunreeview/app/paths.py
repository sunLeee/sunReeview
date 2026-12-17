"""Where the app keeps its data, and where the bundled files are.

The data folder is the OS app data folder (``sunreeview`` inside it) or
``$SUNREEVIEW_DATA_DIR``. Nothing here reads the collection itself.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from sunreeview.web.instance import DATA_DIR_ENV, app_data_dir

__all__ = [
    "DATA_DIR_ENV",
    "FIRST_RUN_MARKER",
    "bundle_root",
    "display_path",
    "ensure_data_dir",
    "first_run_pending",
    "is_frozen",
    "mark_first_run_done",
    "resolve_data_dir",
]

FIRST_RUN_MARKER = "first_run_done"


def is_frozen() -> bool:
    """True inside a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path | None:
    """Folder that holds the bundled data files, or None outside a bundle."""
    root = getattr(sys, "_MEIPASS", None)
    return Path(root) if root else None


def resolve_data_dir(explicit: Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """The data folder: ``explicit`` (``--data-dir``), else the env override, else the OS one."""
    return explicit if explicit is not None else app_data_dir(env)


def ensure_data_dir(path: Path) -> Path:
    """Create the data folder (owner only) when it does not exist yet."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def display_path(path: Path) -> str:
    """The path with the home folder written as ``~``, for the first-run hint."""
    home = os.path.expanduser("~")
    text = str(path)
    if home and home != os.sep and (text == home or text.startswith(home + os.sep)):
        return "~" + text[len(home) :]
    return text


def first_run_pending(data_dir: Path) -> bool:
    """True until the user dismissed the first-run hint."""
    return not (data_dir / FIRST_RUN_MARKER).exists()


def mark_first_run_done(data_dir: Path) -> None:
    ensure_data_dir(data_dir)
    (data_dir / FIRST_RUN_MARKER).write_text("1\n", encoding="utf-8", newline="\n")
