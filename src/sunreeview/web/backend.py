"""The study backend interface shared by the UI lane and the server (next step).

The JSON routes of ``docs/spec/impl-interfaces.md`` section 2.5 are thin wrappers around the
methods of ``StudyBackend``. The UI lane tests against a fake backend; the next step writes the
real one on top of the local collection. All methods are synchronous. The server calls them one
at a time (one lock, in a worker thread), so a backend needs no thread safety of its own.

``to_dict`` of each dataclass is the JSON body of the matching API response. The keys equal the
field names. Nothing here contains a file path of the machine.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from sunreeview.sched.types import Rating

MS_MAX = 3_600_000


class BackendError(Exception):
    """Base of errors the server turns into ``{"error": code, "message": ...}``."""

    code = "internal_error"
    status = 500

    def __init__(self, message: str, *, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.detail:
            body["detail"] = self.detail
        return body


class BadRequestError(BackendError):
    code = "bad_request"
    status = 400


class NotFoundError(BackendError):
    code = "not_found"
    status = 404


class StaleCardError(BackendError):
    """The card changed since the client got it (answered elsewhere, wrong ``card_token``)."""

    code = "stale_card"
    status = 409


class ImportFailedError(BackendError):
    """An import reader failed. ``detail["code"]`` is the ``PackageImportError`` code."""

    code = "import_failed"
    status = 422


@dataclass(frozen=True, slots=True, kw_only=True)
class QueueCounts:
    """Cards left today in a deck (with its sub-decks)."""

    new: int
    learn: int
    review: int

    def to_dict(self) -> dict[str, Any]:
        return {"new": self.new, "learn": self.learn, "review": self.review}


@dataclass(frozen=True, slots=True, kw_only=True)
class DeckSummary:
    """One line of the deck list. ``path`` is the deck name split at ``::``."""

    deck_id: str
    name: str
    path: tuple[str, ...]
    counts: QueueCounts
    total_cards: int
    next_due_label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "deck_id": self.deck_id,
            "name": self.name,
            "path": list(self.path),
            "counts": self.counts.to_dict(),
            "total_cards": self.total_cards,
            "next_due_label": self.next_due_label,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class StudyCard:
    """The card to show now.

    ``card_id`` is the card_key. ``queue`` is one of ``new``, ``learn``, ``day``, ``review``.
    ``intervals`` maps each rating to the label under its button. ``card_token`` is opaque and
    changes when the schedule of the card changes; ``answer`` must send it back.
    The two HTML strings come from the renderer and must only be shown in a sandboxed iframe.
    """

    card_id: str
    deck_id: str
    deck_name: str
    queue: str
    question_html: str
    answer_html: str
    css: str
    intervals: dict[Rating, str]
    card_token: str
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "deck_id": self.deck_id,
            "deck_name": self.deck_name,
            "queue": self.queue,
            "question_html": self.question_html,
            "answer_html": self.answer_html,
            "css": self.css,
            "intervals": {str(int(r)): label for r, label in sorted(self.intervals.items())},
            "card_token": self.card_token,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class StudyState:
    """What the study screen needs: the next card or the end-of-queue state.

    ``card`` is ``None`` when nothing is due. Then ``next_due_label`` says when the next card
    comes (``None`` if the deck has no card that will come back).
    """

    card: StudyCard | None
    counts: QueueCounts
    next_due_label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "card": None if self.card is None else self.card.to_dict(),
            "counts": self.counts.to_dict(),
            "next_due_label": self.next_due_label,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class AnswerOutcome:
    """Result of one answer. ``event_id`` is the id of the written ``rev`` event
    (``<device>:<seq>``). ``next`` saves the UI a second request."""

    card_id: str
    rating: Rating
    next_due_label: str
    event_id: str
    next: StudyState

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "rating": int(self.rating),
            "next_due_label": self.next_due_label,
            "event_id": self.event_id,
            "next": self.next.to_dict(),
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportNoticeInfo:
    """A warning of an import, for the result screen."""

    code: str
    message: str
    source_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "source_ref": self.source_ref}


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportOutcome:
    """Result of ``import_file``. The counts are what changed in the collection."""

    source_format: str
    decks: tuple[str, ...]
    notes_added: int
    notes_skipped: int
    notes_updated: int
    media_added: int
    warnings: tuple[ImportNoticeInfo, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_format": self.source_format,
            "decks": list(self.decks),
            "notes_added": self.notes_added,
            "notes_skipped": self.notes_skipped,
            "notes_updated": self.notes_updated,
            "media_added": self.media_added,
            "warnings": [w.to_dict() for w in self.warnings],
        }


@runtime_checkable
class StudyBackend(Protocol):
    """Everything the study screen and the import dialog need from the data side."""

    def list_decks(self) -> list[DeckSummary]:
        """All decks, parents before children, in a stable order."""
        ...

    def next_card(self, deck_id: str | None = None) -> StudyState:
        """The next card of ``deck_id`` (``None``: all decks). Raise ``NotFoundError`` for an
        unknown deck. Asking twice without an answer returns the same card."""
        ...

    def answer(self, card_id: str, rating: Rating, *, ms: int, card_token: str) -> AnswerOutcome:
        """Write the answer. ``ms`` is 0 to ``MS_MAX``. Raise ``BadRequestError`` for a bad
        value, ``NotFoundError`` for an unknown card and ``StaleCardError`` for a wrong
        ``card_token``."""
        ...

    def import_file(self, path: Path) -> ImportOutcome:
        """Import a file or folder. Raise ``ImportFailedError`` if a reader fails."""
        ...

    def media_path(self, name: str) -> Path:
        """The file of a media name. Raise ``NotFoundError`` if there is none. The server still
        checks the path (``web.paths.ensure_safe_path``) before it serves the file."""
        ...
