"""JSON deck reader: the simple JSON deck format of this app and notes of a deck repository.

Format rules are in ``docs/spec/import-formats.md``. In short, the file is a list of notes, or
an object with ``name``, ``description``, ``notetypes``, ``notes`` and nested ``decks``. A note
has ``fields`` (an object or a list) or the shorthands ``front``/``back`` and ``text``/``extra``.
The same module reads the note JSON files of a deck repository (data contract section 4).
"""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sunreeview.ioport.model import (
    DEFAULT_LIMITS,
    CorruptPackageError,
    ImportedNote,
    ImportedNotetype,
    ImportedPackage,
    ImportLimits,
    LimitExceededError,
    UnsafePackageError,
)
from sunreeview.ioport.tabular import detect
from sunreeview.ioport.tabular.common import (
    Budget,
    Collector,
    GuidMaker,
    clean_tags,
    clip_field,
    decode_text,
    nfc,
    split_deck_name,
    valid_guid,
)
from sunreeview.ioport.tabular.notetypes import (
    BASIC,
    CLOZE,
    MAX_FIELDS,
    MAX_TEMPLATES,
    builtin_by_name,
    definition_key,
    generic_notetype,
)
from sunreeview.render.types import CardTemplate, Field

_SCALARS = (str, int, float, bool)


def load_json(data: bytes, limits: ImportLimits, ref: str) -> Any:
    """Decode and parse JSON. Too deep nesting is a limit error, bad syntax is corruption."""
    text = decode_text(data, source_ref=ref)
    try:
        value = json.loads(text)
    except RecursionError as exc:
        raise LimitExceededError("the JSON is nested too deeply", source_ref=ref) from exc
    except ValueError as exc:
        raise CorruptPackageError(f"invalid JSON: {exc}", source_ref=ref) from exc
    if _depth_above(value, limits.max_depth):
        raise LimitExceededError(
            f"the JSON is nested deeper than {limits.max_depth}", source_ref=ref
        )
    return value


def _depth_above(value: Any, limit: int) -> bool:
    stack = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict | list):
            if depth > limit:
                return True
            children = item.values() if isinstance(item, dict) else item
            stack.extend((c, depth + 1) for c in children if isinstance(c, dict | list))
    return False


def _text(value: Any) -> str | None:
    """A field value as text, or ``None`` if it is not a scalar."""
    if value is None:
        return ""
    if isinstance(value, _SCALARS):
        return str(value)
    return None


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return value.split()
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


class _Import:
    def __init__(self, collector: Collector, identity: str, relative: bool) -> None:
        self.collector = collector
        self.limits = collector.limits
        self.identity = identity
        self.relative = relative
        self.custom: dict[str, ImportedNotetype] = {}
        self.guids = GuidMaker(identity)

    # --- notetypes ---------------------------------------------------------------------

    def _define_notetype(self, obj: Any, ref: str) -> None:
        if not isinstance(obj, dict) or not isinstance(obj.get("name"), str) or not obj["name"]:
            raise CorruptPackageError("a notetype needs a name", source_ref=ref)
        name, kind = obj["name"].strip(), obj.get("kind", "standard")
        if kind not in ("standard", "cloze"):
            raise CorruptPackageError(f"unknown notetype kind {kind!r}", source_ref=ref)
        raw_fields = obj.get("fields")
        if not isinstance(raw_fields, list) or not raw_fields or len(raw_fields) > MAX_FIELDS:
            raise CorruptPackageError(
                f"notetype {name!r} needs 1-{MAX_FIELDS} fields", source_ref=ref
            )
        raw_names = [f.get("name") if isinstance(f, dict) else f for f in raw_fields]
        names = [n for n in raw_names if isinstance(n, str) and n.strip()]
        folded = [n.casefold() for n in names]
        if len(names) != len(raw_names) or len(set(folded)) != len(folded):
            raise CorruptPackageError(
                f"notetype {name!r} has an empty or repeated field name", source_ref=ref
            )
        templates = self._templates(obj.get("templates"), name, kind, names, ref)
        css = obj.get("css", "")
        css = css if isinstance(css, str) else ""
        sort_field = obj.get("sort_field")
        if sort_field not in names:
            sort_field = None
        key_parts = [name, kind, *names, css, str(sort_field)]
        for t in templates:
            key_parts += [t.name, t.qfmt, t.afmt]
        notetype = ImportedNotetype(
            key=definition_key("j", *key_parts),
            name=name,
            kind=kind,
            fields=tuple(Field(n) for n in names),
            templates=templates,
            css=css,
            sort_field=sort_field,
        )
        self.custom[name.casefold()] = notetype

    @staticmethod
    def _templates(
        raw: Any, name: str, kind: str, names: list[str], ref: str
    ) -> tuple[CardTemplate, ...]:
        if raw is None:
            if kind == "cloze":
                rest = "".join(f"<br>\n{{{{{n}}}}}" for n in names[1:])
                return (
                    CardTemplate(
                        "Cloze", f"{{{{cloze:{names[0]}}}}}", f"{{{{cloze:{names[0]}}}}}{rest}"
                    ),
                )
            return generic_notetype(name, names).templates
        if not isinstance(raw, list) or not raw or len(raw) > MAX_TEMPLATES:
            raise CorruptPackageError(
                f"notetype {name!r} needs 1-{MAX_TEMPLATES} templates", source_ref=ref
            )
        out = []
        for i, t in enumerate(raw, start=1):
            if not isinstance(t, dict):
                raise CorruptPackageError(
                    f"template {i} of {name!r} is not an object", source_ref=ref
                )
            front, back = t.get("front", t.get("qfmt")), t.get("back", t.get("afmt"))
            if not isinstance(front, str) or not isinstance(back, str):
                raise CorruptPackageError(
                    f"template {i} of {name!r} needs front and back", source_ref=ref
                )
            label = t.get("name")
            out.append(
                CardTemplate(
                    label if isinstance(label, str) and label else f"Card {i}", front, back
                )
            )
        if kind == "cloze" and len(out) != 1:
            raise CorruptPackageError("a cloze notetype has exactly one template", source_ref=ref)
        return tuple(out)

    def _lookup(self, name: str) -> ImportedNotetype | None:
        return self.custom.get(name.strip().casefold()) or builtin_by_name(name)

    def _infer(
        self, names: list[str] | None, count: int, shorthand_cloze: bool
    ) -> ImportedNotetype:
        if shorthand_cloze:
            return CLOZE
        if names is not None:
            for nt in [*self.custom.values(), BASIC, CLOZE]:
                if {f.name for f in nt.fields} == set(names):
                    return nt
            if set(names) <= {"Front", "Back"}:
                return BASIC
            return generic_notetype("Imported", names)
        if count <= 2:
            return BASIC
        return generic_notetype("Imported", [f"Field {i}" for i in range(1, count + 1)])

    # --- notes -------------------------------------------------------------------------

    def add_note(self, obj: Any, deck: tuple[str, ...], ref: str) -> None:
        c = self.collector
        if not isinstance(obj, dict):
            c.warn("W_NOTE_SKIPPED", "a note is not an object", ref)
            return
        source, shorthand_cloze = obj.get("fields"), False
        if source is None:
            if "text" in obj:
                source, shorthand_cloze = (
                    {"Text": obj["text"], "Back Extra": obj.get("extra", "")},
                    True,
                )
            elif "front" in obj or "back" in obj:
                source = {"Front": obj.get("front", ""), "Back": obj.get("back", "")}
        if not isinstance(source, dict | list):
            c.warn("W_NOTE_SKIPPED", "a note has no fields", ref)
            return
        wanted = obj.get("notetype")
        notetype = self._lookup(wanted) if isinstance(wanted, str) and wanted.strip() else None
        names = list(source) if isinstance(source, dict) else None
        if notetype is None:
            if isinstance(wanted, str) and wanted.strip() and names is not None:
                notetype = generic_notetype(wanted, names)
            elif isinstance(wanted, str) and wanted.strip():
                notetype = generic_notetype(
                    wanted, [f"Field {i}" for i in range(1, len(source) + 1)]
                )
            else:
                notetype = self._infer(names, len(source), shorthand_cloze)
        values = self._values(source, notetype, ref)
        if values is None:
            return
        if not values[0].strip():
            c.warn("W_NOTE_SKIPPED", "the first field is empty", ref)
            return
        if isinstance(obj.get("deck"), str) and obj["deck"].strip():
            deck = split_deck_name(obj["deck"], self.limits) or deck
        guid = obj.get("guid")
        if not isinstance(guid, str) or not guid.strip():
            guid = ""
        elif not valid_guid(guid):
            c.warn("W_GUID_REPLACED", "the guid is longer than 255 bytes", ref)
            guid = ""
        if not guid:
            guid = self.guids.make(notetype.key, values, deck)
        c.add_notetype(notetype)
        fields = tuple(clip_field(v, self.limits, c, ref) for v in values)
        c.add_note(
            ImportedNote(
                guid, notetype.key, fields, clean_tags(_string_list(obj.get("tags"))), deck, ref
            )
        )

    def _values(
        self, source: dict | list, notetype: ImportedNotetype, ref: str
    ) -> list[str] | None:
        """The field texts in the order of the notetype, or ``None`` if the note is dropped."""
        names = [f.name for f in notetype.fields]
        if isinstance(source, dict):
            index = {n: i for i, n in enumerate(names)}
            values = [""] * len(names)
            unknown = []
            for key, raw in source.items():
                text = _text(raw)
                if text is None:
                    self.collector.warn("W_NOTE_SKIPPED", f"field {key!r} is not text", ref)
                    return None
                if key in index:
                    values[index[key]] = text
                else:
                    unknown.append(str(key))
        else:
            texts = [_text(raw) for raw in source]
            if any(t is None for t in texts):
                self.collector.warn("W_NOTE_SKIPPED", "a field is not text", ref)
                return None
            values = [t or "" for t in texts][: len(names)]
            values += [""] * (len(names) - len(values))
            unknown = [f"#{i}" for i in range(len(names) + 1, len(texts) + 1)]
        if unknown:
            self.collector.warn(
                "W_UNSUPPORTED",
                f"fields not in notetype {notetype.name!r} were dropped: {unknown}",
                ref,
            )
        return values

    # --- containers --------------------------------------------------------------------

    def read_container(self, obj: dict, parent: tuple[str, ...], level: int, ref: str) -> None:
        self.limits.check("depth", level, source_ref=ref)
        name = obj.get("name")
        parts = split_deck_name(name, self.limits) if isinstance(name, str) else ()
        # The top object of a single file names the deck itself (absolute). In a folder import its
        # name is below the folder deck. Child decks are always below their parent.
        path = (parts or parent) if level == 0 and not self.relative else (*parent, *parts)
        self.limits.check("depth", len(path), source_ref=ref)
        description = obj.get("description")
        if isinstance(description, str) and description:
            self.collector.add_deck(path, description, ref)
        for i, definition in enumerate(obj.get("notetypes") or []):
            self._define_notetype(definition, f"{ref}:notetypes[{i}]")
        notes = obj.get("notes") or []
        if not isinstance(notes, list):
            raise CorruptPackageError("notes must be a list", source_ref=ref)
        for i, note in enumerate(notes, start=1):
            self.add_note(note, path, f"{ref}:notes[{i}]")
        children = obj.get("decks") or []
        if not isinstance(children, list):
            raise CorruptPackageError("decks must be a list", source_ref=ref)
        for i, child in enumerate(children, start=1):
            if not isinstance(child, dict):
                raise CorruptPackageError(
                    "a deck must be an object", source_ref=f"{ref}:decks[{i}]"
                )
            self.read_container(child, path, level + 1, f"{ref}:decks[{i}]")


def _is_repo_note(obj: Any) -> bool:
    return (
        isinstance(obj, dict)
        and isinstance(obj.get("note_id"), str)
        and isinstance(obj.get("fields"), dict)
        and "notetype" in obj
    )


def read_json(
    data: bytes,
    *,
    identity: str,
    default_deck: tuple[str, ...],
    collector: Collector,
    relative: bool = False,
) -> None:
    """Parse the bytes of a JSON deck file into ``collector``.

    ``relative`` is for folder imports: the ``name`` of the top object is below ``default_deck``.
    """
    value = load_json(data, collector.limits, identity)
    if _is_repo_note(value):
        value = {"notes": [_repo_note_as_simple(value)]}
    run = _Import(collector, identity, relative)
    if isinstance(value, list):
        value = {"notes": value}
    if not isinstance(value, dict):
        raise CorruptPackageError("the JSON must be a list or an object", source_ref=identity)
    run.read_container(value, default_deck, 0, identity)


def _repo_note_as_simple(obj: dict) -> dict:
    """A deck-repo note file on its own: the notetype is unknown, field ids become names."""
    guid = obj.get("anki_guid") if isinstance(obj.get("anki_guid"), str) else obj["note_id"]
    return {"guid": guid, "fields": obj["fields"], "tags": obj.get("tags")}


# --- deck repository (data contract section 4.1) ---------------------------------------


def is_deck_repo(root: Path) -> bool:
    """True if the folder has the top level layout of a deck repository."""
    return all(_is_real_dir(root / name) for name in ("notetypes", "decks"))


def _is_real_dir(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except OSError:
        return False


def _subdirs(path: Path) -> list[Path]:
    """The real subfolders of a real folder, in name order. A linked folder is left out."""
    if not _is_real_dir(path):
        return []
    try:
        with os.scandir(path) as it:
            return sorted(
                (Path(e.path) for e in it if e.is_dir(follow_symlinks=False)), key=lambda p: p.name
            )
    except OSError:
        return []


def _read_text(path: Path, budget: Budget, ref: str) -> str:
    if not path.is_file():
        return ""
    return decode_text(budget.read(path, ref), source_ref=ref)


def _safe_part(value: Any, ref: str) -> str:
    """A name from a file that is used as one folder name. No separators, no ``..``."""
    if not isinstance(value, str) or value in ("", ".", "..") or any(c in value for c in "/\\\x00"):
        raise UnsafePackageError("a template id is not a plain folder name", source_ref=ref)
    return value


def _json_files(path: Path) -> list[Path]:
    """The ``*.json`` files directly in a folder, in name order. Links are left out."""
    try:
        with os.scandir(path) as it:
            found = [
                Path(e.path)
                for e in it
                if e.name.endswith(".json") and e.is_file(follow_symlinks=False)
            ]
    except OSError:
        return []
    return sorted(found, key=lambda p: p.name)


def read_deck_repo(root: Path, collector: Collector, budget: Budget) -> None:
    """Read ``notetypes/``, ``decks/*/deck.json`` and the note files of a deck repository."""
    limits = collector.limits
    field_names: dict[str, dict[str, str]] = {}
    for nt_dir in _subdirs(root / "notetypes"):
        ref = f"notetypes/{nt_dir.name}"
        meta = load_json(budget.read(nt_dir / "notetype.json", ref), limits, ref)
        if not isinstance(meta, dict):
            raise CorruptPackageError("notetype.json must be an object", source_ref=ref)
        fields, ids = [], {}
        for i, f in enumerate(meta.get("fields") or []):
            name = f.get("name") if isinstance(f, dict) else f
            fid = f.get("field_id") if isinstance(f, dict) else f
            if not isinstance(name, str) or not name:
                raise CorruptPackageError(f"field {i + 1} has no name", source_ref=ref)
            fields.append(Field(name, fid if isinstance(fid, str) else None))
            ids[str(fid)] = name
        templates = []
        for i, t in enumerate(meta.get("templates") or [], start=1):
            tid = t.get("template_id") if isinstance(t, dict) else t
            label = t.get("name") if isinstance(t, dict) else None
            tdir = nt_dir / "templates" / _safe_part(tid, ref)
            tref = f"{ref}/templates/{tid}"
            real = _is_real_dir(tdir.parent) and _is_real_dir(tdir)  # no linked folders
            front = _read_text(tdir / "front.html", budget, tref) if real else ""
            back = _read_text(tdir / "back.html", budget, tref) if real else ""
            templates.append(CardTemplate(label or f"Card {i}", front, back, str(tid)))
        kind = "cloze" if meta.get("kind") == "cloze" else "standard"
        sort_id = meta.get("sort_field_id")
        sort_field = ids.get(str(sort_id)) if sort_id else None
        if not fields or not templates:
            raise CorruptPackageError("a notetype needs fields and templates", source_ref=ref)
        collector.add_notetype(
            ImportedNotetype(
                key=nt_dir.name,
                name=str(meta.get("name") or nt_dir.name),
                kind=kind,
                fields=tuple(fields),
                templates=tuple(templates),
                css=_read_text(nt_dir / "style.css", budget, ref),
                sort_field=sort_field,
            )
        )
        field_names[nt_dir.name] = ids
    deck_dirs = []
    for d in _subdirs(root / "decks"):
        ref = f"decks/{d.name}"
        meta = load_json(budget.read(d / "deck.json", ref), limits, ref)
        if not isinstance(meta, dict):
            raise CorruptPackageError("deck.json must be an object", source_ref=ref)
        deck_dirs.append((d, meta))
    by_id = {m.get("deck_id"): m for _, m in deck_dirs if isinstance(m.get("deck_id"), str)}

    def deck_path(meta: dict, slug: str) -> tuple[str, ...]:
        parts, current = [], meta
        for _ in range(limits.max_depth + 1):
            parts.append(str(current.get("name") or slug))
            parent_id = current.get("parent")
            parent = by_id.get(parent_id) if isinstance(parent_id, str) else None
            if parent is None:
                return tuple(nfc(p) for p in reversed(parts))
            current = parent
        raise LimitExceededError("deck parents are cyclic or too deep", source_ref=f"decks/{slug}")

    for d, meta in deck_dirs:
        path = deck_path(meta, d.name)
        description = meta.get("description")
        collector.add_deck(
            path, description if isinstance(description, str) else "", f"decks/{d.name}"
        )
        for shard in _subdirs(d / "notes"):
            for note_file in _json_files(shard):
                ref = f"decks/{d.name}/notes/{shard.name}/{note_file.name}"
                _add_repo_note(collector, budget, note_file, ref, path, field_names)


def _add_repo_note(
    collector: Collector,
    budget: Budget,
    path: Path,
    ref: str,
    deck: tuple[str, ...],
    field_names: Mapping[str, Mapping[str, str]],
) -> None:
    obj = load_json(budget.read(path, ref), collector.limits, ref)
    notetype_key = obj.get("notetype") if isinstance(obj, dict) else None
    names = field_names.get(notetype_key) if isinstance(notetype_key, str) else None
    if (
        not isinstance(notetype_key, str)
        or names is None
        or not isinstance(obj.get("fields"), dict)
    ):
        collector.warn("W_NOTE_SKIPPED", "the note has an unknown notetype or no fields", ref)
        return
    notetype = collector.notetypes[notetype_key]
    by_name = {names.get(fid, fid): _text(v) for fid, v in obj["fields"].items()}
    values = [by_name.get(f.name) or "" for f in notetype.fields]
    raw_guid = obj.get("anki_guid")
    guid = raw_guid if isinstance(raw_guid, str) else ""
    guid = guid if valid_guid(guid) else str(obj.get("note_id") or "")
    fields = tuple(clip_field(v, collector.limits, collector, ref) for v in values)
    collector.add_note(
        ImportedNote(
            guid, notetype_key, fields, clean_tags(_string_list(obj.get("tags"))), deck, ref
        )
    )


class JsonDeckReader:
    """PackageReader for ``.json`` deck files."""

    name = "json"
    extensions = (".json",)

    def sniff(self, path: Path) -> bool:
        return detect.detect(path) == detect.KIND_JSON

    def read(self, path: Path, limits: ImportLimits = DEFAULT_LIMITS) -> ImportedPackage:
        identity = nfc(path.name)
        data = Budget(limits).read(path, identity)
        collector = Collector(limits)
        read_json(
            data,
            identity=identity,
            default_deck=(nfc(path.stem).strip() or "Imported",),
            collector=collector,
        )
        return collector.build("json")
