"""Common model of the import readers: what every ``PackageReader`` returns.

A reader turns one source (an ``.apkg``, a CSV file, a folder and so on) into an
``ImportedPackage``. It does not write to the collection and it does not map ids; a later step
does that. Every source is untrusted input. A reader must keep to ``ImportLimits``, must check
every path it meets, and must raise a ``PackageImportError`` subclass with a stable ``code``.
"""

from __future__ import annotations

import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from sunreeview.render.types import CardTemplate, Field, Notetype

SOURCE_FORMATS = (
    "apkg-v11",
    "apkg-v18",
    "csv",
    "tsv",
    "markdown",
    "xlsx",
    "json",
    "folder",
)

# Error codes. The same strings go to the JSON API as ``detail.code`` (import_failed).
IMPORT_ERROR_CODES = (
    "E_IMPORT",  # any other failure of a reader
    "E_FORMAT",  # the file is not in a format this reader understands
    "E_UNSAFE",  # unsafe path, link or archive member
    "E_LIMIT",  # a limit of ``ImportLimits`` was exceeded
    "E_TOO_NEW",  # a package version newer than the reader knows
    "E_CORRUPT",  # the content is damaged
    "E_DEPENDENCY",  # an optional library is missing (zstandard, an xlsx reader)
)

# Codes of ``ImportNotice``. A reader may add more; it must start them with ``W_``.
WARNING_CODES = (
    "W_MEDIA_SHA1",  # media file excluded because its sha1 differs from the package list
    "W_MEDIA_MISSING",  # a field refers to a media file the package does not contain
    "W_NOTE_SKIPPED",  # a note was left out (bad row, unknown notetype)
    "W_GUID_REPLACED",  # an empty or invalid guid was replaced
    "W_UNSUPPORTED",  # a feature is dropped (scheduling data, image occlusion mask)
    "W_TRUNCATED",  # a value was cut to fit a limit
)


class PackageImportError(Exception):
    """Base of all reader failures. Named so it does not hide the built-in ImportError."""

    code = "E_IMPORT"

    def __init__(self, message: str, *, source_ref: str | None = None) -> None:
        super().__init__(message)
        self.source_ref = source_ref


class UnsupportedFormatError(PackageImportError):
    code = "E_FORMAT"


class UnsafePackageError(PackageImportError):
    code = "E_UNSAFE"


class LimitExceededError(PackageImportError):
    code = "E_LIMIT"


class TooNewError(PackageImportError):
    code = "E_TOO_NEW"


class CorruptPackageError(PackageImportError):
    code = "E_CORRUPT"


class MissingDependencyError(PackageImportError):
    code = "E_DEPENDENCY"


_MIB = 1 << 20


@dataclass(frozen=True, slots=True)
class ImportLimits:
    """Upper bounds for one import. The defaults are guesses without a measured basis.

    ``max_bytes`` is the size of the source file, ``max_expanded_bytes`` the sum of all
    decompressed bytes, ``max_files`` the number of archive members or folder entries,
    ``max_depth`` the nesting depth (folders, JSON, XML, deck path), ``max_notes`` the number
    of notes. ``max_field_bytes`` and ``max_media_bytes`` bound a single field and a single
    media file. Raising a limit is the caller's choice; a reader never raises it.
    """

    max_bytes: int = 256 * _MIB
    max_files: int = 50_000
    max_expanded_bytes: int = 1024 * _MIB
    max_notes: int = 200_000
    max_depth: int = 32
    max_field_bytes: int = 1 * _MIB
    max_media_bytes: int = 64 * _MIB

    def check(self, what: str, value: int, *, source_ref: str | None = None) -> None:
        """Raise ``LimitExceededError`` if ``value`` is above ``max_<what>``."""
        limit = getattr(self, f"max_{what}")
        if value > limit:
            raise LimitExceededError(
                f"{what} {value} is above the limit {limit}", source_ref=source_ref
            )


DEFAULT_LIMITS = ImportLimits()


@dataclass(frozen=True, slots=True)
class ImportNotice:
    """A warning that does not stop the import. (Not called Warning: that is a built-in.)"""

    code: str
    message: str
    source_ref: str | None = None


@dataclass(frozen=True, slots=True)
class ImportedMedia:
    """A media file. Exactly one of ``data_path`` and ``data`` is set.

    ``data_path`` is a file in the work folder of the package (the reader wrote it there).
    ``data`` holds the bytes of a small file. ``name`` is the name the fields refer to, not yet
    normalized. ``sha1`` is the lowercase hex digest of the bytes, computed by the reader.
    """

    name: str
    data_path: Path | None
    data: bytes | None
    size: int
    sha1: str

    def __post_init__(self) -> None:
        if (self.data_path is None) == (self.data is None):
            raise ValueError("exactly one of data_path and data must be set")


@dataclass(frozen=True, slots=True)
class ImportedNotetype:
    """A notetype as read from the source. ``key`` is unique inside the package."""

    key: str
    name: str
    kind: str
    fields: tuple[Field, ...]
    templates: tuple[CardTemplate, ...]
    css: str = ""
    sort_field: str | None = None

    def to_notetype(self) -> Notetype:
        """The renderer's view of this notetype, with ``id_key = key``."""
        return Notetype(
            id_key=self.key,
            name=self.name,
            kind=self.kind,
            fields=self.fields,
            templates=self.templates,
            css=self.css,
            sort_field=self.sort_field,
        )


@dataclass(frozen=True, slots=True)
class ImportedNote:
    """A note as read from the source.

    ``guid`` is the source guid, or an empty string if the source has none (the writer then
    creates one). ``fields`` is a tuple in the order of the notetype fields, or a mapping from
    field name to text. ``deck_path`` is the deck as a path, for example ``("Lang", "Korean")``.
    ``source_ref`` says where the note came from, for messages (``"collection.anki21b:note 17"``,
    ``"sheet1:row 5"``, ``"cards/a.md"``).
    """

    guid: str
    notetype_key: str
    fields: tuple[str, ...] | Mapping[str, str]
    tags: tuple[str, ...]
    deck_path: tuple[str, ...]
    source_ref: str

    def field_map(self, names: Sequence[str]) -> dict[str, str]:
        """The fields by name. A tuple must have exactly as many values as ``names``."""
        if isinstance(self.fields, Mapping):
            return dict(self.fields)
        if len(self.fields) != len(names):
            raise CorruptPackageError(
                f"note has {len(self.fields)} fields, notetype has {len(names)}",
                source_ref=self.source_ref,
            )
        return dict(zip(names, self.fields, strict=True))


@dataclass(frozen=True, slots=True)
class ImportedDeck:
    """A deck as read from the source. Decks without notes are kept (they may be empty)."""

    path: tuple[str, ...]
    description: str = ""
    source_ref: str | None = None


@dataclass(frozen=True, slots=True)
class ImportedPackage:
    """The result of ``PackageReader.read``.

    ``workdir`` is a folder the reader created for extracted media (``None`` if none).
    The caller removes it with ``cleanup()`` or by using the package as a context manager.
    """

    source_format: str
    notetypes: tuple[ImportedNotetype, ...]
    notes: tuple[ImportedNote, ...]
    media: tuple[ImportedMedia, ...]
    decks: tuple[ImportedDeck, ...]
    warnings: tuple[ImportNotice, ...] = ()
    workdir: Path | None = None

    def cleanup(self) -> None:
        """Remove the work folder, if any. Safe to call twice."""
        if self.workdir is not None:
            shutil.rmtree(self.workdir, ignore_errors=True)

    def __enter__(self) -> ImportedPackage:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()


@runtime_checkable
class PackageReader(Protocol):
    """One import source type. ``name`` is a short stable id such as ``apkg``.

    ``extensions`` are lowercase suffixes with the dot (``(".apkg",)``). A reader for folders
    has an empty tuple. ``sniff`` looks at the path (and at most a few bytes of it) and
    answers whether this reader can read it. It never raises for a wrong file.
    """

    name: str
    extensions: tuple[str, ...]

    def sniff(self, path: Path) -> bool: ...

    def read(self, path: Path, limits: ImportLimits = DEFAULT_LIMITS) -> ImportedPackage: ...
