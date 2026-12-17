"""An in-memory ``NotesBackend`` for ``sunreeview serve --demo``.

It holds sample notes next to the demo decks and follows the same rules as the real
backend (``app.notes``): the same checks, the same note shape and the same errors. Nothing is
written to disk. The cards are all new: the demo study queue has its own toy schedule.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from sunreeview import ids
from sunreeview.app import notes as nt_mod
from sunreeview.render.engine import render_card
from sunreeview.render.types import Note as RenderNote
from sunreeview.render.types import Notetype, RenderError
from sunreeview.web.backend import NotFoundError
from sunreeview.web.demo_backend import _BASIC_NOTES, _CLOZE_NOTES, DemoBackend, _new_note_id


@dataclass(slots=True)
class _DemoNote:
    note_id: str
    deck_id: str
    notetype_id: str
    values: dict[str, str]
    tags: tuple[str, ...]
    pos: int
    created: int
    guid: str = ""


@dataclass(slots=True)
class DemoNotes:
    """The notes of the demo collection."""

    demo: DemoBackend
    notetypes_by_id: dict[str, Notetype] = field(default_factory=dict)
    notes: dict[str, _DemoNote] = field(default_factory=dict)
    suspended: set[str] = field(default_factory=set)
    next_pos: int = 0

    def __post_init__(self) -> None:
        for imp in nt_mod.BUILTIN_NOTETYPES:
            built = nt_mod.builtin_notetype(imp)
            self.notetypes_by_id[built.id_key] = built
        by_name = {nt.name: nt for nt in self.notetypes_by_id.values()}
        decks = list(self.demo._decks.values())
        now = int(time.time())
        if len(decks) >= 1:
            for i, (en, ko, roman) in enumerate(_BASIC_NOTES):
                self._put(
                    _new_note_id(i + 1), decks[0].deck_id, by_name["Basic"], now,
                    {"Front": en, "Back": f"{ko}<br>{roman}"}, ("korean",),
                )  # fmt: skip
        if len(decks) >= 2:
            for i, text in enumerate(_CLOZE_NOTES):
                self._put(
                    _new_note_id(100 + i), decks[1].deck_id, by_name["Cloze"], now,
                    {"Text": text, "Back Extra": ""}, ("sample",),
                )  # fmt: skip

    def _put(
        self,
        nid: str,
        deck_id: str,
        nt: Notetype,
        created: int,
        values: dict[str, str],
        tags: tuple[str, ...],
    ) -> _DemoNote:
        note = _DemoNote(nid, deck_id, nt.id_key, values, tags, self.next_pos, created)
        self.notes[nid] = note
        self.next_pos += 1
        return note

    # ----- helpers --------------------------------------------------------------------

    def _note(self, note_id: str) -> _DemoNote:
        note = self.notes.get(note_id) if isinstance(note_id, str) else None
        if note is None:
            raise NotFoundError("There is no such note.")
        return note

    def _deck(self, deck_id: object) -> Any:
        deck = self.demo._decks.get(deck_id) if isinstance(deck_id, str) else None
        if deck is None:
            raise nt_mod.NoteValidationError("E_UNKNOWN_DECK", "There is no such deck.")
        return deck

    def _cards(self, note: _DemoNote) -> list[tuple[str, int]]:
        nt = self.notetypes_by_id[note.notetype_id]
        rnote = RenderNote(note.note_id, nt.id_key, note.values, note.tags)
        from sunreeview.app.deckstore import DeckStore

        return DeckStore._card_keys(note.note_id, rnote, nt)

    def _json(self, note: _DemoNote) -> dict[str, Any]:
        nt = self.notetypes_by_id[note.notetype_id]
        cards = [
            nt_mod.card_json(
                key,
                ord_,
                nt_mod.template_name(nt, ord_),
                None,
                suspended=key in self.suspended,
                buried=False,
                flag=0,
                offset_min=0,
            )  # fmt: skip
            for key, ord_ in self._cards(note)
        ]
        return {
            "note_id": note.note_id,
            "deck_id": note.deck_id,
            "deck_name": self.demo._decks[note.deck_id].name,
            "notetype_id": nt.id_key,
            "notetype_name": nt.name,
            "fields": {f.name: note.values.get(f.name, "") for f in nt.fields},
            "tags": sorted(note.tags),
            "cards": cards,
            "sort_field": nt_mod.sort_field_text(nt, note.values),
            "created": nt_mod.utc_text(note.created),
        }

    # ----- NotesBackend ---------------------------------------------------------------

    def notetypes(self) -> list[dict[str, Any]]:
        return [nt_mod.notetype_json(nt) for nt in self.notetypes_by_id.values()]

    def get_note(self, note_id: str) -> dict[str, Any]:
        return self._json(self._note(note_id))

    def list_notes(
        self,
        q: str = "",
        deck: str | None = None,
        sort: str = "created",
        direction: str = "asc",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        nt_mod.check_listing_args(sort, direction, limit, offset)
        if deck is not None and deck not in self.demo._decks:
            raise NotFoundError("There is no such deck.")
        match = nt_mod.plain_matcher(q) if q.strip() else None
        rows = []
        for note in self.notes.values():
            if deck is not None and note.deck_id != deck:
                continue
            nt = self.notetypes_by_id[note.notetype_id]
            if match is not None and not match([note.values.get(f.name, "") for f in nt.fields]):
                continue
            rows.append(
                {
                    "_note": note.note_id,
                    "_sort": {
                        "pos": note.pos,
                        "created": note.pos,
                        "field": nt_mod.sort_field_text(nt, note.values).casefold(),
                        "due": None,
                        "ivl": None,
                    },
                }
            )
        total, page = nt_mod.apply_listing(
            rows, sort=sort, direction=direction, limit=limit, offset=offset
        )
        return {"total": total, "items": [self._json(self.notes[r["_note"]]) for r in page]}

    def add_note(
        self, deck_id: str, notetype_id: str, fields: Any, tags: Any = None
    ) -> dict[str, Any]:
        nt = self.notetypes_by_id.get(notetype_id) if isinstance(notetype_id, str) else None
        if nt is None:
            raise nt_mod.NoteValidationError("E_UNKNOWN_NOTETYPE", "There is no such notetype.")
        deck = self._deck(deck_id)
        values = nt_mod.check_field_values(nt, fields, partial=False)
        clean = nt_mod.clean_tag_list([] if tags is None else tags)
        nid = ids.note_id(ids.new_guid())
        nt_mod.check_cards(nid, values, nt)
        dup = self._duplicate(nt, values, nid)
        note = self._put(nid, deck.deck_id, nt, int(time.time()), values, clean)
        return self._warn(self._json(note), dup)

    def _duplicate(self, nt: Notetype, values: dict[str, str], skip: str) -> bool:
        first = nt.fields[0].name
        want = nt_mod.plain_text(values.get(first, "")).casefold()
        return any(
            n.note_id != skip
            and n.notetype_id == nt.id_key
            and nt_mod.plain_text(n.values.get(first, "")).casefold() == want
            for n in self.notes.values()
        )

    @staticmethod
    def _warn(body: dict[str, Any], dup: bool) -> dict[str, Any]:
        if dup:
            body["warnings"] = ["duplicate_first_field"]
        return body

    def update_note(
        self, note_id: str, *, fields: Any = None, tags: Any = None, deck_id: Any = None
    ) -> dict[str, Any]:
        note = self._note(note_id)
        nt = self.notetypes_by_id[note.notetype_id]
        values = dict(note.values)
        if fields is not None:
            values.update(nt_mod.check_field_values(nt, fields, partial=True))
            nt_mod.check_field_values(nt, values, partial=False)
            nt_mod.check_cards(note_id, values, nt)
        clean = note.tags if tags is None else nt_mod.clean_tag_list(tags)
        deck = self._deck(deck_id) if deck_id is not None else None
        note.values, note.tags = values, clean
        if deck is not None:
            note.deck_id = deck.deck_id
        dup = fields is not None and self._duplicate(nt, values, note_id)
        return self._warn(self._json(note), dup)

    def delete_note(self, note_id: str) -> None:
        self.notes.pop(self._note(note_id).note_id)

    def bulk(self, note_ids: Any, op: Any, value: Any = None) -> int:
        wanted, op = nt_mod.check_bulk_args(note_ids, op, value)
        found = [self.notes[n] for n in wanted if n in self.notes]
        changed = 0
        if op in ("add_tag", "remove_tag"):
            tag = nt_mod.clean_one_tag(value)
            for note in found:
                new = set(note.tags) | {tag} if op == "add_tag" else set(note.tags) - {tag}
                if new != set(note.tags):
                    note.tags = tuple(sorted(new))
                    changed += 1
        elif op == "move":
            deck = self._deck(value)
            for note in found:
                if note.deck_id != deck.deck_id:
                    note.deck_id = deck.deck_id
                    changed += 1
        elif op in ("suspend", "unsuspend"):
            for note in found:
                keys = [k for k, _ in self._cards(note)]
                before = {k for k in keys if k in self.suspended}
                if op == "suspend":
                    self.suspended.update(keys)
                else:
                    self.suspended.difference_update(keys)
                after = {k for k in keys if k in self.suspended}
                changed += before != after
        else:
            for note in found:
                del self.notes[note.note_id]
                changed += 1
        return changed

    def preview(self, note_id: str, card: int = 0) -> dict[str, str]:
        note = self._note(note_id)
        if card not in {o for _, o in self._cards(note)}:
            raise NotFoundError("There is no such card.")
        nt = self.notetypes_by_id[note.notetype_id]
        rnote = RenderNote(note.note_id, nt.id_key, note.values, note.tags)
        try:
            out = render_card(rnote, nt, card, deck_name=self.demo._decks[note.deck_id].name)
        except RenderError as exc:
            raise nt_mod.NoteValidationError(
                "E_RENDER", f"the card cannot be shown: {exc}"
            ) from exc
        return {
            "question_html": out.question_html,
            "answer_html": out.answer_html,
            "css": out.css,
        }


def demo_notes_for(backend: DemoBackend) -> DemoNotes:
    """The notes of a demo backend, made once per backend."""
    notes = backend.__dict__.get("_demo_notes")
    if notes is None:
        notes = DemoNotes(backend)
        backend.__dict__["_demo_notes"] = notes
    return notes
