"""Local deck folder reader.

The folder is walked in name order. Every CSV/TSV, JSON and ``.apkg`` file becomes notes, image
and sound files become media, and the folder path becomes the deck path: a file in
``Lang/Korean`` of the folder ``Lang`` is in the deck ``Lang::Korean``. Symbolic links are not
followed. A folder with the layout of a deck repository (``notetypes/`` and ``decks/``) is read
as that repository.
"""

from __future__ import annotations

import hashlib
import importlib
import os
import shutil
import stat
from dataclasses import replace
from pathlib import Path

from sunreeview.ioport.model import (
    DEFAULT_LIMITS,
    ImportedMedia,
    ImportedNote,
    ImportedPackage,
    ImportLimits,
    LimitExceededError,
    PackageImportError,
    PackageReader,
    UnsafePackageError,
    UnsupportedFormatError,
)
from sunreeview.ioport.tabular import detect
from sunreeview.ioport.tabular.common import Budget, Collector, make_workdir, nfc
from sunreeview.ioport.tabular.csv_text import read_table
from sunreeview.ioport.tabular.json_deck import is_deck_repo, read_deck_repo, read_json

_SKIPPED_NAMES = frozenset({"__MACOSX", "Thumbs.db", "desktop.ini"})
_CHUNK = 1 << 16


def _default_apkg_reader() -> PackageReader | None:
    """The reader of the apkg lane, if it is installed (``ioport.apkg.reader.ApkgReader``)."""
    try:
        module = importlib.import_module("sunreeview.ioport.apkg.reader")
    except ImportError:
        return None
    factory = getattr(module, "ApkgReader", None)
    return factory() if factory else None


def _copy_limited(src: Path, dest: Path, limit: int) -> tuple[str, int] | None:
    """Copy a regular file. Return ``(sha1, size)``, or ``None`` if it is larger than ``limit``."""
    digest, size = hashlib.sha1(), 0
    try:
        fd = os.open(src, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as source, open(dest, "wb") as target:
            while chunk := source.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    break
                digest.update(chunk)
                target.write(chunk)
    except OSError as exc:
        raise PackageImportError(f"cannot read {src.name}: {exc.strerror}") from exc
    if size > limit:
        dest.unlink(missing_ok=True)
        return None
    return digest.hexdigest(), size


class _Walk:
    """State of one folder import."""

    def __init__(self, root: Path, limits: ImportLimits, apkg: PackageReader | None) -> None:
        self.root = root
        self.root_name = nfc(root.resolve().name).strip() or "Imported"
        self.limits = limits
        self.apkg = apkg
        self.collector = Collector(limits)
        self.budget = Budget(limits)
        self.workdir: Path | None = None
        self.media_index: dict[str, str] = {}  # media name -> sha1
        self.apkg_count = 0

    def _scratch(self) -> Path:
        if self.workdir is None:
            self.workdir = make_workdir()
        return self.workdir

    def walk(self, directory: Path, rel: tuple[str, ...], depth: int) -> None:
        self.limits.check("depth", depth, source_ref="/".join(rel))
        try:
            with os.scandir(directory) as it:
                entries = sorted(it, key=lambda e: nfc(e.name).casefold())
        except OSError as exc:
            self.collector.warn(
                "W_NOTE_SKIPPED", f"cannot list folder: {exc.strerror}", "/".join(rel)
            )
            return
        for entry in entries:
            ref = "/".join((*rel, nfc(entry.name)))
            if entry.name.startswith(".") or entry.name in _SKIPPED_NAMES:
                continue
            self.budget.count_file(ref)
            if entry.is_symlink():
                self.collector.warn("W_UNSUPPORTED", "symbolic link skipped", ref)
            elif entry.is_dir(follow_symlinks=False):
                self.walk(Path(entry.path), (*rel, nfc(entry.name)), depth + 1)
            elif entry.is_file(follow_symlinks=False):
                self._file(Path(entry.path), rel, ref)

    def _file(self, path: Path, rel: tuple[str, ...], ref: str) -> None:
        kind = detect.detect(path)
        if kind is None:
            return
        deck = (self.root_name, *rel)
        try:
            if kind == detect.KIND_MEDIA:
                self._media(path, ref)
            elif kind == detect.KIND_APKG:
                self._apkg(path, deck, ref)
            else:
                part = Collector(self.limits)
                data = self.budget.read(path, ref, counted=True)
                if kind == detect.KIND_TABLE:
                    read_table(
                        data,
                        identity=ref,
                        default_deck=deck,
                        collector=part,
                        ext_hint=path.suffix.lower(),
                    )
                else:
                    read_json(data, identity=ref, default_deck=deck, collector=part, relative=True)
                self.collector.merge(part)
        except (LimitExceededError, UnsafePackageError):
            raise
        except PackageImportError as exc:
            self.collector.warn("W_NOTE_SKIPPED", f"file skipped: {exc}", ref)

    def _media(self, path: Path, ref: str) -> None:
        name = nfc(path.name)
        dest = self._scratch() / f"m{len(self.collector.media)}"
        copied = _copy_limited(path, dest, self.limits.max_media_bytes)
        if copied is None:
            self.collector.warn("W_UNSUPPORTED", "media file is too large and was skipped", ref)
            return
        sha1, size = copied
        self.budget.add_bytes(size, ref)
        known = self.media_index.get(name)
        if known is not None:
            dest.unlink(missing_ok=True)
            if known != sha1:
                self.collector.warn("W_MEDIA_SHA1", f"another file named {name} was kept", ref)
            return
        self.media_index[name] = sha1
        self.collector.media.append(ImportedMedia(name, dest, None, size, sha1))

    def _apkg(self, path: Path, deck: tuple[str, ...], ref: str) -> None:
        if self.apkg is None:
            self.collector.warn("W_UNSUPPORTED", "no .apkg reader is available", ref)
            return
        with self.apkg.read(path, self.limits) as pkg:
            self.apkg_count += 1
            self._merge_apkg(pkg, deck, f"a{self.apkg_count}:")
            self.budget.add_bytes(sum(m.size for m in pkg.media), ref)

    def _merge_apkg(self, pkg: ImportedPackage, deck: tuple[str, ...], prefix: str) -> None:
        """Put an apkg below the folder deck. Notetype keys get a prefix so files cannot clash."""
        c = self.collector
        for nt in pkg.notetypes:
            c.add_notetype(replace(nt, key=prefix + nt.key))
        for note in pkg.notes:
            c.add_note(
                ImportedNote(
                    note.guid,
                    prefix + note.notetype_key,
                    note.fields,
                    note.tags,
                    (*deck, *note.deck_path),
                    note.source_ref,
                )
            )
        for d in pkg.decks:
            c.add_deck((*deck, *d.path), d.description, d.source_ref)
        for notice in pkg.warnings:
            c.warn(notice.code, notice.message, notice.source_ref)
        for media in pkg.media:
            if media.name in self.media_index:
                continue
            self.media_index[media.name] = media.sha1
            if media.data_path is not None:  # the apkg work folder goes away, so keep a copy
                dest = self._scratch() / f"m{len(c.media)}"
                shutil.copyfile(media.data_path, dest)
                media = replace(media, data_path=dest)
            c.media.append(media)


class FolderReader:
    """PackageReader for a local deck folder."""

    name = "folder"
    extensions: tuple[str, ...] = ()

    def __init__(self, apkg_reader: PackageReader | None = None) -> None:
        self._apkg_reader = apkg_reader

    def sniff(self, path: Path) -> bool:
        return detect.detect(path) == detect.KIND_FOLDER

    def read(self, path: Path, limits: ImportLimits = DEFAULT_LIMITS) -> ImportedPackage:
        try:
            if not stat.S_ISDIR(path.stat().st_mode):
                raise UnsupportedFormatError(f"{path.name} is not a folder")
        except OSError as exc:
            raise PackageImportError(f"cannot read {path.name}: {exc.strerror}") from exc
        walk = _Walk(path, limits, self._apkg_reader or _default_apkg_reader())
        try:
            if is_deck_repo(path):
                read_deck_repo(path, walk.collector, walk.budget)
            else:
                walk.walk(path, (), 1)
            return walk.collector.build("folder", walk.workdir)
        except BaseException:
            if walk.workdir is not None:
                shutil.rmtree(walk.workdir, ignore_errors=True)
            raise
