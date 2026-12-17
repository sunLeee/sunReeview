"""Helpers shared by the tabular readers: guid, deck paths, safe file reads, result collector.

Everything here treats its input as untrusted. Nothing here writes outside the work folder.
"""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from sunreeview.ioport.model import (
    ImportedDeck,
    ImportedMedia,
    ImportedNote,
    ImportedNotetype,
    ImportedPackage,
    ImportLimits,
    ImportNotice,
    LimitExceededError,
    PackageImportError,
    UnsafePackageError,
    UnsupportedFormatError,
)

DECK_SEPARATOR = "::"
MAX_GUID_BYTES = 255
MAX_WARNINGS = 200
MAX_TAG_COUNT = 200


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def split_deck_name(name: str, limits: ImportLimits) -> tuple[str, ...]:
    """Split an Anki style deck name (``A::B``) into a path. Empty parts are dropped."""
    parts = tuple(p.strip() for p in nfc(name).split(DECK_SEPARATOR))
    parts = tuple(p for p in parts if p and "\x00" not in p)
    limits.check("depth", len(parts))
    return parts


def stable_guid(
    identity: str,
    notetype_key: str,
    raw_fields: Iterable[str],
    deck_path: tuple[str, ...] = (),
    occurrence: int = 0,
) -> str:
    """A guid that is the same on every import of the same content at the same place.

    The input is the source identity (relative path), the notetype key, the deck, and the
    normalized fields (NFC, line ends as ``\\n``, outer blanks removed). ``occurrence`` tells
    apart identical rows of one file.
    """
    norm = [nfc(f).replace("\r\n", "\n").replace("\r", "\n").strip() for f in raw_fields]
    parts = [nfc(identity), notetype_key, DECK_SEPARATOR.join(deck_path), "\x1f".join(norm)]
    if occurrence:
        parts.append(str(occurrence))
    digest = hashlib.sha256(("sunreeview/tabular/v1\0" + "\0".join(parts)).encode()).hexdigest()
    return digest[:24]


class GuidMaker:
    """Makes ``stable_guid`` values for one source and tells identical rows apart."""

    def __init__(self, identity: str) -> None:
        self.identity = identity
        self._seen: dict[str, int] = {}

    def make(self, notetype_key: str, raw_fields: Iterable[str], deck_path: tuple[str, ...]) -> str:
        fields = list(raw_fields)
        base = stable_guid(self.identity, notetype_key, fields, deck_path)
        count = self._seen.get(base, 0)
        self._seen[base] = count + 1
        return (
            base
            if count == 0
            else stable_guid(self.identity, notetype_key, fields, deck_path, count)
        )


def valid_guid(guid: str) -> bool:
    return bool(guid) and len(guid.encode("utf-8", "replace")) <= MAX_GUID_BYTES


def clean_tags(tags: Iterable[str]) -> tuple[str, ...]:
    """Drop empty and repeated tags, keep the order, cap the count."""
    seen: dict[str, None] = {}
    for tag in tags:
        tag = nfc(tag).strip()
        if tag and tag not in seen and len(seen) < MAX_TAG_COUNT:
            seen[tag] = None
    return tuple(seen)


def clip_field(
    value: str, limits: ImportLimits, sink: Collector, source_ref: str, what: str = "field"
) -> str:
    """Cut a value to ``max_field_bytes`` (UTF-8) and tell the user."""
    limit = limits.max_field_bytes
    if len(value) * 4 <= limit or len(value.encode("utf-8", "replace")) <= limit:
        return value
    sink.warn("W_TRUNCATED", f"{what} is longer than {limit} bytes and was cut", source_ref)
    return value.encode("utf-8", "replace")[:limit].decode("utf-8", "ignore")


def read_file_limited(path: Path, limit: int, *, source_ref: str | None = None) -> bytes:
    """Read a regular file of at most ``limit`` bytes. Links and special files are refused."""
    try:
        st = path.lstat()
    except OSError as exc:
        raise PackageImportError(
            f"cannot read {path.name}: {exc.strerror}", source_ref=source_ref
        ) from exc
    if stat.S_ISLNK(st.st_mode):
        raise UnsafePackageError(f"{path.name} is a symbolic link", source_ref=source_ref)
    if not stat.S_ISREG(st.st_mode):
        raise UnsupportedFormatError(f"{path.name} is not a regular file", source_ref=source_ref)
    if st.st_size > limit:
        raise LimitExceededError(
            f"{path.name} has {st.st_size} bytes, the limit is {limit}", source_ref=source_ref
        )
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as handle:
            data = handle.read(limit + 1)
    except OSError as exc:
        raise PackageImportError(
            f"cannot read {path.name}: {exc.strerror}", source_ref=source_ref
        ) from exc
    if len(data) > limit:
        raise LimitExceededError(f"{path.name} grew above the limit {limit}", source_ref=source_ref)
    return data


def sniff_utf16(head: bytes) -> str | None:
    """The UTF-16 codec name if the bytes look like UTF-16 text (BOM, or ASCII with NULs)."""
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    head = head[:512]
    if len(head) < 4:
        return None
    even, odd = head[0::2], head[1::2]
    for codec, nul_side, other in (("utf-16-le", odd, even), ("utf-16-be", even, odd)):
        if 5 * nul_side.count(0) >= 4 * len(nul_side) and 0 not in other:
            return codec
    return None


def decode_text(data: bytes, *, source_ref: str | None = None) -> str:
    """Decode UTF-8 (with or without BOM) or UTF-16 (BOM, or NUL bytes as the hint)."""
    encoding = sniff_utf16(data) or ("utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8")
    try:
        return data.decode(encoding)
    except UnicodeDecodeError:
        raise UnsupportedFormatError(
            "the text is not valid UTF-8 or UTF-16", source_ref=source_ref
        ) from None


@dataclass
class Collector:
    """Collects the parts of an ``ImportedPackage`` while a reader works."""

    limits: ImportLimits
    notetypes: dict[str, ImportedNotetype] = field(default_factory=dict)
    notes: list[ImportedNote] = field(default_factory=list)
    media: list[ImportedMedia] = field(default_factory=list)
    decks: dict[tuple[str, ...], ImportedDeck] = field(default_factory=dict)
    warnings: list[ImportNotice] = field(default_factory=list)
    _omitted: int = 0

    def warn(self, code: str, message: str, source_ref: str | None = None) -> None:
        if len(self.warnings) < MAX_WARNINGS:
            self.warnings.append(ImportNotice(code, message, source_ref))
        else:
            self._omitted += 1

    def add_notetype(self, notetype: ImportedNotetype) -> None:
        self.notetypes.setdefault(notetype.key, notetype)

    def add_deck(
        self, path: tuple[str, ...], description: str = "", ref: str | None = None
    ) -> None:
        """Register a deck and all its parents."""
        for i in range(1, len(path) + 1):
            prefix = path[:i]
            if prefix not in self.decks:
                desc = description if i == len(path) else ""
                self.decks[prefix] = ImportedDeck(prefix, desc, ref)
            elif i == len(path) and description and not self.decks[prefix].description:
                self.decks[prefix] = ImportedDeck(prefix, description, ref)

    def add_note(self, note: ImportedNote) -> None:
        self.limits.check("notes", len(self.notes) + 1, source_ref=note.source_ref)
        self.notes.append(note)
        self.add_deck(note.deck_path)

    def merge(self, other: Collector) -> None:
        """Take over everything ``other`` collected (it must not be used afterwards)."""
        for notetype in other.notetypes.values():
            self.add_notetype(notetype)
        for note in other.notes:
            self.add_note(note)
        for deck in other.decks.values():
            self.add_deck(deck.path, deck.description, deck.source_ref)
        self.media.extend(other.media)
        for notice in other.warnings:
            self.warn(notice.code, notice.message, notice.source_ref)
        self._omitted += other._omitted

    def build(self, source_format: str, workdir: Path | None = None) -> ImportedPackage:
        if self._omitted:
            self.warnings.append(
                ImportNotice("W_NOTE_SKIPPED", f"{self._omitted} more warnings were left out")
            )
            self._omitted = 0
        return ImportedPackage(
            source_format=source_format,
            notetypes=tuple(self.notetypes.values()),
            notes=tuple(self.notes),
            media=tuple(self.media),
            decks=tuple(self.decks[k] for k in sorted(self.decks)),
            warnings=tuple(self.warnings),
            workdir=workdir,
        )


def make_workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="sunreeview-import-"))


class Budget:
    """Counts the files and bytes a reader has read, against the limits of one import."""

    def __init__(self, limits: ImportLimits) -> None:
        self.limits = limits
        self.files = 0
        self.bytes = 0

    def count_file(self, source_ref: str | None = None) -> None:
        self.files += 1
        self.limits.check("files", self.files, source_ref=source_ref)

    def add_bytes(self, size: int, source_ref: str | None = None) -> None:
        self.bytes += size
        self.limits.check("expanded_bytes", self.bytes, source_ref=source_ref)

    def read(self, path: Path, source_ref: str | None = None, *, counted: bool = False) -> bytes:
        """Read one file of at most ``max_bytes``. ``counted`` is True if the caller already
        counted the file (a folder walk counts every entry)."""
        if not counted:
            self.count_file(source_ref)
        data = read_file_limited(path, self.limits.max_bytes, source_ref=source_ref)
        self.add_bytes(len(data), source_ref)
        return data
