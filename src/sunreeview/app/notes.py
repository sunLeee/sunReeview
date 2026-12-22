"""Note editing and listing for the local backend (the ``NotesBackend`` of ``web.notes_api``).

``NotesMixin`` is mixed into ``LocalBackend``. It adds, edits, moves and deletes notes, runs
bulk operations, lists notes with a query and renders a preview.

Rules that hold here:

* A note edit is a change of the deck folder, not an event (plan v2, notes). Every file is
  written with a temporary file and ``os.replace``, so a crash leaves the old or the new file.
* ``note_id`` comes from the guid (contract 4.3) and never changes. A card key is derived from
  the note_id and the template or cloze number, so an edit keeps the learning record of every
  card that still exists. A cloze number that disappears leaves an orphan card (7.8): its
  registers and history stay in the log, the queue skips it.
* Suspending is an ``ovr`` event per card. A tag edit writes the note file and, when the tag
  register of an earlier ``tag`` override disagrees, one more ``ovr`` line to settle it.
* A delete moves the note file to ``<data_dir>/local/trash/``. Nothing is erased.

The module also holds the pure helpers that the in-memory demo (``web.demo_notes``) shares.
The plain text matcher here is the default of the search box. A fuller query language can
replace it through ``NotesMixin.note_matcher``.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import random
import re
import shutil
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from sunreeview import events as ev
from sunreeview import ids
from sunreeview.app.deckstore import (
    DECK_SEP,
    CardInfo,
    DeckInfo,
    DeckStore,
    DeckStoreError,
    NoteEntry,
    _clean_tags,
    _notetype_signature,
    deck_path_of,
)
from sunreeview.ioport.model import ImportedNotetype
from sunreeview.render.engine import render_card
from sunreeview.render.textutil import field_is_empty, strip_html
from sunreeview.render.types import CardTemplate, Field, Notetype, RenderError
from sunreeview.render.types import Note as RenderNote
from sunreeview.sched import daycount
from sunreeview.sched.queue import QueueCard
from sunreeview.sched.types import CardState, SchedConfig
from sunreeview.store import contentrepo as cr
from sunreeview.store.fsutil import replace_file
from sunreeview.web.backend import BackendError, NotFoundError

if TYPE_CHECKING:
    import sqlite3

    from sunreeview.app.local_backend import LocalBackend, _Snapshot

FIELD_MAX_CHARS = 200_000
NOTE_MAX_CHARS = 500_000
TAG_MAX_COUNT = 200
TAG_MAX_CHARS = 128
BULK_MAX_NOTES = 10_000
LIST_LIMIT_DEFAULT = 50
LIST_LIMIT_MAX = 500
SORTS = ("field", "created", "due", "ivl", "random")
BULK_OPS = ("add_tag", "remove_tag", "move", "suspend", "unsuspend", "delete")
DEFAULT_DECK_NAME = "Default"
DECK_NAME_MAX_CHARS = 500
_CARD_STATES = ("new", "learn", "review", "relearn")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True, slots=True)
class _PageView:
    """The card states of the cards of one page of notes (not of the whole collection)."""

    now_epoch: int
    cards: dict[str, QueueCard]
    flags: dict[str, int]


_SQL_CHUNK = 400  # stays far below the SQLite limit on bound variables


# ----- errors -------------------------------------------------------------------------


class NoteValidationError(BackendError):
    """The input is well formed JSON but not an acceptable note (HTTP 422)."""

    status = 422

    def __init__(self, code: str, message: str, *, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message, detail=detail)
        self.code = code


class NoteConflictError(BackendError):
    """The change clashes with what is stored (HTTP 409)."""

    code = "conflict"
    status = 409


class NotesSearchError(BackendError):
    """The search text cannot be read (HTTP 422, code ``E_SEARCH``). ``pos`` is a char index."""

    code = "E_SEARCH"
    status = 422

    def __init__(self, message: str, pos: int = 0) -> None:
        super().__init__(message, detail={"pos": pos})
        self.pos = pos


# ----- built-in notetypes -------------------------------------------------------------

_BASIC_CSS = ".card { font-size: 20px; text-align: center; }"


def _std(name: str, fields: Sequence[str], templates: Sequence[tuple[str, str, str]]):
    return ImportedNotetype(
        key=name,
        name=name,
        kind="standard",
        fields=tuple(Field(f) for f in fields),
        templates=tuple(CardTemplate(n, q, a) for n, q, a in templates),
        css=_BASIC_CSS,
    )


_BACK = "{{FrontSide}}\n\n<hr id=answer>\n\n"
BUILTIN_NOTETYPES: tuple[ImportedNotetype, ...] = (
    _std("Basic", ["Front", "Back"], [("Card 1", "{{Front}}", _BACK + "{{Back}}")]),
    _std(
        "Basic (and reversed card)",
        ["Front", "Back"],
        [
            ("Card 1", "{{Front}}", _BACK + "{{Back}}"),
            ("Card 2", "{{Back}}", "{{FrontSide}}\n\n<hr id=answer>\n\n{{Front}}"),
        ],
    ),
    ImportedNotetype(
        key="Cloze",
        name="Cloze",
        kind="cloze",
        fields=(Field("Text"), Field("Back Extra")),
        templates=(CardTemplate("Cloze", "{{cloze:Text}}", "{{cloze:Text}}<br>\n{{Back Extra}}"),),
        css=_BASIC_CSS,
    ),
)


def builtin_notetype(nt: ImportedNotetype) -> Notetype:
    """The stored form of a built-in notetype, with the ids ``DeckStore.ensure_notetype`` gives."""
    ntid = ids.derived_base32_id("notetype", _notetype_signature(nt))
    field_ids = ids.assign_hex8_ids("field", ntid, [(f.name, None) for f in nt.fields])
    tmpl_ids = ids.assign_hex8_ids("template", ntid, [(t.name, None) for t in nt.templates])
    return Notetype(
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


def notetype_json(nt: Notetype) -> dict[str, Any]:
    return {
        "id": nt.id_key,
        "name": nt.name,
        "kind": nt.kind,
        "fields": [f.name for f in nt.fields],
        "templates": [t.name for t in nt.templates],
    }


# ----- pure helpers (shared with the demo) --------------------------------------------


def plain_text(html_text: str) -> str:
    return strip_html(html_text).strip()


def clean_tag_list(raw: object) -> tuple[str, ...]:
    """Validate and normalise a list of tags (spaces become ``_``, duplicates go)."""
    if not isinstance(raw, list) or any(not isinstance(t, str) for t in raw):
        raise NoteValidationError("E_TAGS", "tags must be a list of strings.")
    if len(raw) > TAG_MAX_COUNT:
        raise NoteValidationError("E_TAGS", f"a note can have at most {TAG_MAX_COUNT} tags.")
    out = _clean_tags(tuple(raw))
    for tag in out:
        _check_tag(tag)
    return out


def clean_one_tag(raw: object) -> str:
    if not isinstance(raw, str):
        raise NoteValidationError("E_TAGS", "value must be a tag name.")
    tags = _clean_tags((raw,))
    if len(tags) != 1:
        raise NoteValidationError("E_TAGS", "value must be a tag name.")
    _check_tag(tags[0])
    return tags[0]


def _check_tag(tag: str) -> None:
    if len(tag) > TAG_MAX_CHARS or _CTRL.search(tag):
        raise NoteValidationError("E_TAGS", "a tag is too long or has control characters.")
    try:
        tag.encode("utf-8")
    except UnicodeEncodeError:
        raise NoteValidationError("E_TAGS", "a tag is not valid text.") from None


def check_field_values(nt: Notetype, raw: object, *, partial: bool) -> dict[str, str]:
    """Check ``{field name: html}`` against the notetype. ``partial`` allows missing fields."""
    if not isinstance(raw, dict):
        raise NoteValidationError("E_FIELDS", "fields must be an object.")
    names = {f.name for f in nt.fields}
    out: dict[str, str] = {}
    total = 0
    for name, value in raw.items():
        if name not in names:
            raise NoteValidationError("E_UNKNOWN_FIELD", f"the notetype has no field {name!r}.")
        if not isinstance(value, str):
            raise NoteValidationError("E_FIELDS", f"field {name!r} must be a string.")
        if len(value) > FIELD_MAX_CHARS:
            raise NoteValidationError("E_TOO_LARGE", f"field {name!r} is too large.")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise NoteValidationError("E_FIELDS", f"field {name!r} is not valid text.") from None
        total += len(value)
        out[name] = value
    if total > NOTE_MAX_CHARS:
        raise NoteValidationError("E_TOO_LARGE", "the note is too large.")
    if not partial:
        for f in nt.fields:
            out.setdefault(f.name, "")
    return out


def check_cards(note_id: str, values: Mapping[str, str], nt: Notetype) -> list[tuple[str, int]]:
    """Return the ``(card_key, ord)`` list of the note or raise ``NoteValidationError``.

    The first field must hold something, and the note must make at least one card.
    """
    first = values.get(nt.fields[0].name, "")
    if field_is_empty(first) or (not plain_text(first) and "<img" not in first.lower()):
        raise NoteValidationError("E_EMPTY_FIELD", "the first field is empty.")
    rnote = RenderNote(note_id, nt.id_key, dict(values), ())
    try:
        keys = DeckStore._card_keys(note_id, rnote, nt)
    except (RenderError, ids.IdError) as exc:
        raise NoteValidationError("E_CARDS", f"the note cannot make cards: {exc}") from exc
    if not keys:
        code = "E_NO_CLOZE" if nt.kind == "cloze" else "E_NO_CARDS"
        raise NoteValidationError(code, "the note would have no card.")
    return keys


def utc_text(epoch: float) -> str:
    return dt.datetime.fromtimestamp(int(epoch), dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def due_text(state: Any, offset_min: int) -> str | None:
    """``due`` of a card for the API: a date, a local date and time, or ``None`` (new)."""
    if state is None or state.ty == 0:
        return None
    if isinstance(state.due, str):
        return state.due
    if isinstance(state.due, int) and state.qu == 1:
        local = dt.datetime.fromtimestamp(state.due, dt.timezone(dt.timedelta(minutes=offset_min)))
        return local.strftime("%Y-%m-%dT%H:%M")
    return None


def card_json(
    card_id: str,
    ord_: int,
    template: str,
    state: Any,
    *,
    suspended: bool,
    buried: bool,
    flag: int,
    offset_min: int,
) -> dict[str, Any]:
    ty = int(state.ty) if state is not None else 0
    return {
        "card_id": card_id,
        "ord": ord_,
        "template": template,
        "state": _CARD_STATES[ty] if 0 <= ty < 4 else "new",
        "due": due_text(state, offset_min),
        "ivl": int(state.ivl) if state is not None else 0,
        "suspended": suspended,
        "buried": buried,
        "flag": flag,
    }


def template_name(nt: Notetype, ord_: int) -> str:
    if nt.kind == "cloze":
        return f"{nt.templates[0].name} {ord_ + 1}"
    return nt.templates[ord_].name if 0 <= ord_ < len(nt.templates) else f"Card {ord_ + 1}"


def sort_field_text(nt: Notetype, values: Mapping[str, str]) -> str:
    name = nt.sort_field or nt.fields[0].name
    return plain_text(values.get(name, ""))


def parse_plain_query(q: str) -> list[tuple[bool, str]]:
    """Split a query into ``(negated, text)`` terms: words, ``"phrases"`` and ``-negation``."""
    terms: list[tuple[bool, str]] = []
    i, n = 0, len(q)
    while i < n:
        if q[i].isspace():
            i += 1
            continue
        neg = q[i] == "-" and i + 1 < n and not q[i + 1].isspace()
        if neg:
            i += 1
        if q[i] == '"':
            end = q.find('"', i + 1)
            if end < 0:
                raise NotesSearchError("a quote is not closed.", i)
            text, i = q[i + 1 : end], end + 1
        else:
            start = i
            while i < n and not q[i].isspace():
                i += 1
            text = q[start:i]
        if text:
            terms.append((neg, text.casefold()))
    return terms


def plain_matcher(q: str) -> Callable[[Sequence[str]], bool] | None:
    """A matcher over the raw field values: every term must be inside some field's text."""
    terms = parse_plain_query(q)
    if not terms:
        return None

    def match(values: Sequence[str]) -> bool:
        texts = [plain_text(v).casefold() for v in values]
        for neg, text in terms:
            hit = any(text in t for t in texts)
            if hit == neg:
                return False
        return True

    return match


def apply_listing(
    rows: list[dict[str, Any]],
    *,
    sort: str,
    direction: str,
    limit: int,
    offset: int,
) -> tuple[int, list[dict[str, Any]]]:
    """Sort ``rows`` (each has ``_sort`` keys) and cut a page. Return ``(total, page)``."""
    if sort == "random":
        random.Random().shuffle(rows)
    else:
        have = [r for r in rows if r["_sort"][sort] is not None]
        none = [r for r in rows if r["_sort"][sort] is None]
        have.sort(key=lambda r: (r["_sort"][sort], r["_sort"]["pos"]), reverse=direction == "desc")
        rows = have + none
    return len(rows), rows[offset : offset + limit]


def check_listing_args(sort: str, direction: str, limit: int, offset: int) -> None:
    from sunreeview.web.backend import BadRequestError

    if sort not in SORTS:
        raise BadRequestError("sort is not one of " + ", ".join(SORTS) + ".")
    if direction not in ("asc", "desc"):
        raise BadRequestError("dir must be asc or desc.")
    if not 1 <= limit <= LIST_LIMIT_MAX:
        raise BadRequestError(f"limit must be 1 to {LIST_LIMIT_MAX}.")
    if offset < 0:
        raise BadRequestError("offset must be 0 or more.")


def check_bulk_args(note_ids: object, op: object, value: object) -> tuple[list[str], str]:
    if not isinstance(note_ids, list) or len(note_ids) > BULK_MAX_NOTES:
        raise NoteValidationError("E_BULK", f"note_ids must be a list of up to {BULK_MAX_NOTES}.")
    if op not in BULK_OPS:
        raise NoteValidationError("E_BULK_OP", "op is not one of " + ", ".join(BULK_OPS) + ".")
    for nid in note_ids:
        if not isinstance(nid, str) or ids.NOTE_ID_RE.fullmatch(nid) is None:
            raise NoteValidationError("E_NOTE_ID", "a note id is not valid.")
    if value is not None and not isinstance(value, str):
        raise NoteValidationError("E_BULK", "value must be a string or null.")
    return list(dict.fromkeys(note_ids)), str(op)


# ----- the mixin ----------------------------------------------------------------------


@dataclass(slots=True)
class _Prepared:
    entry: NoteEntry
    note: cr.Note
    deck: DeckInfo


class NotesMixin:
    """Note operations on top of ``LocalBackend`` (uses its store, cache and event writer)."""

    #: Optional hook: ``note_matcher(q)`` returns ``None`` (match all) or a predicate over the
    #: raw field values of a note. A search module can replace the plain text default.
    note_matcher: Callable[[str], Callable[[Sequence[str]], bool] | None] = staticmethod(
        plain_matcher
    )

    # Provided by ``LocalBackend`` (the one definition). Seen by the type checker only, so
    # nothing here exists at runtime and the real attributes and methods are not shadowed.
    if TYPE_CHECKING:
        store: DeckStore
        _conn: sqlite3.Connection
        _cards: dict[str, CardInfo]
        _now: Callable[[], float]
        _broken: set[str]

        def _cfg_values(self) -> dict[tuple[str, str], Any]: ...
        def _sched_cfg(
            self,
            values: dict[tuple[str, str], Any],
            offset: int,
            deck_id: str | None,
            extend: tuple[int, int] = (0, 0),
        ) -> SchedConfig: ...
        def _offset_minutes(self, now_epoch: int) -> int: ...
        def _override(self, op: str, tgt: str, val: Any, **extra: Any) -> int: ...
        def _snapshot(self) -> _Snapshot: ...
        def _refresh_universe(self) -> None: ...
        def _sync_cache(self, *, full: bool = False) -> None: ...

    # ----- small helpers --------------------------------------------------------------

    def _entry(self, note_id: str) -> NoteEntry:
        if not isinstance(note_id, str) or ids.NOTE_ID_RE.fullmatch(note_id) is None:
            raise NotFoundError("There is no such note.")
        entry = self.store.notes.get(note_id)
        if entry is None:
            raise NotFoundError("There is no such note.")
        return entry

    def _local_root(self) -> Path:
        return self.store.repo.root.parent

    def _meta(self) -> dict[str, int]:
        meta = getattr(self, "_note_meta", None)
        if meta is None:
            meta = {}
            path = self._local_root() / "notemeta.json"
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                meta = {k: int(v) for k, v in data.items() if isinstance(v, int)}
            except (OSError, ValueError, AttributeError):
                meta = {}
            self._note_meta = meta
            self._note_meta_dirty = False
        return meta

    def _created_epoch(self, entry: NoteEntry) -> int:
        meta = self._meta()
        if entry.note.note_id in meta:
            return meta[entry.note.note_id]
        try:
            return int((self.store.repo.root / entry.rel).stat().st_mtime)
        except OSError:
            return 0

    def _remember_created(self, entry: NoteEntry, epoch: int | None = None) -> None:
        meta = self._meta()
        if entry.note.note_id not in meta:
            meta[entry.note.note_id] = self._created_epoch(entry) if epoch is None else epoch
            self._note_meta_dirty = True

    def _flush_meta(self) -> None:
        if not getattr(self, "_note_meta_dirty", False):
            return
        path = self._local_root() / "notemeta.json"
        tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
        try:
            tmp.write_text(json.dumps(self._meta(), sort_keys=True), encoding="utf-8", newline="\n")
            replace_file(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        self._note_meta_dirty = False

    def _known_notetypes(self) -> dict[str, Notetype]:
        """Stored notetypes plus the built-in ones that are not stored yet."""
        out = dict(self.store.notetypes)
        for imp in BUILTIN_NOTETYPES:
            built = builtin_notetype(imp)
            out.setdefault(built.id_key, built)
        return out

    def _notetype_for_add(self, notetype_id: object) -> Notetype:
        if not isinstance(notetype_id, str) or notetype_id not in self._known_notetypes():
            raise NoteValidationError("E_UNKNOWN_NOTETYPE", "There is no such notetype.")
        if notetype_id not in self.store.notetypes:
            imp = next(i for i in BUILTIN_NOTETYPES if builtin_notetype(i).id_key == notetype_id)
            self.store.ensure_notetype(imp)
        return self.store.notetypes[notetype_id]

    def _deck_for_write(self, deck_id: object) -> DeckInfo:
        store: DeckStore = self.store
        if isinstance(deck_id, str) and deck_id in store.decks:
            return store.decks[deck_id]
        if deck_id == ids.derived_base32_id("deck", DEFAULT_DECK_NAME):
            return store.ensure_deck((DEFAULT_DECK_NAME,))
        raise NoteValidationError("E_UNKNOWN_DECK", "There is no such deck.")

    def create_deck(self, name: Any) -> dict[str, Any]:
        """Create an empty deck (``A::B`` also creates ``A``). An existing name is not an error.

        The name is matched ignoring case, so ``a::b`` next to a deck ``A`` does not make a
        second ``a``. Returns ``{"deck_id", "name", "created"}``.
        """
        if not isinstance(name, str) or len(name) > DECK_NAME_MAX_CHARS or _CTRL.search(name):
            raise NoteValidationError("E_DECK_NAME", "The deck name is not valid.")
        path = tuple(p.strip() for p in name.split(DECK_SEP))
        if not all(path):
            raise NoteValidationError("E_DECK_NAME", "The name must not have an empty part.")
        store: DeckStore = self.store
        path = store.match_case(deck_path_of(path))
        existing = store.find_deck(path, fold=True)
        try:
            deck = existing or store.ensure_deck(path)
        except DeckStoreError as exc:
            raise NoteValidationError("E_DECK_NAME", f"The deck cannot be made: {exc}") from exc
        if existing is None:
            self._after_edit()
        return {"deck_id": deck.deck_id, "name": deck.name, "created": existing is None}

    def _tag_register(self, nid: str | None = None) -> dict[str, dict[str, bool]]:
        sql = 'SELECT note, name, "on" FROM tags'
        args: tuple[str, ...] = ()
        if nid is not None:
            sql, args = sql + " WHERE note = ?", (nid,)
        reg: dict[str, dict[str, bool]] = defaultdict(dict)
        for note, name, on in self._conn.execute(sql, args):
            reg[note][name] = bool(on)
        return reg

    def _tag_register_of(self, note_ids: Sequence[str]) -> dict[str, dict[str, bool]]:
        reg: dict[str, dict[str, bool]] = defaultdict(dict)
        for at in range(0, len(note_ids), _SQL_CHUNK):
            part = list(note_ids[at : at + _SQL_CHUNK])
            marks = ",".join("?" * len(part))
            sql = f'SELECT note, name, "on" FROM tags WHERE note IN ({marks})'
            for note, name, on in self._conn.execute(sql, part):
                reg[note][name] = bool(on)
        return reg

    @staticmethod
    def _effective_tags(entry: NoteEntry, register: Mapping[str, bool]) -> list[str]:
        tags = set(entry.note.tags)
        for name, on in register.items():
            (tags.add if on else tags.discard)(name)
        return sorted(tags)

    def _after_edit(self) -> None:
        self._flush_meta()
        self._refresh_universe()
        self._sync_cache()

    # ----- view -----------------------------------------------------------------------

    def _cards_by_note(self) -> dict[str, list[CardInfo]]:
        # Built once per card universe. ``_refresh_universe`` replaces ``self._cards`` with a
        # new dict after every change, so the identity of that dict is the cache key.
        cached = getattr(self, "_by_note_cache", None)
        if cached is not None and cached[0] is self._cards:
            return cached[1]
        out: dict[str, list[CardInfo]] = defaultdict(list)
        for info in self._cards.values():
            out[info.note_id].append(info)
        for infos in out.values():
            infos.sort(key=lambda c: c.ord)
        self._by_note_cache = (self._cards, out)
        return out

    def _page_view(self, note_ids: Sequence[str]) -> _PageView:
        """The states of the cards of ``note_ids``, read for these cards only.

        It gives the same card states as ``_snapshot`` does for them, without folding the
        whole collection on every page request.
        """
        by_note = self._cards_by_note()
        now_epoch = int(self._now())
        offset = self._offset_minutes(now_epoch)
        today = daycount.learner_today(
            now_epoch, self._sched_cfg(self._cfg_values(), offset, None)
        ).isoformat()
        keys = [
            i.card_key
            for nid in note_ids
            for i in by_note.get(nid, ())
            if i.card_key not in self._broken
        ]
        rows: dict[str, tuple[Any, ...]] = {}
        for at in range(0, len(keys), _SQL_CHUNK):
            part = keys[at : at + _SQL_CHUNK]
            marks = ",".join("?" * len(part))
            for key, *rest in self._conn.execute(
                "SELECT card_key, sched, susp, bury_day, flag, reps, lapses FROM cards"
                f" WHERE card_key IN ({marks})",
                part,
            ):
                rows[key] = tuple(rest)
        cards: dict[str, QueueCard] = {}
        flags: dict[str, int] = {}
        for key in keys:
            info = self._cards[key]
            sched, susp, bury_day, flag, reps, lapses = rows.get(
                key, (None, None, None, None, 0, 0)
            )
            if sched:
                state = CardState.from_after(json.loads(sched), reps=reps, lapses=lapses)
            else:
                pos = self.store.notes[info.note_id].note.pos
                state = replace(CardState.new_card(pos), reps=reps, lapses=lapses)
            cards[key] = QueueCard(
                card_key=key,
                note_id=info.note_id,
                deck_id=info.deck_id,
                state=state,
                ord=info.ord,
                suspended=bool(susp),
                buried=bury_day == today,
            )
            flags[key] = flag or 0
        return _PageView(now_epoch, cards, flags)

    def _note_json(
        self,
        entry: NoteEntry,
        snap: _PageView,
        infos: Sequence[CardInfo],
        register: Mapping[str, bool],
        offset: int,
    ) -> dict[str, Any]:
        store: DeckStore = self.store
        rnote, nt = store.render_note(entry)
        cards = []
        for info in infos:
            qcard = snap.cards.get(info.card_key)
            cards.append(
                card_json(
                    info.card_key,
                    info.ord,
                    template_name(nt, info.ord),
                    qcard.state if qcard else None,
                    suspended=bool(qcard and qcard.suspended),
                    buried=bool(qcard and qcard.buried),
                    flag=snap.flags.get(info.card_key, 0),
                    offset_min=offset,
                )
            )
        return {
            "note_id": entry.note.note_id,
            "deck_id": entry.deck_id,
            "deck_name": store.decks[entry.deck_id].name,
            "notetype_id": nt.id_key,
            "notetype_name": nt.name,
            "notetype_kind": nt.kind,
            "fields": {f.name: rnote.fields.get(f.name, "") for f in nt.fields},
            "tags": self._effective_tags(entry, register),
            "cards": cards,
            "sort_field": sort_field_text(nt, rnote.fields),
            "created": utc_text(self._created_epoch(entry)),
        }

    def get_note(self, note_id: str) -> dict[str, Any]:
        entry = self._entry(note_id)
        snap = self._page_view([note_id])
        infos = self._cards_by_note().get(note_id, [])
        offset = self._offset_minutes(snap.now_epoch)
        return self._note_json(
            entry, snap, infos, self._tag_register(note_id).get(note_id, {}), offset
        )

    def notetypes(self) -> list[dict[str, Any]]:
        # A built-in that is not stored yet is hidden when a stored notetype has its name
        # (an imported "Basic"), so the add dialog does not list two of the same name.
        # The built-in id still works for adding.
        stored_names = {nt.name for nt in self.store.notetypes.values()}
        shown = [
            nt
            for nt in self._known_notetypes().values()
            if nt.id_key in self.store.notetypes or nt.name not in stored_names
        ]
        return [notetype_json(nt) for nt in sorted(shown, key=lambda n: (n.name, n.id_key))]

    def list_notes(
        self,
        q: str = "",
        deck: str | None = None,
        sort: str = "created",
        direction: str = "asc",
        limit: int = LIST_LIMIT_DEFAULT,
        offset: int = 0,
    ) -> dict[str, Any]:
        check_listing_args(sort, direction, limit, offset)
        store: DeckStore = self.store
        if deck is not None and deck not in store.decks:
            raise NotFoundError("There is no such deck.")
        # The search engine filters and sorts. A bad expression raises SearchError, which
        # the web layer answers as 422 E_SEARCH.
        from sunreeview.web.search_api import engine_for, search_notes

        engine = getattr(self, "_search_engine", None)
        if engine is None:
            engine = self._search_engine = engine_for(cast("LocalBackend", self))
        found = search_notes(
            engine, q, deck=deck, sort=sort, direction=direction, limit=limit, offset=offset
        )
        total, page = found.total, found.note_ids
        # Only the cards and tags of this page are read, so a page costs the same at 30k
        # notes as at 300 (after the search).
        snap = self._page_view(page)
        by_note = self._cards_by_note()
        offset_min = self._offset_minutes(snap.now_epoch)
        register = self._tag_register_of(page)
        items = [
            self._note_json(
                store.notes[nid],
                snap,
                by_note.get(nid, []),
                register.get(nid, {}),
                offset_min,
            )  # fmt: skip
            for nid in page
        ]
        return {"total": total, "items": items}

    def preview(self, note_id: str, card: int = 0) -> dict[str, str]:
        entry = self._entry(note_id)
        store: DeckStore = self.store
        if not any(c.note_id == note_id and c.ord == card for c in self._cards.values()):
            raise NotFoundError("There is no such card.")
        rnote, nt = store.render_note(entry)
        try:
            rendered = render_card(rnote, nt, card, deck_name=store.decks[entry.deck_id].name)
        except RenderError as exc:
            raise NoteValidationError("E_RENDER", f"the card cannot be shown: {exc}") from exc
        return {
            "question_html": rendered.question_html,
            "answer_html": rendered.answer_html,
            "css": rendered.css,
        }

    # ----- writes ---------------------------------------------------------------------

    def _first_field_duplicate(self, nt: Notetype, values: Mapping[str, str], skip: str) -> bool:
        store: DeckStore = self.store
        first = nt.fields[0]
        wanted = plain_text(values.get(first.name, "")).casefold()
        for nid, entry in store.notes.items():
            if nid == skip or entry.note.notetype != nt.id_key:
                continue
            if plain_text(entry.note.fields.get(first.field_id or "", "")).casefold() == wanted:
                return True
        return False

    def add_note(
        self, deck_id: str, notetype_id: str, fields: Any, tags: Any = None
    ) -> dict[str, Any]:
        store: DeckStore = self.store
        nt = self._notetype_for_add(notetype_id)
        deck = self._deck_for_write(deck_id)
        values = check_field_values(nt, fields, partial=False)
        clean = clean_tag_list([] if tags is None else tags)
        guid = ids.new_guid()
        nid, _salt = ids.allocate_note_id(guid, nt.id_key, store._index.records)
        check_cards(nid, values, nt)
        nt = store.notetypes[nt.id_key]
        by_name = {f.name: f.field_id for f in nt.fields}
        stored = {cast("str", by_name[name]): text for name, text in values.items()}
        try:
            note = cr.Note(nid, guid, nt.id_key, store._next_pos, stored, clean)
            data = note.dumps().encode("utf-8")
            rel = cr.note_relpath(deck.slug, nid)
            store._write_note_file(rel, data)
        except (cr.RepoFormatError, cr.RepoPathError, ids.IdError) as exc:
            raise NoteValidationError("E_NOTE", f"the note cannot be stored: {exc}") from exc
        warnings = ["duplicate_first_field"] if self._first_field_duplicate(nt, values, nid) else []
        entry = NoteEntry(cr.Note.loads(data), deck.deck_id, rel)
        store.notes[nid] = entry
        store._index.records[nid] = ids.NoteRecord(guid, nt.id_key)
        store._index.paths[nid] = rel
        store._next_pos += 1
        self._remember_created(entry, int(self._now()))
        self._after_edit()
        return self._with_warnings(self.get_note(nid), warnings)

    @staticmethod
    def _with_warnings(body: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
        if warnings:
            body["warnings"] = warnings
        return body

    def _prepare(
        self,
        entry: NoteEntry,
        fields: Any,
        tags: Any,
        deck_id: Any,
    ) -> _Prepared:
        store: DeckStore = self.store
        nt = store.notetypes[entry.note.notetype]
        current = {f.name: entry.note.fields.get(f.field_id or "", "") for f in nt.fields}
        if fields is not None:
            current.update(check_field_values(nt, fields, partial=True))
            check_field_values(nt, current, partial=False)  # the note total stays bounded
        if fields is not None:
            check_cards(entry.note.note_id, current, nt)
        clean = entry.note.tags if tags is None else clean_tag_list(tags)
        deck = store.decks[entry.deck_id] if deck_id is None else self._deck_for_write(deck_id)
        by_name = {f.name: f.field_id for f in nt.fields}
        stored = {cast("str", by_name[name]): text for name, text in current.items()}
        try:
            note = cr.Note(
                entry.note.note_id, entry.note.anki_guid, nt.id_key, entry.note.pos, stored, clean
            )
            note.dumps()
        except cr.RepoFormatError as exc:
            raise NoteValidationError("E_NOTE", f"the note cannot be stored: {exc}") from exc
        return _Prepared(entry, note, deck)

    def _store(self, prep: _Prepared) -> None:
        """Write the note file in place, then rename it into the new deck folder if it moved."""
        store: DeckStore = self.store
        entry, nid = prep.entry, prep.entry.note.note_id
        self._remember_created(entry)
        data = prep.note.dumps().encode("utf-8")
        store._write_note_file(entry.rel, data)
        if prep.deck.deck_id != entry.deck_id:
            new_rel = cr.note_relpath(prep.deck.slug, nid)
            cr.check_relpath(new_rel)
            target = store.repo.root / new_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            replace_file(store.repo.root / entry.rel, target)
            entry.rel, entry.deck_id = new_rel, prep.deck.deck_id
            store._index.paths[nid] = new_rel
        entry.note = cr.Note.loads(data)

    def _settle_tag_register(self, nid: str, wanted: set[str]) -> None:
        for name, on in self._tag_register(nid).get(nid, {}).items():
            if on != (name in wanted):
                self._override("tag", nid, ev.TagVal(n=name, on=name in wanted))

    def update_note(
        self,
        note_id: str,
        *,
        fields: Any = None,
        tags: Any = None,
        deck_id: Any = None,
    ) -> dict[str, Any]:
        entry = self._entry(note_id)
        prep = self._prepare(entry, fields, tags, deck_id)
        nt = self.store.notetypes[entry.note.notetype]
        self._store(prep)
        if tags is not None:
            self._settle_tag_register(note_id, set(prep.note.tags))
        self._after_edit()
        values = {f.name: entry.note.fields.get(f.field_id or "", "") for f in nt.fields}
        dup = fields is not None and self._first_field_duplicate(nt, values, note_id)
        return self._with_warnings(self.get_note(note_id), ["duplicate_first_field"] if dup else [])

    def _trash(self, entry: NoteEntry) -> None:
        store: DeckStore = self.store
        nid = entry.note.note_id
        trash = self._local_root() / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        stamp = int(self._now() * 1000)
        target = trash / f"{nid}-{stamp}.json"
        source = store.repo.root / entry.rel
        try:
            replace_file(source, target)
        except OSError:
            shutil.move(str(source), str(target))
        store.notes.pop(nid, None)
        store._index.records.pop(nid, None)
        store._index.paths.pop(nid, None)

    def delete_note(self, note_id: str) -> None:
        self._trash(self._entry(note_id))
        self._after_edit()

    def bulk(self, note_ids: Any, op: Any, value: Any = None) -> int:
        wanted, op = check_bulk_args(note_ids, op, value)
        entries = [e for nid in wanted if (e := self.store.notes.get(nid)) is not None]
        changed = 0
        if op in ("add_tag", "remove_tag"):
            tag = clean_one_tag(value)
            for entry in entries:
                have = set(entry.note.tags)
                new = have | {tag} if op == "add_tag" else have - {tag}
                if new == have and not self._register_disagrees(entry, tag, op == "add_tag"):
                    continue
                prep = self._prepare(entry, None, sorted(new), None)
                self._store(prep)
                self._settle_tag_register(entry.note.note_id, set(prep.note.tags))
                changed += 1
        elif op == "move":
            deck = self._deck_for_write(value)
            for entry in entries:
                if entry.deck_id != deck.deck_id:
                    self._store(self._prepare(entry, None, None, deck.deck_id))
                    changed += 1
        elif op in ("suspend", "unsuspend"):
            on = op == "suspend"
            snap = self._snapshot()
            by_note = self._cards_by_note()
            for entry in entries:
                touched = False
                for info in by_note.get(entry.note.note_id, ()):
                    qcard = snap.cards.get(info.card_key)
                    if qcard is not None and qcard.suspended != on:
                        self._override("susp", info.card_key, on)
                        touched = True
                changed += touched
        else:
            for entry in entries:
                self._trash(entry)
                changed += 1
        if changed:
            self._after_edit()
        return changed

    def _register_disagrees(self, entry: NoteEntry, tag: str, want_on: bool) -> bool:
        reg = self._tag_register(entry.note.note_id).get(entry.note.note_id, {})
        return tag in reg and reg[tag] != want_on
