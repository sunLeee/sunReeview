"""Note search against anki==26.11: the same notes and card states, the same note sets.

A small collection is built in Anki (Basic, reversed, Cloze; a deck tree; tags with a
hierarchy; suspended, buried and flagged cards; a few answers). The same data is handed to
``SearchEngine`` through a fake ``SearchSource`` and ``Collection.find_notes`` is the oracle.

``KNOWN_DIFFS`` lists the queries whose answers differ on purpose. Each entry says why. They are
asserted too (the two sides must differ), so a difference that disappears is noticed.
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

import pytest

pytest.importorskip("anki.collection")

from anki.collection import Collection  # noqa: E402
from anki.scheduler_pb2 import CardAnswer  # noqa: E402

from sunreeview.app.deckstore import CardInfo, DeckInfo, NoteEntry  # noqa: E402
from sunreeview.render.types import CardTemplate, Field, Notetype  # noqa: E402
from sunreeview.search import SearchEngine  # noqa: E402
from sunreeview.search.evaluator import Clock  # noqa: E402
from sunreeview.store import contentrepo as cr  # noqa: E402

pytestmark = pytest.mark.oracle

AGAIN, GOOD, EASY = CardAnswer.AGAIN, CardAnswer.GOOD, CardAnswer.EASY

# (deck, notetype, fields, tags)
NOTES: list[tuple[str, str, list[str], str]] = [
    ("Default", "Basic", ["big dog", "an animal that barks"], "animal::mammal pet"),
    ("Default", "Basic", ["cat", "an animal that purrs"], "animal pet"),
    ("Default", "Basic", ["bird", "can fly"], "animal::bird"),
    ("Default", "Basic", ["apple pie", "dessert"], "food"),
    ("Lang", "Basic", ["hello", "annyeong"], "greeting"),
    ("Lang::Korean", "Basic", ["water", "mul"], "food drink"),
    ("Lang::Korean", "Basic", ["rice", "bap"], "food"),
    ("Lang::Korean::Verbs", "Basic", ["to eat", "meokda"], "verb"),
    ("Lang::Korean::Verbs", "Basic", ["to drink", "masida"], "verb drink"),
    ("Lang::Japanese", "Basic", ["dog", "inu"], "animal"),
    ("Lang::Japanese", "Basic", ["cafe", "kissaten"], ""),
    ("Lang::Japanese", "Basic", ["café", "kissaten with accent"], ""),
    ("Science", "Basic (and reversed card)", ["dogma", "a belief"], "leech"),
    ("Science", "Basic (and reversed card)", ["atom", "smallest unit"], "physics"),
    ("Science", "Cloze", ["{{c1::Seoul}} is in {{c2::Korea}}", "capital"], "geo"),
    ("Science", "Cloze", ["The {{c1::dog}} barks", ""], "geo animal"),
    ("Default", "Basic", ["ap<b>ple</b>", "html split word"], ""),
    ("Default", "Basic", ["empty back", ""], ""),
]

# (query, why the two sides differ or None). The order is the report order.
QUERIES: list[tuple[str, str | None]] = [
    ("dog", None),
    ('"big dog"', None),
    ("d*g", None),
    ("front:dog", None),
    ("back:*animal*", None),
    ("deck:Lang", None),
    ("deck:lang::korean", None),
    ("tag:animal", None),
    ("tag:none", None),
    ("is:new", None),
    ("is:due", None),
    ("is:review", None),
    ("is:suspended", None),
    ("flag:1", None),
    ("prop:ivl>=5", None),
    ("prop:due=0", None),
    ("rated:1", None),
    ("rated:1:1", None),
    ("-dog", None),
    ("-is:suspended -is:buried is:review", None),
    ("(dog or cat) -tag:food", None),
    ("added:1", None),
    ("card:2", None),
    ("note:cloze", None),
    ("re:^d.g", None),
    ('re:"(dog|cat)s?"', None),
    ("apple", None),
    ("nc:cafe", None),
    ("tag:*", None),
    # Known differences (the same list is in docs/spec/search-syntax.md).
    ("front:apple", "ours strips tags before it compares a whole field, Anki compares raw HTML"),
    ("re:(dog|cat)s?", "ours keeps balanced parentheses inside a word, Anki needs quotes"),
]
KNOWN_DIFFS = {q: why for q, why in QUERIES if why}


def _hex(i: int) -> str:
    return f"{i:08x}"


class FakeSource:
    """A ``SearchSource`` made from an Anki collection."""

    def __init__(self, col: Collection) -> None:
        self.col = col
        self.today_days = col.sched.today
        self.today = dt.date.today()
        self._notes: dict[str, NoteEntry] = {}
        self._types: dict[str, Notetype] = {}
        self._decks: dict[str, DeckInfo] = {}
        self._cards: dict[str, CardInfo] = {}
        self._rows: dict[str, tuple[Any, ...]] = {}
        self._created: dict[str, float] = {}
        self._card_of_id: dict[int, str] = {}
        self._rated: list[tuple[int, str, int]] = []
        self._load()

    def _load(self) -> None:
        col = self.col
        for model in col.models.all():
            fields = tuple(Field(f["name"], _hex(i)) for i, f in enumerate(model["flds"]))
            self._types[str(model["id"])] = Notetype(
                id_key=str(model["id"]),
                name=model["name"],
                kind="cloze" if model["type"] == 1 else "standard",
                fields=fields,
                templates=tuple(
                    CardTemplate(t["name"], t["qfmt"], t["afmt"], _hex(i))
                    for i, t in enumerate(model["tmpls"])
                ),
            )
        for item in col.decks.all_names_and_ids():
            path = tuple(item.name.split("::"))
            self._decks[str(item.id)] = DeckInfo(str(item.id), f"d{item.id}", path)
        for pos, nid in enumerate(sorted(col.find_notes(""))):
            note = col.get_note(nid)
            nt = self._types[str(note.mid)]
            values = {f.field_id: note.fields[i] for i, f in enumerate(nt.fields)}
            cards = note.cards()
            did = str(cards[0].did)
            cnote = cr.Note(f"n{nid}", note.guid, nt.id_key, pos, values, tuple(note.tags))
            self._notes[f"n{nid}"] = NoteEntry(cnote, did, f"decks/x/notes/{nid}.json")
            self._created[f"n{nid}"] = min(c.id for c in cards) / 1000
        for cid, nid, ord_, ty, qu, due, ivl, fac, reps, lapses, flags in col.db.all(
            "select id, nid, ord, type, queue, due, ivl, factor, reps, lapses, flags from cards"
        ):
            key = f"c{cid}"
            self._card_of_id[cid] = key
            did = self._notes[f"n{nid}"].deck_id
            self._cards[key] = CardInfo(key, f"n{nid}", did, ord_)
            susp = qu == -1
            buried = qu in (-2, -3)
            eq = qu if qu >= 0 else {0: 0, 1: 1, 2: 2, 3: 1}[ty]
            if ty == 0 and not (susp or buried or flags or reps):
                self._rows[key] = (None, 0, None, 0, reps, lapses)
                continue
            if eq in (2, 3):
                due = (self.today + dt.timedelta(days=due - self.today_days)).isoformat()
            sched = f'{{"ty":{ty},"qu":{eq},"due":{due!r},"ivl":{ivl},"fac":{fac},"left":0}}'
            sched = sched.replace("'", '"')
            bury_day = self.today.isoformat() if buried else None
            self._rows[key] = (sched, int(susp), bury_day, flags & 7, reps, lapses)
        for rid, cid, ease in col.db.all("select id, cid, ease from revlog"):
            if cid in self._card_of_id:
                self._rated.append((rid, self._card_of_id[cid], ease))

    def notes(self):
        return self._notes

    def notetypes(self):
        return self._types

    def decks(self):
        return self._decks

    def card_infos(self):
        return self._cards

    def card_rows(self):
        return self._rows

    def tag_overlay(self):
        return {}

    def rated_cards(self, since_ms: int, rating: int | None) -> set[str]:
        return {
            key for rid, key, ease in self._rated
            if rid >= since_ms and ease > 0 and (rating is None or ease == rating)
        }  # fmt: skip

    def clock(self) -> Clock:
        return Clock(int(time.time()), self.today, self.col.sched.day_cutoff)

    def created(self, note_id: str, entry: NoteEntry) -> float:
        return self._created[note_id]


def _answer_next(col: Collection, rating: int) -> int:
    queued = col.sched.get_queued_cards().cards[0]
    card = col.get_card(queued.card.id)
    card.start_timer()
    col.sched.answer_card(col.sched.build_answer(card=card, states=queued.states, rating=rating))
    return card.id


def _make_due_today(col: Collection, cid: int) -> None:
    card = col.get_card(cid)
    card.due = col.sched.today
    col.update_card(card)


def _make_due_now(col: Collection, cid: int) -> None:
    card = col.get_card(cid)
    card.due = int(time.time()) - 10
    col.update_card(card)


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory):
    col = Collection(str(tmp_path_factory.mktemp("anki") / "collection.anki2"))
    try:
        for deck, model, fields, tags in NOTES:
            nt = col.models.by_name(model)
            note = col.new_note(nt)
            for i, value in enumerate(fields):
                note.fields[i] = value
            note.tags = tags.split()
            col.add_note(note, col.decks.id(deck))
        # Answers: a review with a long interval, a lapse, a learning card, an Again.
        first = _answer_next(col, EASY)  # review
        _make_due_today(col, first)
        _answer_next(col, GOOD)  # first card again? it is queued first when due
        lapsed = _answer_next(col, EASY)
        _make_due_today(col, lapsed)
        _answer_next(col, AGAIN)  # relearning or learning
        _answer_next(col, AGAIN)
        _answer_next(col, GOOD)
        due_card = _answer_next(col, EASY)
        _make_due_today(col, due_card)
        cids = sorted(col.db.list("select id from cards"))
        fresh = [c for c in cids if col.get_card(c).type == 0]
        col.sched.suspend_cards([fresh[0], fresh[3]])
        col.sched.bury_cards([fresh[1]])
        col.set_user_flag_for_cards(1, [fresh[2], fresh[0]])
        col.set_user_flag_for_cards(3, [fresh[4]])
        # Make three never answered notes older: their cards were added three days ago.
        for nid in {col.get_card(c).nid for c in fresh[-3:]}:
            ids = col.db.list("select id from cards where nid = ?", nid)
            if not col.db.scalar(
                f"select count() from revlog where cid in ({','.join(map(str, ids))})"
            ):
                col.db.execute("update cards set id = id - ? where nid = ?", 3 * 86400 * 1000, nid)
        source = FakeSource(col)
        engine = SearchEngine(source)
        yield col, source, engine
    finally:
        col.close()


def _anki_set(col: Collection, source: FakeSource, query: str) -> set[str]:
    return {f"n{nid}" for nid in col.find_notes(query)}


def _ours(engine: SearchEngine, query: str) -> set[str]:
    return {h.note_id for h in engine.search(query)}


def test_the_collection_has_every_kind_of_card(world) -> None:
    col, _, _ = world
    assert col.find_cards("is:new") and col.find_cards("is:review") and col.find_cards("is:learn")
    assert col.find_cards("is:suspended") and col.find_cards("is:buried")
    assert col.find_cards("flag:1") and col.find_cards("rated:1")
    assert col.find_cards("added:1") and col.find_cards("-added:1")


@pytest.mark.parametrize(("query", "why"), QUERIES, ids=[q for q, _ in QUERIES])
def test_same_note_set_as_anki(world, query: str, why: str | None) -> None:
    col, source, engine = world
    anki, ours = _anki_set(col, source, query), _ours(engine, query)
    if why is None:
        assert anki == ours, f"{query}: anki {sorted(anki)} ours {sorted(ours)}"
    else:
        assert anki != ours, f"{query}: the known difference ({why}) is gone"
