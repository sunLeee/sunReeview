"""Read notetypes, decks and notes out of an Anki collection database (schema 11 or 18).

Schema 11 keeps notetypes and decks as JSON in the ``col`` row. Schema 18 keeps them in the
tables ``notetypes``, ``fields``, ``templates`` and ``decks`` with protobuf blobs. Notes use
the same layout in both. The database is untrusted: it is opened read-only and every value is
checked. Scheduling data (cards, review log) is not carried over; the reader only counts it.

Ported from Anki (commit d0d3522): the table layout and the meaning of the protobuf fields
come from ``rslib/src/storage/upgrades/schema15_upgrade.sql``, ``proto/anki/notetypes.proto``
and ``proto/anki/decks.proto``.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.parse
from collections.abc import Iterator
from contextlib import closing
from html import unescape
from pathlib import Path
from typing import Any

from sunreeview.ioport.apkg import _proto
from sunreeview.ioport.model import (
    CorruptPackageError,
    ImportedDeck,
    ImportedNote,
    ImportedNotetype,
    ImportLimits,
    ImportNotice,
    LimitExceededError,
    TooNewError,
)
from sunreeview.render.types import CardTemplate, Field

FIELD_SEPARATOR = "\x1f"
LATEST_SCHEMA = 18
DEFAULT_DECK = "Default"
_DEFAULT_DECK_ID = 1
_ORIGINAL_STOCK_IMAGE_OCCLUSION = 6
_MAX_REF_NOTICES = 50
_NOTE_BATCH = 1000
# Wall-clock budget of all queries on one collection. The file size limits do not bound the cost
# of a query: a view named like a table can recurse for hours. SQLite calls the progress handler
# every _PROGRESS_STEPS virtual machine instructions.
QUERY_BUDGET_SECONDS = 30.0
_PROGRESS_STEPS = 100_000

# Media references in field text: tags that load a file, and [sound:...] tags.
_TAG_REF = re.compile(
    r"<(?:img|audio|video|source|object|embed)\b[^<>]{0,2000}?"
    r"""\b(?:src|data)\s*=\s*(?:"([^"]{1,1000})"|'([^']{1,1000})'|([^\s"'<>]{1,1000}))""",
    re.IGNORECASE,
)
_SOUND_REF = re.compile(r"\[sound:([^\[\]]{1,1000})\]")


class CollectionData:
    """What ``read_collection`` finds. Plain holder, filled in by the reader."""

    def __init__(self) -> None:
        self.notetypes: list[ImportedNotetype] = []
        self.notes: list[ImportedNote] = []
        self.decks: list[ImportedDeck] = []
        self.warnings: list[ImportNotice] = []
        self.media_refs: set[str] = set()


def _unicase(a: str, b: str) -> int:
    a, b = a.casefold(), b.casefold()
    return (a > b) - (a < b)


class _Deadline:
    """Progress handler of one connection: aborts the running statement after the budget."""

    def __init__(self, seconds: float) -> None:
        self._end = time.monotonic() + seconds
        self.expired = False

    def __call__(self) -> int:
        self.expired = self.expired or time.monotonic() > self._end
        return int(self.expired)  # a non-zero value makes SQLite stop with "interrupted"


def _open_readonly(db_path: Path, deadline: _Deadline) -> sqlite3.Connection:
    con = sqlite3.connect(f"{db_path.as_uri()}?mode=ro&immutable=1", uri=True)
    con.set_progress_handler(deadline, _PROGRESS_STEPS)
    con.create_collation("unicase", _unicase)
    con.execute("PRAGMA query_only = ON")
    con.execute("PRAGMA trusted_schema = OFF")
    return con


def read_collection(db_path: Path, member: str, limits: ImportLimits) -> CollectionData:
    """Read the collection. ``member`` names the archive member, for messages."""
    data = CollectionData()
    deadline = _Deadline(QUERY_BUDGET_SECONDS)
    try:
        with closing(_open_readonly(db_path, deadline)) as con:
            _read(con, member, limits, data)
    except sqlite3.Error as exc:
        if deadline.expired:
            raise LimitExceededError(
                f"{member}: reading the collection took longer than "
                f"{QUERY_BUDGET_SECONDS:g} seconds",
                source_ref=member,
            ) from exc
        raise CorruptPackageError(f"{member}: not a readable collection ({exc})") from exc
    except (RecursionError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CorruptPackageError(f"{member}: malformed collection data ({exc!r})") from exc
    return data


def _reject_views_and_triggers(con: sqlite3.Connection, member: str) -> None:
    """A real collection has only tables and indexes. A view or trigger can hide a query that
    never ends or that shadows a table such as ``notes``, so it is refused before any query."""
    extra = con.execute(
        "select type from sqlite_master where type not in ('table', 'index') limit 1"
    ).fetchone()
    if extra is not None:
        raise CorruptPackageError(f"{member}: the collection holds a {extra[0]}, not only tables")


def _read(con: sqlite3.Connection, member: str, limits: ImportLimits, data: CollectionData) -> None:
    _reject_views_and_triggers(con, member)
    row = con.execute("select ver, models, decks from col limit 1").fetchone()
    if row is None:
        raise CorruptPackageError(f"{member}: the col table is empty")
    version = row[0]
    if not isinstance(version, int) or version < 1:
        raise CorruptPackageError(f"{member}: bad schema version {version!r}")
    if version > LATEST_SCHEMA:
        raise TooNewError(f"{member}: schema version {version} is newer than {LATEST_SCHEMA}")
    has_tables = con.execute(
        "select 1 from sqlite_master where type = 'table' and name = 'notetypes'"
    ).fetchone()
    if has_tables:
        notetypes, deck_rows = _schema18_notetypes_and_decks(con, member, data)
    else:
        notetypes, deck_rows = _schema11_notetypes_and_decks(row[1], row[2], member, data)
    data.notetypes = list(notetypes.values())
    for deck_id, (path, _, _) in deck_rows.items():
        limits.check("depth", len(path), source_ref=f"{member}:deck {deck_id}")

    card_deck = _first_card_decks(con)
    # Count at most one note above the limit, so a huge table is not scanned to the end.
    count = con.execute(
        "select count(*) from (select 1 from notes limit ?)", (limits.max_notes + 1,)
    ).fetchone()[0]
    limits.check("notes", count, source_ref=member)
    _read_notes(con, member, limits, data, notetypes, deck_rows, card_deck)
    _count_scheduling(con, data, member)

    used = {note.deck_path for note in data.notes}
    for deck_id, (path, description, filtered) in deck_rows.items():
        if filtered or (deck_id == _DEFAULT_DECK_ID and path not in used):
            continue
        data.decks.append(ImportedDeck(path, description, f"{member}:deck {deck_id}"))


def _deck_path(name: str, *, separator: str) -> tuple[str, ...]:
    parts = tuple(p for p in name.split(separator) if p.strip())
    return parts or (DEFAULT_DECK,)


# ---------------------------------------------------------------------------
# Notetypes and decks
# ---------------------------------------------------------------------------

DeckRows = dict[int, tuple[tuple[str, ...], str, bool]]


def _valid_notetype(nt: ImportedNotetype) -> str | None:
    """Return why a notetype cannot be used, or None."""
    names = [f.name for f in nt.fields]
    if not names or not nt.templates:
        return "it has no fields or no templates"
    if "" in names or len({n.casefold() for n in names}) != len(names):
        return "its field names are empty or repeated"
    if nt.kind == "cloze" and len(nt.templates) != 1:
        return "a cloze notetype must have exactly one template"
    return None


def _accept_notetype(
    nt: ImportedNotetype, out: dict[int, ImportedNotetype], mid: int, data: CollectionData
) -> None:
    problem = _valid_notetype(nt)
    if problem is None:
        out[mid] = nt
    else:
        data.warnings.append(
            ImportNotice(
                "W_NOTE_SKIPPED",
                f"notetype {nt.name!r} is not usable: {problem}",
                f"notetype {mid}",
            )
        )


def _schema11_notetypes_and_decks(
    models_json: str, decks_json: str, member: str, data: CollectionData
) -> tuple[dict[int, ImportedNotetype], DeckRows]:
    models = json.loads(models_json)
    decks = json.loads(decks_json)
    if not isinstance(models, dict) or not isinstance(decks, dict):
        raise CorruptPackageError(f"{member}: models or decks are not JSON objects")
    notetypes: dict[int, ImportedNotetype] = {}
    for key, model in sorted(models.items(), key=lambda kv: int(kv[0])):
        mid = int(key)
        fields = tuple(Field(str(f["name"])) for f in sorted(model["flds"], key=lambda f: f["ord"]))
        templates = tuple(
            CardTemplate(str(t["name"]), str(t["qfmt"]), str(t["afmt"]))
            for t in sorted(model["tmpls"], key=lambda t: t["ord"])
        )
        sortf = model.get("sortf", 0)
        sort_field = (
            fields[sortf].name if isinstance(sortf, int) and 0 <= sortf < len(fields) else None
        )
        nt = ImportedNotetype(
            key=str(mid),
            name=str(model["name"]),
            kind="cloze" if model.get("type") == 1 else "standard",
            fields=fields,
            templates=templates,
            css=str(model.get("css", "")),
            sort_field=sort_field,
        )
        _accept_notetype(nt, notetypes, mid, data)
    rows: DeckRows = {}
    for key, deck in sorted(decks.items(), key=lambda kv: int(kv[0])):
        deck_id = int(key)
        path = _deck_path(str(deck["name"]), separator="::")
        rows[deck_id] = (path, str(deck.get("desc", "") or ""), bool(deck.get("dyn")))
    return notetypes, rows


def _schema18_notetypes_and_decks(
    con: sqlite3.Connection, member: str, data: CollectionData
) -> tuple[dict[int, ImportedNotetype], DeckRows]:
    fields: dict[int, list[Field]] = {}
    for ntid, name in con.execute("select ntid, name from fields order by ntid, ord"):
        fields.setdefault(ntid, []).append(Field(name))
    templates: dict[int, list[CardTemplate]] = {}
    for ntid, name, config in con.execute(
        "select ntid, name, config from templates order by ntid, ord"
    ):
        qfmt = afmt = ""
        for number, _, value in _proto.iter_fields(bytes(config)):
            if number == 1:
                qfmt = _proto.text_of(value)
            elif number == 2:
                afmt = _proto.text_of(value)
        templates.setdefault(ntid, []).append(CardTemplate(name, qfmt, afmt))
    notetypes: dict[int, ImportedNotetype] = {}
    for mid, name, config in con.execute("select id, name, config from notetypes order by id"):
        kind, sort_idx, css, stock = 0, 0, "", 0
        for number, _, value in _proto.iter_fields(bytes(config)):
            if number == 1:
                kind = _proto.int_of(value)
            elif number == 2:
                sort_idx = _proto.int_of(value)
            elif number == 3:
                css = _proto.text_of(value)
            elif number == 9:
                stock = _proto.int_of(value)
        nt_fields = tuple(fields.get(mid, ()))
        nt = ImportedNotetype(
            key=str(mid),
            name=name,
            kind="cloze" if kind == 1 else "standard",
            fields=nt_fields,
            templates=tuple(templates.get(mid, ())),
            css=css,
            sort_field=nt_fields[sort_idx].name if 0 <= sort_idx < len(nt_fields) else None,
        )
        _accept_notetype(nt, notetypes, mid, data)
        if stock == _ORIGINAL_STOCK_IMAGE_OCCLUSION and mid in notetypes:
            data.warnings.append(
                ImportNotice(
                    "W_UNSUPPORTED",
                    f"notetype {name!r} is an image occlusion notetype; masks are not drawn",
                    f"notetype {mid}",
                )
            )
    rows: DeckRows = {}
    for deck_id, name, kind in con.execute("select id, name, kind from decks order by id"):
        description, filtered = "", False
        for number, _, value in _proto.iter_fields(bytes(kind)):
            if number == 2:
                filtered = True
            elif number == 1:
                for inner, _, inner_value in _proto.iter_fields(_proto.bytes_of(value)):
                    if inner == 4:
                        description = _proto.text_of(inner_value)
        path = _deck_path(name, separator=FIELD_SEPARATOR)
        rows[deck_id] = (path, description, filtered)
    return notetypes, rows


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------


def _first_card_decks(con: sqlite3.Connection) -> dict[int, int]:
    """The deck of each note's first card. A card in a filtered deck counts for its home deck."""
    out: dict[int, int] = {}
    for nid, did, odid in con.execute("select nid, did, odid from cards order by nid, ord, id"):
        out.setdefault(nid, odid or did)
    return out


def _batches(con: sqlite3.Connection) -> Iterator[list[tuple[Any, ...]]]:
    cursor = con.execute("select id, guid, mid, tags, flds from notes order by id")
    while rows := cursor.fetchmany(_NOTE_BATCH):
        yield rows


def _read_notes(
    con: sqlite3.Connection,
    member: str,
    limits: ImportLimits,
    data: CollectionData,
    notetypes: dict[int, ImportedNotetype],
    deck_rows: DeckRows,
    card_deck: dict[int, int],
) -> None:
    seen_guids: set[str] = set()

    def skip(ref: str, why: str) -> None:
        data.warnings.append(ImportNotice("W_NOTE_SKIPPED", why, ref))

    for rows in _batches(con):
        for nid, guid, mid, tags, flds in rows:
            ref = f"{member}:note {nid}"
            nt = notetypes.get(mid)
            if nt is None:
                skip(ref, f"note refers to an unknown or unusable notetype {mid}")
                continue
            values = tuple(str(flds).split(FIELD_SEPARATOR))
            if len(values) != len(nt.fields):
                skip(
                    ref, f"note has {len(values)} fields, notetype {nt.name!r} has {len(nt.fields)}"
                )
                continue
            if any(
                len(v) * 4 > limits.max_field_bytes and len(v.encode()) > limits.max_field_bytes
                for v in values
            ):
                skip(ref, "a field is above the field size limit")
                continue
            guid = str(guid)
            if not guid.strip():
                guid = ""
                data.warnings.append(ImportNotice("W_GUID_REPLACED", "note has an empty guid", ref))
            elif guid in seen_guids:
                skip(ref, f"duplicate guid {guid!r}; the first note with this guid is kept")
                continue
            seen_guids.add(guid)
            did = card_deck.get(nid)
            path = deck_rows[did][0] if did in deck_rows else (DEFAULT_DECK,)
            data.notes.append(
                ImportedNote(
                    guid=guid,
                    notetype_key=nt.key,
                    fields=values,
                    tags=tuple(str(tags).split()),
                    deck_path=path,
                    source_ref=ref,
                )
            )
            for value in values:
                _collect_refs(value, data.media_refs)


def _collect_refs(text: str, refs: set[str]) -> None:
    if "<" not in text and "[sound:" not in text:
        return
    found: list[str] = []
    for match in _TAG_REF.finditer(text):
        found.append(match.group(1) or match.group(2) or match.group(3))
    found.extend(m.group(1) for m in _SOUND_REF.finditer(text))
    for raw in found:
        name = urllib.parse.unquote(unescape(raw))
        if name and "://" not in name and not name.startswith(("data:", "//")):
            refs.add(name)


def _count_scheduling(con: sqlite3.Connection, data: CollectionData, member: str) -> None:
    started = con.execute("select count(*) from cards where type != 0 or queue != 0").fetchone()[0]
    reviews = con.execute("select count(*) from revlog").fetchone()[0]
    if started or reviews:
        data.warnings.append(
            ImportNotice(
                "W_UNSUPPORTED",
                f"scheduling data is dropped: {started} cards with progress, "
                f"{reviews} review log entries. All cards are imported as new.",
                member,
            )
        )
