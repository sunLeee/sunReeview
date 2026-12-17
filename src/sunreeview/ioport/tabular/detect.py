"""Tell what kind of import source a path is, from its extension and its first bytes.

``detect`` reads at most a few KiB, never follows a symbolic link and never raises for a bad
file: it answers ``None``.
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from sunreeview.ioport.tabular.common import sniff_utf16

KIND_APKG = "apkg"
KIND_TABLE = "table"  # CSV, TSV or an Anki text export
KIND_JSON = "json"
KIND_MEDIA = "media"
KIND_FOLDER = "folder"

MEDIA_EXTENSIONS = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp",
        ".mp3", ".ogg", ".oga", ".wav", ".m4a", ".flac", ".opus",
        ".mp4", ".webm", ".ogv", ".mov",
    }
)  # fmt: skip
TABLE_EXTENSIONS = (".csv", ".tsv")

_ZIP_MAGIC = b"PK\x03\x04"
_PEEK_BYTES = 4096
# An Anki text export starts with "#separator:tab" or "tags:foo" (BOM allowed).
_TEXT_HEADER = re.compile(r"\A﻿?(?:#[A-Za-z ]{2,20}:|tags:)")


def peek(path: Path, size: int = _PEEK_BYTES) -> bytes:
    """The first ``size`` bytes of a regular file, or ``b""`` if it cannot be read."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as handle:
            return handle.read(size)
    except OSError:
        return b""


def has_text_header(head: bytes) -> bool:
    """True if the bytes start with an Anki text header directive."""
    for encoding in ("utf-8", "utf-16"):
        if _TEXT_HEADER.match(head.decode(encoding, "ignore")):
            return True
    return False


def _looks_binary(head: bytes) -> bool:
    return sniff_utf16(head) is None and b"\x00" in head


def detect(path: Path) -> str | None:
    """Return ``"apkg"``, ``"table"``, ``"json"``, ``"media"``, ``"folder"`` or ``None``."""
    try:
        mode = path.lstat().st_mode
    except OSError:
        return None
    if stat.S_ISLNK(mode):
        return None
    if stat.S_ISDIR(mode):
        return KIND_FOLDER
    if not stat.S_ISREG(mode):
        return None
    suffix = path.suffix.lower()
    if suffix in MEDIA_EXTENSIONS:
        return KIND_MEDIA
    head = peek(path)
    if suffix == ".apkg" or (suffix == "" and head.startswith(_ZIP_MAGIC)):
        return KIND_APKG if head.startswith(_ZIP_MAGIC) else None
    if suffix == ".json":
        text = head.removeprefix(b"\xef\xbb\xbf").lstrip()
        return KIND_JSON if text[:1] in (b"{", b"[") else None
    if suffix in TABLE_EXTENSIONS:
        return None if _looks_binary(head) else KIND_TABLE
    if suffix == ".txt" and has_text_header(head):
        return KIND_TABLE
    return None
