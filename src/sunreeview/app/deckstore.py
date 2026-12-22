"""The deck folder of local mode: notetypes, decks, notes and media on disk.

The layout follows the deck repository of contract 4.1, so the folder can be read again by the
folder reader (``ioport.tabular.folder``) and moved to a deck repository later:

    <root>/notetypes/<notetype_id>/{notetype.json, style.css, templates/<template_id>/...}
    <root>/decks/<slug>/deck.json
    <root>/decks/<slug>/notes/<xx>/<note_id>.json

Everything written here is idempotent: ids come from the content (contract 4.2, 4.3), so
importing the same source twice writes the same files. Cards are not stored. They are derived
from notes and notetypes (``cards()``), as in the contract.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sunreeview import ids
from sunreeview.ioport.model import ImportedMedia, ImportedNote, ImportedNotetype
from sunreeview.render.cloze import cloze_numbers_in_string
from sunreeview.render.engine import question_is_empty
from sunreeview.render.types import CardTemplate, Field, Notetype, RenderError
from sunreeview.render.types import Note as RenderNote
from sunreeview.store import contentrepo as cr
from sunreeview.store.fsutil import replace_file

DEFAULT_DECK = "Default"
DECK_SEP = "::"
_SLUG_BAD = re.compile(r"[^a-z0-9]+")
_CLOZE_FIELD = re.compile(r"\{\{[^{}]*?cloze:([^{}]+?)\}\}")
_TAG_SPACE = re.compile(r"\s+")
_MAX_DECK_DEPTH = 32


class DeckStoreError(ValueError):
    """A note or deck cannot be stored. The caller turns it into a warning."""


class DeckNameTakenError(DeckStoreError):
    """Another deck already has the wanted name."""


@dataclass(frozen=True, slots=True)
class DeckInfo:
    deck_id: str
    slug: str
    path: tuple[str, ...]
    description: str = ""

    @property
    def name(self) -> str:
        return DECK_SEP.join(self.path)


@dataclass(frozen=True, slots=True)
class CardInfo:
    """A card derived from a note: its key, its note, its deck and its template index."""

    card_key: str
    note_id: str
    deck_id: str
    ord: int


@dataclass(slots=True)
class NoteEntry:
    note: cr.Note
    deck_id: str
    rel: str


@dataclass(slots=True)
class WriteCounts:
    notes_added: int = 0
    notes_skipped: int = 0
    notes_updated: int = 0
    media_added: int = 0
    warnings: list[tuple[str, str, str | None]] = field(default_factory=list)


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _clean_part(part: str) -> str:
    return unicodedata.normalize("NFC", part).strip() or DEFAULT_DECK


def deck_path_of(path: tuple[str, ...]) -> tuple[str, ...]:
    parts = tuple(_clean_part(p) for p in path if p.strip())
    return parts or (DEFAULT_DECK,)


def _clean_tags(tags: tuple[str, ...]) -> tuple[str, ...]:
    out: list[str] = []
    for tag in tags:
        fixed = _TAG_SPACE.sub("_", tag.strip())
        if fixed and fixed not in out:
            out.append(fixed)
    return tuple(out)


def _notetype_signature(nt: ImportedNotetype) -> str:
    data = [
        nt.name,
        nt.kind,
        [f.name for f in nt.fields],
        [[t.name, t.qfmt, t.afmt] for t in nt.templates],
        nt.css,
        nt.sort_field,
    ]
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


class DeckStore:
    """Reads and writes the deck folder and keeps the loaded content in memory."""

    def __init__(self, root: Path, media_root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        media_root.mkdir(parents=True, exist_ok=True)
        self.repo = cr.ContentRepo(root)
        self.media = cr.RepoRoot(media_root)
        self.media_root = self.repo_media_root = media_root.resolve()
        self.decks: dict[str, DeckInfo] = {}
        self.notetypes: dict[str, Notetype] = {}
        self.notes: dict[str, NoteEntry] = {}
        self.problems: list[str] = []
        self._index = cr.NoteIndex()
        self._next_pos = 0
        self.reload()

    # ----- loading --------------------------------------------------------------------

    def reload(self) -> None:
        self.problems = []
        self.decks, self.notetypes, self.notes = {}, {}, {}
        self._index = cr.NoteIndex()
        self._load_notetypes()
        self._load_decks()
        self._load_notes()

    def _problem(self, message: str, exc: Exception | None = None) -> None:
        self.problems.append(message)

    def _read_text(self, rel: str) -> str:
        if not self.repo.exists(rel):
            return ""
        return self.repo.read_bytes(rel).decode("utf-8", "replace")

    def _load_notetypes(self) -> None:
        for name in self.repo.list_dir("notetypes"):
            try:
                if ids.NOTETYPE_ID_RE.fullmatch(name) is None:
                    raise cr.RepoPathError(f"bad notetype folder {name!r}")
                meta = json.loads(self.repo.read_bytes(cr.notetype_relpath(name)))
                fields = tuple(Field(f["name"], f["field_id"]) for f in meta["fields"])
                sort_id = meta.get("sort_field_id")
                sort_field = next((f.name for f in fields if f.field_id == sort_id), None)
                templates = []
                for t in meta["templates"]:
                    tid = t["template_id"]
                    templates.append(
                        CardTemplate(
                            t["name"],
                            self._read_text(cr.template_relpath(name, tid, "front.html")),
                            self._read_text(cr.template_relpath(name, tid, "back.html")),
                            tid,
                        )
                    )
                self.notetypes[name] = Notetype(
                    id_key=name,
                    name=meta["name"],
                    kind=meta["kind"],
                    fields=fields,
                    templates=tuple(templates),
                    css=self._read_text(cr.notetype_relpath(name, "style.css")),
                    sort_field=sort_field,
                )
            except (OSError, ValueError, KeyError, TypeError, RenderError, cr.RepoPathError) as e:
                self._problem(f"notetypes/{name}: {e}", e)

    def _load_decks(self) -> None:
        raw: dict[str, dict[str, Any]] = {}
        for slug in self.repo.list_dir("decks"):
            try:
                meta = json.loads(self.repo.read_bytes(cr.deck_json_relpath(slug)))
                if ids.DECK_ID_RE.fullmatch(meta["deck_id"]) is None:
                    raise ValueError("bad deck_id")
                raw[meta["deck_id"]] = {**meta, "slug": slug}
            except (OSError, ValueError, KeyError, TypeError, cr.RepoPathError) as e:
                self._problem(f"decks/{slug}: {e}", e)
        for deck_id, meta in raw.items():
            parts: list[str] = []
            current: dict[str, Any] | None = meta
            while current is not None and len(parts) <= _MAX_DECK_DEPTH:
                parts.append(str(current.get("name") or current["slug"]))
                parent = current.get("parent")
                current = raw.get(parent) if isinstance(parent, str) else None
            if len(parts) > _MAX_DECK_DEPTH:
                self._problem(f"decks/{meta['slug']}: parents are too deep or cyclic")
                continue
            self.decks[deck_id] = DeckInfo(
                deck_id, meta["slug"], tuple(reversed(parts)), str(meta.get("description") or "")
            )

    def _note_files(self) -> Iterator[tuple[str, str, Path]]:
        """``(slug, rel, path)`` of every note file. Links and odd names are left out.

        ``RepoRoot.resolve`` compares every folder entry for case collisions, which costs
        milliseconds per file in a big shard folder. This folder is written only by this app,
        so a plain scan that skips symbolic links is enough.
        """
        root = self.repo.root
        for slug in self.repo.list_dir("decks"):
            notes_dir = root / "decks" / slug / "notes"
            if not notes_dir.is_dir() or notes_dir.is_symlink():
                continue
            with os.scandir(notes_dir) as shards:
                shard_list = sorted(shards, key=lambda e: e.name)
            for shard in shard_list:
                if shard.is_symlink() or not shard.is_dir():
                    continue
                with os.scandir(shard.path) as files:
                    for entry in sorted(files, key=lambda e: e.name):
                        if entry.is_file(follow_symlinks=False):
                            yield (
                                slug,
                                f"decks/{slug}/notes/{shard.name}/{entry.name}",
                                Path(entry.path),
                            )

    def _load_notes(self) -> None:
        by_slug = {d.slug: d for d in self.decks.values()}
        for slug, rel, path in self._note_files():
            try:
                parsed_slug, nid = cr.parse_note_relpath(rel)
                note = cr.Note.loads(path.read_bytes())
                if note.note_id != nid or parsed_slug != slug:
                    raise cr.RepoFormatError("note_id differs from the file name")
            except (OSError, ValueError, ids.IdError) as e:
                self._problem(f"{rel}: {e}", e)
                continue
            deck = by_slug.get(slug)
            if deck is None or note.notetype not in self.notetypes:
                self._problem(f"{rel}: unknown deck or notetype")
                continue
            if note.note_id in self.notes:
                self._problem(f"{rel}: duplicate note_id")
                continue
            self.notes[note.note_id] = NoteEntry(note, deck.deck_id, rel)
            self._index.records[note.note_id] = ids.NoteRecord(note.anki_guid, note.notetype)
            self._index.paths[note.note_id] = rel
            self._next_pos = max(self._next_pos, note.pos + 1)

    def _write_note_file(self, rel: str, data: bytes) -> None:
        """Write a note file atomically. ``rel`` was built by ``contentrepo.note_relpath``."""
        cr.check_relpath(rel)
        path = self.repo.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
        try:
            tmp.write_bytes(data)
            replace_file(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    # ----- cards ----------------------------------------------------------------------

    def render_note(self, entry: NoteEntry) -> tuple[RenderNote, Notetype]:
        nt = self.notetypes[entry.note.notetype]
        by_id = {f.field_id: f.name for f in nt.fields}
        values = {by_id[fid]: text for fid, text in entry.note.fields.items() if fid in by_id}
        for f in nt.fields:
            values.setdefault(f.name, "")
        return RenderNote(entry.note.note_id, nt.id_key, values, entry.note.tags), nt

    def cards(self) -> dict[str, CardInfo]:
        """Every card of every note, in no particular order. A broken note gives no cards."""
        out: dict[str, CardInfo] = {}
        for nid, entry in self.notes.items():
            try:
                rnote, nt = self.render_note(entry)
                for key, ord_ in self._card_keys(nid, rnote, nt):
                    out[key] = CardInfo(key, nid, entry.deck_id, ord_)
            except (RenderError, ids.IdError) as e:
                self._problem(f"note {nid}: {e}", e)
        return out

    @staticmethod
    def _card_keys(nid: str, rnote: RenderNote, nt: Notetype) -> list[tuple[str, int]]:
        if nt.kind == "cloze":
            names = {m.strip().split(":")[-1] for m in _CLOZE_FIELD.findall(nt.templates[0].qfmt)}
            texts = [rnote.fields.get(n, "") for n in names if n in nt.field_names] or list(
                rnote.fields.values()
            )
            numbers: set[int] = set()
            for text in texts:
                numbers.update(ids.merge_cloze_number(n)[0] for n in cloze_numbers_in_string(text))
            return [(ids.card_key(nid, cloze=n), n - 1) for n in sorted(numbers)]
        keys = []
        for ord_, tmpl in enumerate(nt.templates):
            if tmpl.template_id and not question_is_empty(rnote, nt, ord_):
                keys.append((ids.card_key(nid, template_id=tmpl.template_id), ord_))
        return keys

    def deck_version(self) -> str:
        """A 12 hex digit digest of the note ids and notetypes (the ``cv`` of a ``rev``)."""
        h = hashlib.sha1(usedforsecurity=False)
        for nid in sorted(self.notes):
            h.update(nid.encode("ascii"))
        for ntid in sorted(self.notetypes):
            h.update(ntid.encode("ascii"))
        return h.hexdigest()[:12]

    # ----- writing --------------------------------------------------------------------

    def ensure_notetype(self, nt: ImportedNotetype) -> str:
        """Store a notetype (once) and return its ``notetype_id``. Equal definitions merge."""
        ntid = ids.derived_base32_id("notetype", _notetype_signature(nt))
        if ntid in self.notetypes:
            return ntid
        field_ids = ids.assign_hex8_ids("field", ntid, [(f.name, None) for f in nt.fields])
        tmpl_ids = ids.assign_hex8_ids("template", ntid, [(t.name, None) for t in nt.templates])
        sort_id = next(
            (fid for f, fid in zip(nt.fields, field_ids, strict=True) if f.name == nt.sort_field),
            None,
        )
        meta = {
            "format_version": 1,
            "notetype_id": ntid,
            "name": nt.name,
            "kind": nt.kind,
            "fields": [
                {"field_id": i, "name": f.name} for f, i in zip(nt.fields, field_ids, strict=True)
            ],
            "templates": [
                {"template_id": i, "name": t.name}
                for t, i in zip(nt.templates, tmpl_ids, strict=True)
            ],
            "sort_field_id": sort_id,
        }
        for t, tid in zip(nt.templates, tmpl_ids, strict=True):
            self.repo.write_bytes(
                cr.template_relpath(ntid, tid, "front.html"), t.qfmt.encode("utf-8")
            )
            self.repo.write_bytes(
                cr.template_relpath(ntid, tid, "back.html"), t.afmt.encode("utf-8")
            )
        self.repo.write_bytes(cr.notetype_relpath(ntid, "style.css"), nt.css.encode("utf-8"))
        self.repo.write_bytes(cr.notetype_relpath(ntid), _json_bytes(meta))
        self.notetypes[ntid] = Notetype(
            id_key=ntid,
            name=nt.name,
            kind=nt.kind,
            fields=tuple(Field(f.name, i) for f, i in zip(nt.fields, field_ids, strict=True)),
            templates=tuple(
                CardTemplate(t.name, t.qfmt, t.afmt, i)
                for t, i in zip(nt.templates, tmpl_ids, strict=True)
            ),
            css=nt.css,
            sort_field=nt.sort_field,
        )
        return ntid

    def find_deck(self, path: tuple[str, ...], *, fold: bool = False) -> DeckInfo | None:
        """The deck with exactly this path (``fold``: ignore case), or ``None``.

        A deck keeps its id and its folder after a rename, so the path, not the derived id,
        tells which deck a name belongs to.
        """
        if fold:
            want = tuple(p.casefold() for p in path)
            return next(
                (d for d in self.decks.values() if tuple(p.casefold() for p in d.path) == want),
                None,
            )
        return next((d for d in self.decks.values() if d.path == path), None)

    def match_case(self, path: tuple[str, ...]) -> tuple[str, ...]:
        """The path spelled like the decks that already exist (names are compared ignoring case).

        Without this, ``a::b`` next to a deck ``A`` would create a second deck ``a``.
        """
        out: list[str] = []
        for part in path:
            out.append(part)
            found = self.find_deck(tuple(out), fold=True)
            if found is not None:
                out[-1] = found.path[-1]
        return tuple(out)

    def subtree(self, deck_id: str) -> list[DeckInfo]:
        """The deck and all its sub decks, parents first."""
        root = self.decks[deck_id]
        out = [d for d in self.decks.values() if d.path[: len(root.path)] == root.path]
        return sorted(out, key=lambda d: (len(d.path), d.path))

    def _free_deck_id(self, full: str) -> str:
        deck_id = ids.derived_base32_id("deck", full)
        salt = 1
        while deck_id in self.decks:  # taken by a deck that was renamed away from this name
            salt += 1
            deck_id = ids.derived_base32_id("deck", f"{full}\0{salt}")
        return deck_id

    def _free_slug(self, full: str) -> str:
        base = _SLUG_BAD.sub("-", full.lower().encode("ascii", "ignore").decode()).strip("-")
        digest = hashlib.sha1(full.encode(), usedforsecurity=False).hexdigest()[:8]
        slug = f"{base[:40].strip('-') or 'deck'}-{digest}"
        used = {d.slug for d in self.decks.values()} | set(self.repo.list_dir("decks"))
        candidate, n = slug, 1
        while candidate in used:
            n += 1
            candidate = f"{slug}-{n}"
        return candidate

    def ensure_deck(self, path: tuple[str, ...], description: str = "") -> DeckInfo:
        """Store a deck and all its parents. Return the deck of the full path."""
        path = deck_path_of(path)
        if len(path) > _MAX_DECK_DEPTH:
            raise DeckStoreError("the deck path is too deep")
        parent_id: str | None = None
        info: DeckInfo | None = None
        for depth in range(1, len(path) + 1):
            sub = path[:depth]
            full = DECK_SEP.join(sub)
            info = self.find_deck(sub)
            wanted = description if depth == len(path) else ""
            if info is None or (wanted and info.description != wanted):
                deck_id = info.deck_id if info else self._free_deck_id(full)
                slug = info.slug if info else self._free_slug(full)
                meta = {
                    "format_version": 1,
                    "deck_id": deck_id,
                    "name": sub[-1],
                    "parent": parent_id,
                    "description": wanted or (info.description if info else ""),
                    "preset": None,
                }
                self.repo.write_bytes(cr.deck_json_relpath(slug), _json_bytes(meta))
                info = DeckInfo(deck_id, slug, sub, meta["description"])
                self.decks[deck_id] = info
            parent_id = info.deck_id
        assert info is not None
        return info

    def rename_deck(self, deck_id: str, new_path: tuple[str, ...]) -> DeckInfo:
        """Give a deck a new path. Sub decks follow because they point at their parent.

        The deck keeps its id and its folder, so notes, history and options stay attached.
        Raise ``DeckStoreError`` when the name is taken or lies inside the deck itself.
        """
        old = self.decks[deck_id]
        new_path = deck_path_of(new_path)
        new_path = (*self.match_case(new_path[:-1]), new_path[-1])
        if len(new_path) + max(len(d.path) - len(old.path) for d in self.subtree(deck_id)) > (
            _MAX_DECK_DEPTH
        ):
            raise DeckStoreError("the deck path is too deep")
        if new_path[: len(old.path)] == old.path and len(new_path) > len(old.path):
            raise DeckStoreError("a deck cannot move into itself")
        want = tuple(p.casefold() for p in new_path)
        if any(
            d.deck_id != deck_id and tuple(p.casefold() for p in d.path) == want
            for d in self.decks.values()
        ):
            raise DeckNameTakenError("a deck with this name already exists")
        parent = self.ensure_deck(new_path[:-1]) if len(new_path) > 1 else None
        meta = json.loads(self.repo.read_bytes(cr.deck_json_relpath(old.slug)))
        meta["name"] = new_path[-1]
        meta["parent"] = parent.deck_id if parent else None
        self.repo.write_bytes(cr.deck_json_relpath(old.slug), _json_bytes(meta))
        self.decks = {}
        self._load_decks()
        return self.decks[deck_id]

    def put_note(self, imp: ImportedNote, ntid: str, deck: DeckInfo) -> tuple[str, bool]:
        """Store one note. Return (``added``, ``updated`` or ``skipped``, guid was replaced).

        The note_id comes from the guid (contract 4.3), so the same note is found again.
        """
        nt = self.notetypes[ntid]
        values = imp.field_map(nt.field_names)
        fields = {f.field_id: values.get(f.name, "") for f in nt.fields if f.field_id}
        tags = _clean_tags(imp.tags)
        try:
            guid, replaced = ids.sanitize_guid(imp.guid)
            nid, _salt = ids.allocate_note_id(guid, ntid, self._index.records)
            old = self.notes.get(nid)
            if old is None:
                note = cr.Note(nid, guid, ntid, self._next_pos, fields, tags)
                rel = cr.note_relpath(deck.slug, nid)
                self._write_note_file(rel, note.dumps().encode("utf-8"))
                self.notes[nid] = NoteEntry(cr.Note.loads(note.dumps()), deck.deck_id, rel)
                self._index.records[nid] = ids.NoteRecord(guid, ntid)
                self._index.paths[nid] = rel
                self._next_pos += 1
                return "added", replaced
            if dict(old.note.fields) == fields and old.note.tags == tuple(sorted(set(tags))):
                return "skipped", replaced
            note = cr.Note(nid, guid, ntid, old.note.pos, fields, tags)
            self._write_note_file(old.rel, note.dumps().encode("utf-8"))
            old.note = cr.Note.loads(note.dumps())
            return "updated", replaced
        except (cr.RepoFormatError, cr.RepoPathError, ids.IdError) as e:
            raise DeckStoreError(str(e)) from e

    def put_media(self, item: ImportedMedia) -> str | None:
        """Store a media file under its normalized name. Return the name when a file is new."""
        try:
            name = cr.normalize_media_name(item.name)
            if len(name.encode("utf-8")) > cr.MEDIA_NAME_MAX_BYTES:
                raise cr.RepoPathError("media name is too long")
            if item.data is not None:
                data = item.data
            else:
                data = item.data_path.read_bytes()  # type: ignore[union-attr]  # one of data, data_path is set
            if self.media.exists(name):
                if (
                    hashlib.sha1(self.media.read_bytes(name), usedforsecurity=False).hexdigest()
                    != item.sha1
                ):
                    raise DeckStoreError("another file with this name is already stored")
                return None
            self.media.write_bytes(name, data)
        except (cr.RepoPathError, OSError) as e:
            raise DeckStoreError(str(e)) from e
        return name
