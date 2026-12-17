"""Built-in field filters: text, cloze, cloze-only, hint, furigana, kanji, kana, type, tts.

Ported from Anki rslib/src/template_filters.rs (commit d0d3522). Differences, on purpose:

- ``hint`` makes a ``<details>`` element. The original uses an ``onclick`` handler, and card
  JavaScript does not run here.
- ``type`` leaves a ``[[type:...]]`` placeholder that ``engine`` turns into an input field on
  the question side and the expected text on the answer side.
- An unknown filter keeps the text and records a warning (plan v2 section 2.12).
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from sunreeview.render.cloze import (
    reveal_cloze_text,
    reveal_cloze_text_only,
    strip_html_inside_mathjax,
)
from sunreeview.render.textutil import strip_html

TYPE_MODIFIERS = ("cloze", "nc", "ci")
_FURIGANA = re.compile(r" ?([^ >]+?)\[(.+?)\]")
_LANG = re.compile(r"[A-Za-z0-9_-]{1,16}")
MAX_WARNING_NAME = 40


@dataclass(slots=True)
class FilterContext:
    """What a filter may look at. ``question`` is True while the question side is rendered."""

    card_ord: int
    question: bool
    warnings: dict[str, None] = field(default_factory=dict)
    on_image_occlusion: Callable[[], None] | None = None

    def warn(self, code: str) -> None:
        self.warnings.setdefault(code, None)


def type_placeholder(field_name: str, modifiers: list[str] | tuple[str, ...]) -> str:
    prefix = "".join(f"{m}:" for m in TYPE_MODIFIERS if m in modifiers)
    return f"[[type:{prefix}{field_name}]]"


def _ruby(text: str, pick: Callable[[re.Match[str]], str]) -> str:
    if "[" not in text or "]" not in text:
        return text.replace("&nbsp;", " ")

    def replace(match: re.Match[str]) -> str:
        if match.group(2).startswith("sound:"):
            return match.group(0)
        return pick(match)

    return _FURIGANA.sub(replace, text.replace("&nbsp;", " "))


def _hint(text: str, field_name: str) -> str:
    if not text.strip():
        return text
    name = html.escape(field_name)
    return (
        f'<details class="hint"><summary class="hint">{name}</summary>'
        f'<div class="hint">{text}</div></details>'
    )


def _tts(options: str, text: str) -> str:
    lang = options.split(" ", 1)[0]
    lang_attr = f' data-tts-lang="{lang}"' if _LANG.fullmatch(lang) else ""
    return f'<span class="tts"{lang_attr}>{text}</span>'


def _apply_one(name: str, text: str, field_name: str, ctx: FilterContext) -> str | None:
    """Return the new text, or None if the filter is unknown."""
    if name == "text":
        return strip_html(text)
    if name == "furigana":
        return _ruby(text, lambda m: f"<ruby><rb>{m.group(1)}</rb><rt>{m.group(2)}</rt></ruby>")
    if name == "kanji":
        return _ruby(text, lambda m: m.group(1))
    if name == "kana":
        return _ruby(text, lambda m: m.group(2))
    if name == "type":
        return type_placeholder(field_name, ())
    if name == "type-cloze":
        return type_placeholder(field_name, ("cloze",))
    if name == "type-nc":
        return type_placeholder(field_name, ("nc",))
    if name == "hint":
        return _hint(text, field_name)
    if name == "cloze":
        revealed = reveal_cloze_text(text, ctx.card_ord + 1, ctx.question, ctx.on_image_occlusion)
        return strip_html_inside_mathjax(revealed)
    if name == "cloze-only":
        return reveal_cloze_text_only(text, ctx.card_ord + 1, ctx.question)
    if name == "":
        return text
    if name.startswith("tts "):
        return _tts(name[4:], text)
    return None


def apply_filters(text: str, filters: tuple[str, ...], field_name: str, ctx: FilterContext) -> str:
    """Apply filters in order. ``filters`` is the order of application (right to left in the tag).

    An outer ``type`` (the last element) swallows the others except the modifiers.
    """
    if filters and filters[-1] == "type":
        return type_placeholder(field_name, filters[:-1])
    for name in filters:
        result = _apply_one(name, text, field_name, ctx)
        if result is None:
            shown = "".join(c for c in name if c.isprintable())[:MAX_WARNING_NAME]
            ctx.warn(f"unknown_filter:{shown}")
        else:
            text = result
    return text
