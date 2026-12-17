"""Move the local learner folder to the GitHub id folder at the first consent (2026-12-17 decision).

Local mode keeps its event log in ``<data>/local/learners/1/``. A learner who logs in and agrees
gets the folder ``<data>/sunreeview/<github id>/`` (contract 9.1). The simplest way to keep every
event line byte for byte is to rename the whole folder: no line is read, copied or rewritten.
A rename is atomic on one file system, so after a crash the data sits in one of the two places.

The pointer ``<data>/sunreeview/active-learner.json`` says which github id owns the local data. It
is written before the rename. ``learner_layout`` finishes a rename that a crash left undone, so the
study code always opens the folder that holds the lines. Nothing is ever deleted here: when the
target folder already exists, the old folder stays where it is and the target is used as it is.

Only the standard library is used.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sunreeview.app.syncstate import atomic_write
from sunreeview.store.eventlog import LocalLayout
from sunreeview.store.fsutil import replace_file

__all__ = ["LOCAL_LEARNER_ID", "active_github_id", "adopt_local", "learner_layout"]

LOCAL_LEARNER_ID = "1"
ACTIVE_NAME = "active-learner.json"


def _old_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "local" / "learners" / LOCAL_LEARNER_ID


def _pointer(data_dir: Path) -> Path:
    return Path(data_dir) / "sunreeview" / ACTIVE_NAME


def active_github_id(data_dir: Path) -> int | None:
    """The github id that owns the local data, or None while it is still in local mode."""
    try:
        data: Any = json.loads(_pointer(data_dir).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    value = data.get("github_id") if isinstance(data, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _finish_move(data_dir: Path, gid: int) -> LocalLayout:
    """Rename the old folder to the id folder when that is still to do. Never overwrite."""
    new = LocalLayout.for_user(data_dir, str(gid))
    old = _old_dir(data_dir)
    if old.is_dir() and not new.data_dir.exists():
        new.data_dir.parent.mkdir(parents=True, exist_ok=True)
        replace_file(old, new.data_dir)
    return new


def learner_layout(data_dir: Path) -> LocalLayout:
    """The folder the study code opens: the id folder after an adoption, else the local one."""
    gid = active_github_id(data_dir)
    if gid is None:
        return LocalLayout(_old_dir(data_dir))
    return _finish_move(Path(data_dir), gid)


def adopt_local(data_dir: Path, gid: int) -> LocalLayout:
    """Make the id folder the home of the local data (first consent). Idempotent.

    Without a pointer and without local data nothing is moved; the pointer is still written so
    that the study code uses the id folder from the next start on.
    """
    data_dir = Path(data_dir)
    current = active_github_id(data_dir)
    if current is not None and current != gid:
        return LocalLayout.for_user(data_dir, str(current))  # one active profile per user
    atomic_write(_pointer(data_dir), (json.dumps({"github_id": gid}) + "\n").encode("utf-8"))
    return _finish_move(data_dir, gid)
