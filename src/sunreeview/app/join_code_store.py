"""The teacher's private copy of the join code (2026-12-21 decision).

The records repository is public and only holds the derived public key, so the plain code can
never go there. The ops CLI (``set-join-code``, ``init-records-repo``) saves the code here, and
the teacher-mode screen shows it on request. The file lives in the app data folder, mode 0600
(the folder 0700). Windows does not enforce these modes: there the file is protected only by
the user profile. The learner machines never have this file.

Standard library only (plus the app's own atomic write), so the CLI handlers can use it.
"""

from __future__ import annotations

from pathlib import Path

from sunreeview.app.paths import ensure_data_dir
from sunreeview.app.syncstate import atomic_write

__all__ = ["JOIN_CODE_FILE", "read_join_code", "save_join_code"]

JOIN_CODE_FILE = "join-code"


def save_join_code(data_dir: Path, code: str) -> None:
    """Replace the stored code atomically (temporary file created 0600, then renamed)."""
    ensure_data_dir(data_dir)
    atomic_write(data_dir / JOIN_CODE_FILE, (code + "\n").encode("utf-8"), 0o600)


def read_join_code(data_dir: Path) -> str | None:
    """The stored code, or ``None`` when there is no usable file (a learner machine)."""
    try:
        text = (data_dir / JOIN_CODE_FILE).read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return text.strip() or None
