"""The card renderer: ``CardRenderer`` implements ``render.types.Renderer``.

Pipeline for one card: build the field map (note fields plus the special fields), render the
question and answer templates, then normalize both sides to safe HTML and rewrite media
references. Ported from Anki rslib/src/notetype/render.rs and rslib/src/template.rs
(``render_card``), commit d0d3522.

Unlike the ``Renderer`` protocol, ``render`` takes an optional ``deck_name``: the template
fields ``{{Deck}}`` and ``{{Subdeck}}`` need it, and a note does not know its deck.
"""

from __future__ import annotations

import html
import re
import secrets
from pathlib import Path

from sunreeview.render import latex
from sunreeview.render.cloze import (
    MAX_CLOZE_NUMBER,
    cloze_numbers_in_string,
    extract_cloze_for_typing,
)
from sunreeview.render.filters import FilterContext
from sunreeview.render.sanitize import MediaRewriter, sanitize_css, sanitize_html
from sunreeview.render.template import (
    RenderState,
    parse_template,
    render_nodes,
    template_renders_with_fields,
)
from sunreeview.render.textutil import (
    MAX_CSS_CHARS,
    MAX_FIELD_CHARS,
    MAX_FIELDS,
    Budget,
    field_is_empty,
    has_type_spec,
    limit_error,
    replace_specials,
    strip_av_tags,
    strip_html,
)
from sunreeview.render.types import (
    DEFAULT_MEDIA_BASE,
    CardTemplate,
    Note,
    Notetype,
    RenderedCard,
    RenderError,
)

DEFAULT_DECK_NAME = "(Deck)"
_LINEBREAKS = re.compile(r"(?:\n|<br\s?/?>|</?div>)+", re.IGNORECASE)
_BAD_BASE = re.compile(r"[\s\"'<>\\\x00-\x1f]")
MAX_MEDIA_BASE = 200

TYPE_INPUT = '<center><input type="text" id="typeans" class="typeans" autocomplete="off"></center>'


def _check_media_base(media_base: str) -> str:
    if not isinstance(media_base, str) or not media_base or len(media_base) > MAX_MEDIA_BASE:
        raise ValueError("media_base must be a short non-empty string")
    if _BAD_BASE.search(media_base):
        raise ValueError("media_base holds characters that are not allowed in a URL prefix")
    return media_base if media_base.endswith("/") else media_base + "/"


def _field_map(
    note: Note, notetype: Notetype, template: CardTemplate, card_ord: int, deck_name: str
) -> dict[str, str]:
    """Note fields plus special fields. A note field wins over a special field of that name."""
    if len(notetype.fields) > MAX_FIELDS:
        raise limit_error("too many fields")
    fields: dict[str, str] = {}
    for field in notetype.fields:
        value = note.fields.get(field.name, "")
        value = value if isinstance(value, str) else str(value)
        if len(value) > MAX_FIELD_CHARS:
            raise limit_error(f"field {field.name!r} is too large")
        fields[field.name] = value
    subdeck = deck_name.rsplit("::", 1)[-1]
    special = {
        "Tags": " ".join(note.tags),
        "Type": notetype.name,
        "Subdeck": subdeck,
        "Deck": deck_name,
        "CardFlag": "flag0",
        "Card": template.name,
        "CardID": f"{note.note_id}-{card_ord}",
        f"c{card_ord + 1}": "1",
    }
    for name, value in special.items():
        fields.setdefault(name, value)
    return fields


def _pick_template(notetype: Notetype, card_ord: int) -> CardTemplate:
    if not notetype.templates:
        raise RenderError("the notetype has no template", code="E_NOTETYPE")
    if notetype.kind == "cloze":
        if not 0 <= card_ord < MAX_CLOZE_NUMBER:
            raise RenderError(f"cloze card ord {card_ord} is out of range", code="E_ORD")
        return notetype.templates[0]
    if not 0 <= card_ord < len(notetype.templates):
        raise RenderError(f"card ord {card_ord} has no template", code="E_ORD")
    return notetype.templates[card_ord]


def _cloze_present(fields: dict[str, str], notetype: Notetype, card_ord: int) -> bool:
    return any(card_ord + 1 in cloze_numbers_in_string(fields[f.name]) for f in notetype.fields)


def question_is_empty(note: Note, notetype: Notetype, card_ord: int) -> bool:
    """Anki's "empty card" test: True if the question side would show nothing from the note.

    A standard card is empty when its question template needs fields the note leaves empty.
    A cloze card is empty when no field holds cloze number ``card_ord + 1``.
    """
    template = _pick_template(notetype, card_ord)
    fields = _field_map(note, notetype, template, card_ord, DEFAULT_DECK_NAME)
    if notetype.kind == "cloze":
        return not _cloze_present(fields, notetype, card_ord)
    nonempty = {name for name, value in fields.items() if not field_is_empty(value)}
    return not template_renders_with_fields(parse_template(template.qfmt), nonempty)


class CardRenderer:
    """Renders cards. It keeps no state, so one instance can serve many threads."""

    def render(
        self,
        note: Note,
        notetype: Notetype,
        card_ord: int,
        *,
        media_base: str = DEFAULT_MEDIA_BASE,
        deck_name: str | None = None,
        latex_media_dir: Path | None = None,
    ) -> RenderedCard:
        base = _check_media_base(media_base)
        template = _pick_template(notetype, card_ord)
        fields = _field_map(note, notetype, template, card_ord, deck_name or DEFAULT_DECK_NAME)
        is_cloze = notetype.kind == "cloze"
        if is_cloze and not _cloze_present(fields, notetype, card_ord):
            raise RenderError(f"no cloze deletion c{card_ord + 1} in the note", code="E_ORD")
        if len(notetype.css) > MAX_CSS_CHARS:
            raise limit_error("css is too large")

        warnings: dict[str, None] = {}
        budget = Budget()
        filter_ctx = FilterContext(
            card_ord=card_ord,
            question=True,
            warnings=warnings,
            on_image_occlusion=lambda: warnings.setdefault("image_occlusion_mask_missing"),
        )
        marker = f"{secrets.token_hex(8)}"
        state = RenderState(
            fields=fields,
            nonempty={name for name, value in fields.items() if not field_is_empty(value)},
            filter_ctx=filter_ctx,
            budget=budget,
            front_marker=marker,
        )

        question_parts: list[str] = []
        render_nodes(self._parse(template.qfmt, "question"), state, question_parts)
        raw_question = "".join(question_parts)

        filter_ctx.question = False
        answer_parts: list[str] = []
        render_nodes(self._parse(template.afmt, "answer"), state, answer_parts)
        raw_answer = "".join(answer_parts)
        # With its own {{type:..}} the answer replaces the input of the front side.
        own_type = has_type_spec(raw_answer.replace(marker, ""))
        front = (
            replace_specials(raw_question, type_spec=lambda _spec: "") if own_type else raw_question
        )
        budget.emit(len(front) * raw_answer.count(marker))
        raw_answer = raw_answer.replace(marker, front)

        # Anki LaTeX tags become KaTeX delimiters (or images when a media folder is given).
        raw_question = self._latex(raw_question, warnings, latex_media_dir)
        raw_answer = self._latex(raw_answer, warnings, latex_media_dir)

        media = MediaRewriter(base, lambda code: warnings.setdefault(code), budget.emit)
        typing = _TypeAnswer(note, notetype, card_ord, warnings, budget)
        question_html = sanitize_html(raw_question, media, typing.question)
        answer_html = sanitize_html(raw_answer, media, typing.answer)
        css = sanitize_css(notetype.css, media)
        return RenderedCard(
            question_html=question_html,
            answer_html=answer_html,
            css=css,
            media_refs=tuple(media.refs),
            card_ord=card_ord,
            warnings=tuple(warnings),
        )

    @staticmethod
    def _latex(text: str, warnings: dict[str, None], media_dir: Path | None) -> str:
        if media_dir is not None:
            text = latex.render_images(text, media_dir).text
        result = latex.convert(text)
        for code in result.warnings:
            warnings.setdefault(code)
        return result.text

    @staticmethod
    def _parse(template: str, side: str):
        try:
            return parse_template(template)
        except RenderError as error:
            raise RenderError(f"{side} template: {error}", code=error.code) from error


class _TypeAnswer:
    """Turns ``[[type:..]]`` placeholders into the input (question) and expected text (answer)."""

    def __init__(
        self,
        note: Note,
        notetype: Notetype,
        card_ord: int,
        warnings: dict[str, None],
        budget: Budget,
    ) -> None:
        self.note = note
        self.field_names = set(notetype.field_names)
        self.card_ord = card_ord
        self.warnings = warnings
        self.budget = budget

    def expected(self, spec: str) -> str | None:
        """The expected answer text, "" for an empty field, None if it cannot be found."""
        modifiers, _, name = spec.rpartition(":")
        if name not in self.field_names:
            self.warnings.setdefault(f"type_unknown_field:{name[:40]}")
            return None
        value = self.note.fields.get(name, "")
        self.budget.spend(len(value))
        if "cloze" in modifiers.split(":"):
            value = extract_cloze_for_typing(value, self.card_ord + 1)
            if not value:
                self.warnings.setdefault("type_cloze_missing")
                return None
        return value

    def question(self, spec: str) -> str:
        if not self.expected(spec):
            return ""
        self.budget.emit(len(TYPE_INPUT))
        return TYPE_INPUT

    def answer(self, spec: str) -> str:
        expected = self.expected(spec)
        if not expected:
            return ""
        text = _LINEBREAKS.sub(" ", strip_av_tags(expected))
        shown = strip_html(text).strip()
        result = f'<div><code id="typeans">{html.escape(shown)}</code></div>'
        self.budget.emit(len(result))
        return result


_DEFAULT = CardRenderer()


def render_card(
    note: Note,
    notetype: Notetype,
    card_ord: int,
    *,
    media_base: str = DEFAULT_MEDIA_BASE,
    deck_name: str | None = None,
    latex_media_dir: Path | None = None,
) -> RenderedCard:
    """Render one card with a shared ``CardRenderer``."""
    return _DEFAULT.render(
        note,
        notetype,
        card_ord,
        media_base=media_base,
        deck_name=deck_name,
        latex_media_dir=latex_media_dir,
    )
