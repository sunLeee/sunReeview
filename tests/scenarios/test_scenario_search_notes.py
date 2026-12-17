"""Scenario S1: search an imported deck, then study, edit and page through the result."""

from __future__ import annotations

from pathlib import Path

from _search_helpers import names, open_deck, title_of

from sunreeview.store import contentrepo as cr
from sunreeview.web.search_api import search_notes

WORDS = ["Book", "Friend", "Hello", "Rice", "Water"]


def test_words_fields_decks_and_tags_give_the_expected_notes(tmp_path: Path) -> None:
    backend, engine, _ = open_deck(tmp_path)

    assert names(backend, engine, "hello") == ["Hello", "hola"]  # a field text, any field
    assert names(backend, engine, '"to speak"') == ["hablar"]
    assert names(backend, engine, "front:h*") == ["Hello", "hablar", "hola"]
    assert names(backend, engine, "front:hello") == ["Hello"]
    assert names(backend, engine, "deck:spanish") == ["comer", "gracias", "hablar", "hola", "vivir"]
    assert names(backend, engine, "deck:Spanish::Verbs") == ["comer", "hablar", "vivir"]
    assert names(backend, engine, "deck:spanish -deck:spanish::verbs") == ["gracias", "hola"]
    assert names(backend, engine, "tag:words") == WORDS
    assert len(engine.search("tag:none")) == 6
    assert names(backend, engine, "note:cloze seoul") == ["{{c1::Seoul}} is in {{c2::Korea}}."]
    assert names(backend, engine, "card:2") == ["{{c1::Seoul}} is in {{c2::Korea}}."]
    assert names(backend, engine, "(water or rice) -tag:nothing") == ["Rice", "Water"]
    assert names(backend, engine, "re:^h.l") == ["Hello", "hola"]
    assert len(engine.search("")) == 11


def test_card_state_changes_show_in_the_next_search(tmp_path: Path) -> None:
    backend, engine, clock = open_deck(tmp_path)
    assert len(engine.search("is:new")) == 11
    assert names(backend, engine, "is:suspended or flag:2 or rated:1") == []

    state = backend.next_card()
    assert state.card is not None
    card_id = state.card.card_id
    backend.answer(card_id, 3, ms=1500, card_token=state.card.card_token)
    backend.suspend(card_id, scope="card")
    backend.set_flag(card_id, 2)
    backend.toggle_mark(card_id)
    title = title_of(backend, backend._cards[card_id].note_id)

    assert names(backend, engine, "is:suspended") == [title]
    assert names(backend, engine, "flag:2") == [title]
    assert names(backend, engine, "tag:marked") == [title]
    assert names(backend, engine, "rated:1") == [title]
    assert names(backend, engine, "prop:reps>=1") == [title]
    clock.advance(86_400 * 2)
    assert names(backend, engine, "rated:1") == []  # the answer is two days old now
    assert names(backend, engine, "rated:3") == [title]


def test_an_edited_note_is_found_by_its_new_text_and_pages_are_stable(tmp_path: Path) -> None:
    backend, engine, _ = open_deck(tmp_path)
    assert names(backend, engine, "annyeong") == ["Hello"]
    entry = next(e for e in backend.store.notes.values() if "annyeong" in e.note.fields.values())
    fields = {k: ("good day" if v == "annyeong" else v) for k, v in entry.note.fields.items()}
    old = entry.note
    entry.note = cr.Note(old.note_id, old.anki_guid, old.notetype, old.pos, fields, old.tags)
    assert names(backend, engine, "annyeong") == []
    assert names(backend, engine, '"good day"') == ["Hello"]
    assert entry.note.note_id == old.note_id  # the id did not change

    page = search_notes(
        engine, "deck:lang::korean", sort="field", direction="desc", limit=2, offset=1
    )
    assert page.total == 6 and len(page.note_ids) == 2
    everything = search_notes(engine, "", sort="field", limit=500).note_ids
    assert (
        page.note_ids
        == search_notes(
            engine, "deck:lang::korean", sort="field", direction="desc", limit=6
        ).note_ids[1:3]
    )
    shuffle = search_notes(engine, "", sort="random", limit=500, seed=7).note_ids
    assert shuffle == search_notes(engine, "", sort="random", limit=500, seed=7).note_ids
    assert sorted(shuffle) == sorted(everything) and shuffle != everything
    new_first = search_notes(engine, "", sort="due", limit=1).note_ids
    assert len(new_first) == 1
