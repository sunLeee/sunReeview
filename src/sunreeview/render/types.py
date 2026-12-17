"""Shared types of the card renderer: the contract between the render lane and its users.

The renderer is a pure function of a note, a notetype and a card ordinal. It does no file or
network access and runs no card JavaScript. Its output is HTML text that the web layer shows in
a sandboxed iframe (plan v2 section 1.13). Media files are named, never read, here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

NOTETYPE_KINDS = ("standard", "cloze")
DEFAULT_MEDIA_BASE = "/media/"

# Error codes of ``RenderError``.
RENDER_ERROR_CODES = (
    "E_NOTETYPE",  # the notetype itself is inconsistent
    "E_ORD",  # card_ord is outside the templates, or a cloze number has no deletion
    "E_TEMPLATE",  # a template cannot be parsed (unbalanced tags and similar)
    "E_LIMIT",  # input too large or too deeply nested
)


class RenderError(ValueError):
    """A card cannot be rendered. ``code`` is one of ``RENDER_ERROR_CODES``."""

    def __init__(self, message: str, *, code: str = "E_TEMPLATE") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Field:
    """A note field. ``field_id`` is the stable hex id of the repo (contract 4.2), if known."""

    name: str
    field_id: str | None = None


@dataclass(frozen=True, slots=True)
class CardTemplate:
    """One card template: question format and answer format in Anki template syntax."""

    name: str
    qfmt: str
    afmt: str
    template_id: str | None = None


@dataclass(frozen=True, slots=True)
class Notetype:
    """A notetype. ``id_key`` is the stable key of the repo (``notetype_id``) or, before
    import, the key chosen by the importer. ``sort_field`` is a field name, ``None`` for the
    first field. A ``cloze`` notetype has exactly one template that holds the cloze fields."""

    id_key: str
    name: str
    kind: str
    fields: tuple[Field, ...]
    templates: tuple[CardTemplate, ...]
    css: str = ""
    sort_field: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in NOTETYPE_KINDS:
            raise RenderError(f"unknown notetype kind {self.kind!r}", code="E_NOTETYPE")
        names = [f.name for f in self.fields]
        if len(set(names)) != len(names) or "" in names:
            raise RenderError("field names must be unique and not empty", code="E_NOTETYPE")
        if self.sort_field is not None and self.sort_field not in names:
            raise RenderError("sort_field is not a field name", code="E_NOTETYPE")

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields)


@dataclass(frozen=True, slots=True)
class Note:
    """A note. ``fields`` maps field name to the raw field text (HTML as stored)."""

    note_id: str
    notetype_key: str
    fields: Mapping[str, str]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RenderedCard:
    """The two sides of one card.

    ``answer_html`` is the full answer side. It repeats the question side where the template
    uses ``{{FrontSide}}``. ``media_refs`` lists the media file names the HTML refers to, in
    first-use order without duplicates; the caller checks them against the media store.
    ``card_ord`` is the template index for a standard notetype and ``N - 1`` for cloze number
    ``N`` (``ids.ord_from_cloze``). ``warnings`` holds short English codes of degraded
    features, for example ``unknown_filter:foo`` or ``latex_not_rendered``; the UI shows a banner.
    """

    question_html: str
    answer_html: str
    css: str
    media_refs: tuple[str, ...]
    card_ord: int
    warnings: tuple[str, ...] = ()


@runtime_checkable
class Renderer(Protocol):
    """Renders one card. ``media_base`` is the URL prefix that media names get in the HTML."""

    def render(
        self,
        note: Note,
        notetype: Notetype,
        card_ord: int,
        *,
        media_base: str = DEFAULT_MEDIA_BASE,
    ) -> RenderedCard:
        """Raise ``RenderError`` if ``card_ord`` has no card. An empty question side is not an
        error: the caller decides (Anki's "empty card")."""
        ...
