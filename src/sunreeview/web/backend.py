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
from typing import Any, Literal, Protocol, runtime_checkable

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


class NotImplementedBackendError(BackendError):
    """The backend does not implement an optional interface (here: ``StudyActions``)."""

    code = "not_implemented"
    status = 501


class NothingToUndoError(BackendError):
    """``undo`` was called and there is no earlier action to take back."""

    code = "nothing_to_undo"
    status = 409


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


ActionScope = Literal["card", "note"]
FLAG_MAX = 7


@dataclass(frozen=True, slots=True, kw_only=True)
class ActionOutcome:
    """Result of one study action. ``card_id`` is the card it changed (``None`` for an undo of
    something that has no single card). ``marked`` and ``flag`` are only set by ``toggle_mark``
    and ``set_flag``. ``affected`` is how many cards changed (a bury of a note can be several).
    ``undone`` is set by ``undo`` only: the action that was taken back (``answer``, ``bury``,
    ``suspend``, ``mark``, ``flag``, ``forget`` or ``set_due``)."""

    action: str
    card_id: str | None
    affected: int = 1
    marked: bool | None = None
    flag: int | None = None
    undone: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "card_id": self.card_id,
            "affected": self.affected,
            "marked": self.marked,
            "flag": self.flag,
            "undone": self.undone,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewEntry:
    """One line of the review history of a card. ``when`` is an ISO date."""

    when: str
    rating: int
    ms: int
    interval_label: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "when": self.when,
            "rating": self.rating,
            "ms": self.ms,
            "interval_label": self.interval_label,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class CardInfo:
    """What the card info dialog shows. ``state`` is one of ``new``, ``learning``, ``review``,
    ``suspended``, ``buried``. ``flag`` is 0 (none) to 7. ``marked`` belongs to the note."""

    card_id: str
    deck_name: str
    state: str
    flag: int
    marked: bool
    added: str
    reps: int
    lapses: int
    interval_label: str
    ease_percent: int | None
    due_label: str | None
    average_ms: int
    total_ms: int
    reviews: tuple[ReviewEntry, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "deck_name": self.deck_name,
            "state": self.state,
            "flag": self.flag,
            "marked": self.marked,
            "added": self.added,
            "reps": self.reps,
            "lapses": self.lapses,
            "interval_label": self.interval_label,
            "ease_percent": self.ease_percent,
            "due_label": self.due_label,
            "average_ms": self.average_ms,
            "total_ms": self.total_ms,
            "reviews": [r.to_dict() for r in self.reviews],
        }


@runtime_checkable
class StudyActions(Protocol):
    """Optional: the actions of the Anki reviewer that change the collection.

    A backend may implement this next to ``StudyBackend``. The routes of ``web.study_actions``
    answer 501 ``not_implemented`` when it does not. The same rules as ``StudyBackend`` hold:
    synchronous, called one at a time. Raise ``NotFoundError`` for an unknown card and
    ``BadRequestError`` for a bad value.
    """

    def undo(self) -> ActionOutcome:
        """Take back the last action (an answer too). Raise ``NothingToUndoError`` if none."""
        ...

    def bury(self, card_id: str, *, scope: ActionScope) -> ActionOutcome:
        """Hide the card (or all cards of its note) until the next day."""
        ...

    def suspend(self, card_id: str, *, scope: ActionScope) -> ActionOutcome:
        """Take the card (or all cards of its note) out of study until it is unsuspended."""
        ...

    def toggle_mark(self, card_id: str) -> ActionOutcome:
        """Mark or unmark the note of the card. ``marked`` of the outcome is the new state."""
        ...

    def set_flag(self, card_id: str, flag: int) -> ActionOutcome:
        """Set the flag of the card: 0 (none) to 7."""
        ...

    def forget(self, card_id: str) -> ActionOutcome:
        """Turn the card back into a new card."""
        ...

    def extend_limits(self, deck_id: str | None, *, new: int = 0, rev: int = 0) -> dict[str, Any]:
        """Raise today's new and review limits of the deck and its sub decks ("Study more").

        ``deck_id`` ``None`` means every deck. One undo step. Raise ``BadRequestError`` for a
        count that is not an integer from 1 to 10000 (at least one of ``new`` and ``rev``).
        """
        ...

    def set_due(self, card_id: str, spec: str) -> ActionOutcome:
        """Set the due day. ``spec`` is Anki's form: ``3`` (in 3 days), ``0`` (today),
        ``1-7`` (random day in the range), and a trailing ``!`` also sets the interval."""
        ...

    def card_info(self, card_id: str) -> CardInfo:
        """The statistics and state of one card."""
        ...
