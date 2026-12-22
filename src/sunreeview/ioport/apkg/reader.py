"""``ApkgReader``: reads Anki ``.apkg`` packages of format V11 (legacy) and V18 (latest).

A package is a zip file. The version is in the ``meta`` member (protobuf). Without ``meta`` the
package is a legacy one: ``collection.anki21`` if present, else ``collection.anki2``. Version 3
(V18) packages hold ``collection.anki21b`` and compress the collection, the media list and every
media file with zstd. Legacy packages keep the media list as a JSON object.

The package is untrusted. The reader checks the file size, the member count, the member names,
the compression ratio and the total number of decompressed bytes (counted while decompressing,
not taken from the declared sizes). Media is written to a work folder under generated names,
never under the names from the package.

Ported from Anki (commit d0d3522): the package layout and version rules from
``rslib/src/import_export/package/meta.rs`` and ``media.rs``, and the safe file name rule from
``rslib/io/src/lib.rs`` (``filename_is_safe``).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from typing import BinaryIO, cast

from sunreeview.ioport.apkg import _proto
from sunreeview.ioport.apkg._collection import read_collection
from sunreeview.ioport.apkg._zstd import open_zstd
from sunreeview.ioport.model import (
    DEFAULT_LIMITS,
    CorruptPackageError,
    ImportedMedia,
    ImportedPackage,
    ImportLimits,
    ImportNotice,
    LimitExceededError,
    PackageImportError,
    TooNewError,
    UnsafePackageError,
    UnsupportedFormatError,
)

ZIP_MAGIC = b"PK\x03\x04"
# Package versions of ``meta`` (proto PackageMetadata.Version).
_LEGACY1, _LEGACY2, _LATEST = 1, 2, 3
_COLLECTION_BY_VERSION = {
    _LEGACY1: "collection.anki2",
    _LEGACY2: "collection.anki21",
    _LATEST: "collection.anki21b",
}
# A member above this size and above this compression ratio is a decompression bomb.
RATIO_CHECK_MIN_BYTES = 1 << 20
MAX_COMPRESSION_RATIO = 1000
_CHUNK = 1 << 16
_MAX_META_BYTES = 1024
_MAX_MISSING_NOTICES = 50
_DRIVE = re.compile(r"^[A-Za-z]:")


class _Budget:
    """Counts decompressed bytes against ``max_expanded_bytes``."""

    def __init__(self, limits: ImportLimits) -> None:
        self.limits = limits
        self.total = 0

    def add(self, size: int) -> None:
        self.total += size
        self.limits.check("expanded_bytes", self.total)


def _unsafe_member(name: str) -> bool:
    if not name or "\x00" in name or name.startswith(("/", "\\")) or "\\" in name:
        return True
    if _DRIVE.match(name):
        return True
    return any(part == ".." for part in name.split("/"))


def media_name_is_safe(name: str) -> bool:
    """True for a plain file name: no separators, no drive, no dot names, no control chars."""
    if not name or name in (".", "..") or len(name) > 1024:
        return False
    if "/" in name or "\\" in name or _DRIVE.match(name):
        return False
    return not any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name)


class ApkgReader:
    """Reader for ``.apkg`` files. Satisfies the ``PackageReader`` protocol."""

    name = "apkg"
    extensions = (".apkg",)

    def sniff(self, path: Path) -> bool:
        try:
            with path.open("rb") as handle:
                return handle.read(4) == ZIP_MAGIC
        except OSError:
            return False

    def read(self, path: Path, limits: ImportLimits = DEFAULT_LIMITS) -> ImportedPackage:
        ref = path.name
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise UnsupportedFormatError(f"cannot read {ref}: {exc}", source_ref=ref) from exc
        if not path.is_file():
            raise UnsupportedFormatError(f"{ref} is not a file", source_ref=ref)
        limits.check("bytes", size, source_ref=ref)
        if not self.sniff(path):
            raise UnsupportedFormatError(f"{ref} is not a zip file", source_ref=ref)
        # The scratch folder is the work folder: ``cleanup()`` removes all of it.
        scratch = Path(tempfile.mkdtemp(prefix="sunreeview-apkg-"))
        try:
            return self._read(path, limits, scratch)
        except PackageImportError:
            shutil.rmtree(scratch, ignore_errors=True)
            raise
        except zipfile.BadZipFile as exc:
            shutil.rmtree(scratch, ignore_errors=True)
            raise CorruptPackageError(f"{ref}: damaged zip file ({exc})", source_ref=ref) from exc
        except Exception as exc:
            shutil.rmtree(scratch, ignore_errors=True)
            raise CorruptPackageError(
                f"{ref}: cannot read the package ({exc!r})", source_ref=ref
            ) from exc

    # -- internals ---------------------------------------------------------------------------

    def _read(self, path: Path, limits: ImportLimits, scratch: Path) -> ImportedPackage:
        budget = _Budget(limits)
        with zipfile.ZipFile(path) as archive:
            members = _check_members(archive, limits)
            version = _package_version(archive, members)
            compressed = version == _LATEST
            collection = _COLLECTION_BY_VERSION[version]
            if collection not in members:
                raise UnsupportedFormatError(
                    f"{path.name}: the package has no {collection}", source_ref=path.name
                )
            db_path = scratch / "collection.sqlite"
            with db_path.open("wb") as out:
                _copy(archive, collection, compressed, out, budget)
            entries = _media_entries(archive, members, compressed, limits, budget)
            data = read_collection(db_path, collection, limits)
            db_path.unlink()
            warnings = list(data.warnings)
            media = _extract_media(
                archive, members, entries, compressed, scratch, limits, budget, warnings
            )
        _note_missing_refs(data.media_refs, media, warnings)
        if not media:
            shutil.rmtree(scratch, ignore_errors=True)
        return ImportedPackage(
            source_format="apkg-v18" if version == _LATEST else "apkg-v11",
            notetypes=tuple(data.notetypes),
            notes=tuple(data.notes),
            media=tuple(media),
            decks=tuple(data.decks),
            warnings=tuple(warnings),
            workdir=scratch if media else None,
        )


def _check_members(archive: zipfile.ZipFile, limits: ImportLimits) -> dict[str, zipfile.ZipInfo]:
    infos = archive.infolist()
    limits.check("files", len(infos))
    members: dict[str, zipfile.ZipInfo] = {}
    declared = 0
    for info in infos:
        name = info.filename
        if _unsafe_member(name):
            raise UnsafePackageError(f"unsafe member name {name!r}")
        if name in members:
            raise UnsafePackageError(f"member {name!r} appears twice")
        if info.flag_bits & 0x1:
            raise UnsupportedFormatError(f"member {name!r} is encrypted")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise UnsafePackageError(f"member {name!r} is a link")
        if info.file_size > RATIO_CHECK_MIN_BYTES and info.file_size > MAX_COMPRESSION_RATIO * max(
            info.compress_size, 1
        ):
            raise LimitExceededError(f"member {name!r} has a compression ratio above the limit")
        declared += info.file_size
        limits.check("expanded_bytes", declared)
        members[name] = info
    return members


def _package_version(archive: zipfile.ZipFile, members: dict[str, zipfile.ZipInfo]) -> int:
    if "meta" not in members:
        return _LEGACY2 if "collection.anki21" in members else _LEGACY1
    if members["meta"].file_size > _MAX_META_BYTES:
        raise CorruptPackageError("the meta member is too large")
    version = 0
    for number, _, value in _proto.iter_fields(archive.read("meta")):
        if number == 1:
            version = _proto.int_of(value)
    if version not in _COLLECTION_BY_VERSION:
        raise TooNewError(f"package version {version} is not known")
    return version


def _open_member(archive: zipfile.ZipFile, name: str, compressed: bool) -> BinaryIO:
    # ZipFile.open is typed IO[bytes]; the object is a binary stream
    raw = cast(BinaryIO, archive.open(name))
    return open_zstd(raw) if compressed else raw


def _copy(
    archive: zipfile.ZipFile,
    name: str,
    compressed: bool,
    out: BinaryIO,
    budget: _Budget,
    *,
    max_size: int | None = None,
    digest: hashlib._Hash | None = None,
) -> int:
    """Decompress one member into ``out`` in chunks. Returns the number of bytes written."""
    size = 0
    with _open_member(archive, name, compressed) as source:
        while chunk := source.read(_CHUNK):
            size += len(chunk)
            budget.add(len(chunk))
            if max_size is not None and size > max_size:
                raise LimitExceededError(f"member {name!r} is above the size limit {max_size}")
            if digest is not None:
                digest.update(chunk)
            out.write(chunk)
    return size


class _Entry:
    __slots__ = ("member", "name", "sha1")

    def __init__(self, member: str, name: str, sha1: bytes | None) -> None:
        self.member = member
        self.name = name
        self.sha1 = sha1


def _media_entries(
    archive: zipfile.ZipFile,
    members: dict[str, zipfile.ZipInfo],
    compressed: bool,
    limits: ImportLimits,
    budget: _Budget,
) -> list[_Entry]:
    if "media" not in members:
        return []
    from io import BytesIO

    buffer = BytesIO()
    _copy(archive, "media", compressed, buffer, budget, max_size=limits.max_media_bytes)
    raw = buffer.getvalue()
    entries: list[_Entry] = []
    if compressed:
        for number, _, value in _proto.iter_fields(raw):
            if number != 1:
                continue
            limits.check("files", len(entries) + 1)
            name, sha1 = "", b""
            for inner, _, inner_value in _proto.iter_fields(_proto.bytes_of(value)):
                if inner == 1:
                    name = _proto.text_of(inner_value)
                elif inner == 3:
                    sha1 = _proto.bytes_of(inner_value)
            if len(sha1) != 20:
                raise CorruptPackageError(f"media entry {len(entries)} has a bad sha1")
            entries.append(_Entry(str(len(entries)), name, sha1))
        return entries
    mapping = json.loads(raw)
    if not isinstance(mapping, dict):
        raise CorruptPackageError("the media list is not a JSON object")
    for key, name in mapping.items():
        if not key.isdigit() or not isinstance(name, str):
            raise CorruptPackageError("the media list has a bad entry")
        entries.append(_Entry(key, name, None))
    return entries


def _extract_media(
    archive: zipfile.ZipFile,
    members: dict[str, zipfile.ZipInfo],
    entries: list[_Entry],
    compressed: bool,
    workdir: Path,
    limits: ImportLimits,
    budget: _Budget,
    warnings: list[ImportNotice],
) -> list[ImportedMedia]:
    media: list[ImportedMedia] = []
    seen: set[str] = set()
    for entry in entries:
        if not media_name_is_safe(entry.name):
            raise UnsafePackageError(f"unsafe media file name {entry.name!r}")
        if entry.member not in members:
            warnings.append(
                ImportNotice(
                    "W_MEDIA_MISSING",
                    f"media file {entry.name!r} is listed but not in the package",
                    entry.name,
                )
            )
            continue
        if entry.name in seen:
            warnings.append(
                ImportNotice(
                    "W_MEDIA_DUPLICATE",
                    f"media file name {entry.name!r} appears twice; the first one is kept",
                    entry.name,
                )
            )
            continue
        seen.add(entry.name)
        target = workdir / f"m{len(media)}"
        digest = hashlib.sha1(usedforsecurity=False)
        with target.open("wb") as out:
            size = _copy(
                archive,
                entry.member,
                compressed,
                out,
                budget,
                max_size=limits.max_media_bytes,
                digest=digest,
            )
        if entry.sha1 is not None and digest.digest() != entry.sha1:
            target.unlink()
            warnings.append(
                ImportNotice(
                    "W_MEDIA_SHA1",
                    f"media file {entry.name!r} does not match its checksum and is left out",
                    entry.name,
                )
            )
            continue
        media.append(ImportedMedia(entry.name, target, None, size, digest.hexdigest()))
    return media


def _note_missing_refs(
    refs: set[str], media: list[ImportedMedia], warnings: list[ImportNotice]
) -> None:
    have = {unicodedata.normalize("NFC", m.name) for m in media}
    missing = sorted(r for r in refs if unicodedata.normalize("NFC", r) not in have)
    for name in missing[:_MAX_MISSING_NOTICES]:
        warnings.append(
            ImportNotice(
                "W_MEDIA_MISSING", f"fields refer to {name!r}, which is not in the package", name
            )
        )
    if len(missing) > _MAX_MISSING_NOTICES:
        warnings.append(
            ImportNotice(
                "W_MEDIA_MISSING",
                f"{len(missing) - _MAX_MISSING_NOTICES} more missing media files are not listed",
            )
        )
