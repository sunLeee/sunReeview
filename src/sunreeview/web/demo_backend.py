"""An in-memory ``StudyBackend`` for ``sunreeview serve --demo``.

It holds two sample decks (a basic note type and a cloze) and a toy schedule, so the whole
study screen can be clicked through before the real collection exists. Nothing is read from or
written to disk, except that ``import_file`` can read a small CSV/TSV/text file into a new
deck, so the import dialog is also visible end to end.

The schedule is NOT the SM-2 or FSRS schedule. A card answered Again comes back after a few
cards; Hard, Good and Easy finish the card for this run and only the interval labels differ.
"""

from __future__ import annotations

import base64
import csv
import datetime as dt
import html
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview.ids import card_key, new_base32_id
from sunreeview.sched.types import Rating
from sunreeview.web.backend import (
    MS_MAX,
    AnswerOutcome,
    BadRequestError,
    DeckSummary,
    ImportFailedError,
    ImportNoticeInfo,
    ImportOutcome,
    NotFoundError,
    QueueCounts,
    StaleCardError,
    StudyCard,
    StudyState,
)
from sunreeview.web.deck_api import ConflictError

DEMO_DEVICE = "d-demoaaaaaaaa"
IMPORT_MAX_BYTES = 5 * 1024 * 1024
IMPORT_MAX_ROWS = 5000
IMPORT_MAX_FIELD = 100_000
_CLOZE_NUMBER = re.compile(r"\{\{c(\d+)::")

DEMO_CSS = (
    ".card{font-size:24px}"
    ".word{font-size:34px;font-weight:600}"
    ".hint{font-size:16px;opacity:.7}"
    "hr#answer{border:0;border-top:1px solid rgba(128,128,128,.4);margin:18px 0}"
)

_BASIC_NOTES = [
    ("Hello", "안녕하세요", "annyeonghaseyo"),
    ("Thank you", "감사합니다", "gamsahamnida"),
    ("Water", "물", "mul"),
    ("Rice", "밥", "bap"),
    ("Book", "책", "chaek"),
    ("Friend", "친구", "chingu"),
    ("Teacher", "선생님", "seonsaengnim"),
    ("Today", "오늘", "oneul"),
]
_CLOZE_NOTES = [
    "The capital of {{c1::France}} is {{c2::Paris}}.",
    "Water boils at {{c1::100}} degrees Celsius at sea level.",
    "The {{c1::mitochondria}} is the powerhouse of the cell.",
    "{{c1::Seoul}} is the capital of South Korea.",
    "A {{c1::spaced repetition}} schedule shows a card again just before you forget it.",
]


@dataclass(slots=True)
class _Card:
    card_id: str
    deck_id: str
    question: str
    answer: str
    kind: str  # new, learn, review
    ivl_days: int = 0
    reps: int = 0
    done: bool = False


@dataclass(slots=True)
class _Deck:
    deck_id: str
    name: str


@dataclass(slots=True)
class _TrashItem:
    trash_id: str
    name: str
    deleted_at: str
    decks: list[_Deck]
    cards: list[_Card]


def _cloze_html(text: str, active: int, *, reveal: bool) -> str:
    """Render ``{{cN::answer}}`` the way a cloze card looks. Only for the demo notes."""
    out: list[str] = []
    rest = html.escape(text, quote=False)
    while True:
        start = rest.find("{{c")
        if start < 0:
            out.append(rest)
            break
        out.append(rest[:start])
        end = rest.find("}}", start)
        head, _, body = rest[start + 3 : end].partition("::")
        if int(head) == active:
            out.append(f'<span class="cloze">{body if reveal else "[...]"}</span>')
        else:
            out.append(body)
        rest = rest[end + 2 :]
    return "".join(out)


def _day_label(days: int) -> str:
    if days < 30:
        return f"{days}d"
    if days < 365:
        return f"{days / 30:.1f}mo".replace(".0mo", "mo")
    return f"{days / 365:.1f}y".replace(".0y", "y")


def _new_note_id(seed: int) -> str:
    """A valid 16 character note id that is the same on every run (10 bytes -> 16 chars)."""
    return base64.b32encode(seed.to_bytes(10, "big")).decode("ascii").lower()


class DemoBackend:
    """Two sample decks and a toy schedule, all in memory."""

    def __init__(self) -> None:
        self._decks: dict[str, _Deck] = {}
        self._cards: dict[str, _Card] = {}
        self._order: list[str] = []  # the queue: card ids still to answer in this run
        self._event_seq = 0
        self._trash: dict[str, _TrashItem] = {}
        self._build_samples()

    # ----- samples --------------------------------------------------------------------

    def _build_samples(self) -> None:
        basic = self._add_deck("Korean basics")
        for index, (english, korean, roman) in enumerate(_BASIC_NOTES):
            nid = _new_note_id(index + 1)
            question = f'<div class="word">{html.escape(english)}</div>'
            answer = (
                f'{question}<hr id="answer"><div class="word">{html.escape(korean)}</div>'
                f'<div class="hint">{html.escape(roman)}</div>'
            )
            kind, ivl = ("review", 3 + index) if index < 3 else ("new", 0)
            self._add_card(
                card_key(nid, template_id="0000000a"), basic, question, answer, kind, ivl
            )
        cloze = self._add_deck("Cloze sample")
        for index, text in enumerate(_CLOZE_NOTES):
            nid = _new_note_id(100 + index)
            for number in sorted({int(n) for n in _CLOZE_NUMBER.findall(text)}):
                self._add_card(
                    card_key(nid, cloze=number),
                    cloze,
                    f"<div>{_cloze_html(text, number, reveal=False)}</div>",
                    f"<div>{_cloze_html(text, number, reveal=True)}</div>",
                    "review" if index == 0 else "new",
                    5 if index == 0 else 0,
                )

    def _add_deck(self, name: str) -> str:
        deck_id = new_base32_id()
        self._decks[deck_id] = _Deck(deck_id, name)
        return deck_id

    def _add_card(
        self, card_id: str, deck_id: str, question: str, answer: str, kind: str, ivl: int
    ) -> None:
        if card_id in self._cards:
            return
        self._cards[card_id] = _Card(card_id, deck_id, question, answer, kind, ivl)
        self._order.append(card_id)

    # ----- queue ----------------------------------------------------------------------

    def _pending(self, deck_id: str | None) -> list[_Card]:
        cards = [self._cards[c] for c in self._order]
        return [c for c in cards if deck_id is None or c.deck_id == deck_id]

    def _counts(self, deck_id: str | None) -> QueueCounts:
        pending = self._pending(deck_id)
        return QueueCounts(
            new=sum(c.kind == "new" for c in pending),
            learn=sum(c.kind == "learn" for c in pending),
            review=sum(c.kind == "review" for c in pending),
        )

    def _require_deck(self, deck_id: str | None) -> None:
        if deck_id is not None and deck_id not in self._decks:
            raise NotFoundError("There is no such deck.")

    def _labels(self, card: _Card) -> dict[Rating, str]:
        if card.kind == "review":
            ivl = max(card.ivl_days, 1)
            return {
                Rating.AGAIN: "10m",
                Rating.HARD: _day_label(max(1, round(ivl * 1.2))),
                Rating.GOOD: _day_label(max(2, round(ivl * 2.5))),
                Rating.EASY: _day_label(max(3, round(ivl * 3.5))),
            }
        if card.kind == "learn":
            return {
                Rating.AGAIN: "1m",
                Rating.HARD: "6m",
                Rating.GOOD: "1d",
                Rating.EASY: "4d",
            }
        return {Rating.AGAIN: "1m", Rating.HARD: "6m", Rating.GOOD: "10m", Rating.EASY: "4d"}

    def _state(self, deck_id: str | None) -> StudyState:
        pending = self._pending(deck_id)
        counts = self._counts(deck_id)
        # Cards answered Again wait until the others are done.
        ready = [c for c in pending if c.kind != "learn"] or pending
        if not ready:
            return StudyState(card=None, counts=counts, next_due_label=self._next_label(deck_id))
        card = ready[0]
        deck = self._decks[card.deck_id]
        return StudyState(
            card=StudyCard(
                card_id=card.card_id,
                deck_id=card.deck_id,
                deck_name=deck.name,
                queue=card.kind,
                question_html=card.question,
                answer_html=card.answer,
                css=DEMO_CSS,
                intervals=self._labels(card),
                card_token=f"{card.card_id}.{card.reps}",
            ),
            counts=counts,
            next_due_label=None,
        )

    def _next_label(self, deck_id: str | None) -> str | None:
        """When the next card of a finished deck would come back (toy rule: soonest interval)."""
        done = [c.ivl_days for c in self._cards.values() if c.done and deck_id in (None, c.deck_id)]
        return _day_label(min(done)) if done else None

    # ----- StudyBackend ---------------------------------------------------------------

    def list_decks(self) -> list[DeckSummary]:
        result = []
        for deck in self._decks.values():
            counts = self._counts(deck.deck_id)
            total = sum(c.deck_id == deck.deck_id for c in self._cards.values())
            result.append(
                DeckSummary(
                    deck_id=deck.deck_id,
                    name=deck.name,
                    path=tuple(deck.name.split("::")),
                    counts=counts,
                    total_cards=total,
                    next_due_label=None
                    if counts.new + counts.learn + counts.review
                    else self._next_label(deck.deck_id),
                )
            )
        return result

    def next_card(self, deck_id: str | None = None) -> StudyState:
        self._require_deck(deck_id)
        return self._state(deck_id)

    def answer(self, card_id: str, rating: Rating, *, ms: int, card_token: str) -> AnswerOutcome:
        if not 0 <= ms <= MS_MAX:
            raise BadRequestError("ms is out of range.")
        card = self._cards.get(card_id)
        if card is None:
            raise NotFoundError("There is no such card.")
        if card.done or card_token != f"{card.card_id}.{card.reps}":
            raise StaleCardError("The card changed. Reload it.")
        label = self._labels(card)[Rating(rating)]
        card.reps += 1
        self._order.remove(card_id)
        if rating == Rating.AGAIN:
            card.kind = "learn"
            self._order.append(card_id)
        else:
            card.done = True
            card.kind = "review"
            factor = {Rating.HARD: 1, Rating.GOOD: 3, Rating.EASY: 6}[Rating(rating)]
            card.ivl_days = factor * max(card.ivl_days, 1)
        self._event_seq += 1
        return AnswerOutcome(
            card_id=card_id,
            rating=Rating(rating),
            next_due_label=label,
            event_id=f"{DEMO_DEVICE}:{self._event_seq}",
            next=self._state(card.deck_id),
        )

    def import_file(self, path: Path) -> ImportOutcome:
        """Read a small CSV/TSV/text file as a basic deck (first column front, second back)."""
        if path.is_dir():
            raise ImportFailedError(
                "The demo cannot read folders.", detail={"code": "E_FORMAT", "source_ref": None}
            )
        suffix = path.suffix.lower()
        if suffix not in {".csv", ".tsv", ".txt"}:
            raise ImportFailedError(
                "The demo reads only .csv, .tsv and .txt files.",
                detail={"code": "E_FORMAT", "source_ref": path.name},
            )
        if path.stat().st_size > IMPORT_MAX_BYTES:
            raise ImportFailedError(
                "The file is too large for the demo.",
                detail={"code": "E_LIMIT", "source_ref": path.name},
            )
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ImportFailedError(
                "The file is not valid UTF-8.",
                detail={"code": "E_ENCODING", "source_ref": path.name},
            ) from exc
        first = text.split("\n", 1)[0]
        delimiter = "\t" if suffix == ".tsv" or "\t" in first else ","
        csv.field_size_limit(IMPORT_MAX_FIELD)
        deck_id = self._add_deck(path.stem[:80] or "Imported")
        added = skipped = 0
        warnings: list[ImportNoticeInfo] = []
        try:
            rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
        except csv.Error as exc:
            raise ImportFailedError(
                "The file is not a valid table.",
                detail={"code": "E_PARSE", "source_ref": path.name},
            ) from exc
        for number, row in enumerate(rows[:IMPORT_MAX_ROWS], start=1):
            if row and row[0].startswith("#"):
                continue  # Anki text files keep directives in comment lines
            if len(row) < 2 or not row[0].strip() or not row[1].strip():
                skipped += 1
                warnings.append(
                    ImportNoticeInfo(
                        code="W_ROW_SKIPPED",
                        message="A row needs two filled columns (front and back).",
                        source_ref=f"line {number}",
                    )
                )
                continue
            question = f'<div class="word">{html.escape(row[0].strip())}</div>'
            answer = f'{question}<hr id="answer"><div>{html.escape(row[1].strip())}</div>'
            nid = _new_note_id(1000 + len(self._cards))
            self._add_card(
                card_key(nid, template_id="0000000a"), deck_id, question, answer, "new", 0
            )
            added += 1
        if len(rows) > IMPORT_MAX_ROWS:
            warnings.append(
                ImportNoticeInfo(
                    code="W_ROW_LIMIT",
                    message=f"Only the first {IMPORT_MAX_ROWS} rows were read.",
                )
            )
        if added == 0:
            del self._decks[deck_id]
            raise ImportFailedError(
                "The file has no usable rows.",
                detail={"code": "E_EMPTY", "source_ref": path.name},
            )
        return ImportOutcome(
            source_format="csv" if delimiter == "," else "tsv",
            decks=(self._decks[deck_id].name,),
            notes_added=added,
            notes_skipped=skipped,
            notes_updated=0,
            media_added=0,
            warnings=tuple(warnings[:50]),
        )

    def media_path(self, name: str) -> Path:
        raise NotFoundError("The demo has no media files.")

    # ----- deck management (the optional ``DeckManagementBackend``, in memory) ----------

    def _tree(self, deck_id: str) -> list[_Deck]:
        """The deck and its sub decks (names that continue with ``::``)."""
        root = self._decks[deck_id].name
        return [d for d in self._decks.values() if d.name == root or d.name.startswith(root + "::")]

    def delete_deck(self, deck_id: str) -> dict[str, Any]:
        self._require_deck(deck_id)
        decks = self._tree(deck_id)
        ids = {d.deck_id for d in decks}
        cards = [c for c in self._cards.values() if c.deck_id in ids]
        name = self._decks[deck_id].name
        stamp = dt.datetime.now(dt.UTC)
        trash_id = f"demo-{stamp:%Y%m%dT%H%M%SZ}-{len(self._trash) + 1}"
        self._trash[trash_id] = _TrashItem(
            trash_id, name, f"{stamp:%Y-%m-%dT%H:%M:%SZ}", decks, cards
        )
        for deck in decks:
            del self._decks[deck.deck_id]
        for card in cards:
            del self._cards[card.card_id]
            if card.card_id in self._order:
                self._order.remove(card.card_id)
        return {
            "trash_id": trash_id,
            "name": name,
            "decks": len(decks),
            "notes": len(cards),
            "cards": len(cards),
        }

    def list_trash(self) -> list[dict[str, Any]]:
        items = sorted(self._trash.values(), key=lambda i: i.trash_id, reverse=True)
        return [
            {
                "trash_id": i.trash_id,
                "name": i.name,
                "deleted_at": i.deleted_at,
                "notes": len(i.cards),
                "decks": len(i.decks),
                "broken": False,
            }
            for i in items
        ]

    def restore_trash(self, trash_id: str) -> dict[str, Any]:
        item = self._trash.get(trash_id)
        if item is None:
            raise NotFoundError("There is no such trash item.")
        taken = {d.name.casefold() for d in self._decks.values()}
        new_name, renamed = item.name, False
        n = 1
        while new_name.casefold() in taken:
            n += 1
            new_name = f"{item.name} (복원)" if n == 2 else f"{item.name} (복원 {n - 1})"
            renamed = True
        for deck in item.decks:
            if deck.deck_id in self._decks:
                deck.deck_id = new_base32_id()
            deck.name = new_name + deck.name[len(item.name) :]
            self._decks[deck.deck_id] = deck
        for card in item.cards:
            self._cards[card.card_id] = card
            self._order.append(card.card_id)
        del self._trash[trash_id]
        return {
            "name": new_name,
            "renamed": renamed,
            "decks": len(item.decks),
            "notes_restored": len(item.cards),
            "notes_skipped": 0,
        }

    def purge_trash(self, trash_id: str) -> dict[str, Any]:
        if self._trash.pop(trash_id, None) is None:
            raise NotFoundError("There is no such trash item.")
        return {"trash_id": trash_id}

    def rename_deck(self, deck_id: str, new_name: str) -> dict[str, Any]:
        self._require_deck(deck_id)
        old = self._decks[deck_id].name
        tree = self._tree(deck_id)
        if new_name == old:
            return {"deck_id": deck_id, "name": old}
        if new_name.startswith(old + "::"):
            raise BadRequestError("a deck cannot move into itself")
        inside = {d.deck_id for d in tree}
        if any(
            d.name.casefold() == new_name.casefold()
            for d in self._decks.values()
            if d.deck_id not in inside
        ):
            raise ConflictError("A deck with this name already exists.")
        for deck in tree:
            deck.name = new_name + deck.name[len(old) :]
        return {"deck_id": deck_id, "name": new_name}

    def reset_deck(self, deck_id: str) -> dict[str, Any]:
        self._require_deck(deck_id)
        ids = {d.deck_id for d in self._tree(deck_id)}
        count = 0
        for card in self._cards.values():
            if card.deck_id not in ids:
                continue
            if card.kind == "new" and not card.done and card.reps == 0:
                continue
            card.kind, card.ivl_days, card.done = "new", 0, False
            card.reps += 1  # a new card token: an open card of this deck turns stale
            if card.card_id not in self._order:
                self._order.append(card.card_id)
            count += 1
        return {"cards_reset": count}
