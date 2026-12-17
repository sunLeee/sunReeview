"""Path safety for files that are served from inside a root folder (requirement 7).

``ensure_safe_path`` is the port of Anki's mediasrv check, tightened: it rejects ``..``
segments, absolute paths (POSIX, Windows drive and UNC), NUL bytes, backslashes, ``:`` in a
segment (NTFS alternate data streams) and every symbolic link on the way, whether or not the
link would point outside the root.
"""

from __future__ import annotations

from pathlib import Path


class UnsafePathError(ValueError):
    """The requested path is not allowed. The message names the rule, never the path."""


def ensure_safe_path(root: Path, relative: str) -> Path:
    """Return the absolute path of ``relative`` below ``root`` or raise ``UnsafePathError``.

    The returned path may not exist; the caller decides between 404 and serving it. ``root``
    itself may be reached through a symbolic link (``/tmp`` on macOS); only the part below it
    is checked for links.
    """
    if not isinstance(relative, str) or not relative:
        raise UnsafePathError("empty path")
    if "\x00" in relative:
        raise UnsafePathError("NUL byte in path")
    if "\\" in relative:
        raise UnsafePathError("backslash in path")
    if relative.startswith("/"):
        raise UnsafePathError("absolute path")
    segments = [part for part in relative.split("/") if part not in ("", ".")]
    if not segments:
        raise UnsafePathError("empty path")
    for part in segments:
        if part == "..":
            raise UnsafePathError("parent directory segment")
        if ":" in part:
            raise UnsafePathError("colon in path segment")
    root_resolved = root.resolve(strict=True)
    current = root_resolved
    for part in segments:
        current = current / part
        if current.is_symlink():
            raise UnsafePathError("symbolic link in path")
    resolved = current.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise UnsafePathError("path leaves the root")
    return resolved
