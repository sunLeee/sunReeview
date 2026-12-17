"""Notetypes that the tabular readers use: Anki's stock ones and generated ones.

A text table or a simple JSON file does not carry a notetype, so the reader picks one by name
(the stock names of Anki) or builds a plain one from the field names.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from sunreeview.ioport.model import ImportedNotetype
from sunreeview.render.types import CardTemplate, Field

_CSS = (
    ".card {\n  font-family: arial;\n  font-size: 20px;\n  text-align: center;\n"
    "  color: black;\n  background-color: white;\n}\n"
)
_CLOZE_CSS = _CSS + ".cloze {\n  font-weight: bold;\n  color: blue;\n}\n"
_HR = "{{FrontSide}}\n\n<hr id=answer>\n\n"

BASIC = ImportedNotetype(
    key="basic",
    name="Basic",
    kind="standard",
    fields=(Field("Front"), Field("Back")),
    templates=(CardTemplate("Card 1", "{{Front}}", _HR + "{{Back}}"),),
    css=_CSS,
)
BASIC_REVERSED = ImportedNotetype(
    key="basic-reversed",
    name="Basic (and reversed card)",
    kind="standard",
    fields=(Field("Front"), Field("Back")),
    templates=(
        CardTemplate("Card 1", "{{Front}}", _HR + "{{Back}}"),
        CardTemplate("Card 2", "{{Back}}", _HR + "{{Front}}"),
    ),
    css=_CSS,
)
BASIC_OPTIONAL_REVERSED = ImportedNotetype(
    key="basic-optional-reversed",
    name="Basic (optional reversed card)",
    kind="standard",
    fields=(Field("Front"), Field("Back"), Field("Add Reverse")),
    templates=(
        CardTemplate("Card 1", "{{Front}}", _HR + "{{Back}}"),
        CardTemplate(
            "Card 2",
            "{{#Add Reverse}}{{Back}}{{/Add Reverse}}",
            _HR + "{{Front}}",
        ),
    ),
    css=_CSS,
)
BASIC_TYPING = ImportedNotetype(
    key="basic-typing",
    name="Basic (type in the answer)",
    kind="standard",
    fields=(Field("Front"), Field("Back")),
    templates=(
        CardTemplate(
            "Card 1",
            "{{Front}}\n\n{{type:Back}}",
            "{{Front}}\n\n<hr id=answer>\n\n{{type:Back}}",
        ),
    ),
    css=_CSS,
)
CLOZE = ImportedNotetype(
    key="cloze",
    name="Cloze",
    kind="cloze",
    fields=(Field("Text"), Field("Back Extra")),
    templates=(CardTemplate("Cloze", "{{cloze:Text}}", "{{cloze:Text}}<br>\n{{Back Extra}}"),),
    css=_CLOZE_CSS,
)

BUILTINS = (BASIC, BASIC_REVERSED, BASIC_OPTIONAL_REVERSED, BASIC_TYPING, CLOZE)
_BY_NAME = {nt.name.casefold(): nt for nt in BUILTINS} | {nt.key: nt for nt in BUILTINS}

MAX_FIELDS = 100
MAX_TEMPLATES = 50
_BAD_NAME_CHARS = re.compile(r"[{}:]")


def builtin_by_name(name: str) -> ImportedNotetype | None:
    """A stock notetype by its Anki name (case-insensitive) or by its key."""
    return _BY_NAME.get(name.strip().casefold())


def clean_field_names(names: Sequence[str]) -> tuple[str, ...]:
    """Make field names usable in templates: no braces or colons, not empty, not repeated."""
    out: list[str] = []
    for i, raw in enumerate(names, start=1):
        name = _BAD_NAME_CHARS.sub("_", raw).strip().lstrip("#^/!>&").strip()
        name = name or f"Field {i}"
        base, n = name, 2
        while name.casefold() in {o.casefold() for o in out}:
            name = f"{base} {n}"
            n += 1
        out.append(name)
    return tuple(out)


def definition_key(prefix: str, *parts: str) -> str:
    """A key that depends only on the definition, so equal notetypes of two files merge."""
    digest = hashlib.sha1("\0".join(parts).encode()).hexdigest()
    return f"{prefix}-{digest[:10]}"


def generic_notetype(name: str, field_names: Sequence[str]) -> ImportedNotetype:
    """One card: the first field on the front, all fields on the back."""
    names = clean_field_names(field_names[:MAX_FIELDS] or ["Field 1"])
    rest = "<br>\n".join(f"{{{{{n}}}}}" for n in names[1:])
    answer = _HR + rest if rest else "{{FrontSide}}"
    clean_name = name.strip() or "Imported"
    return ImportedNotetype(
        key=definition_key("g", clean_name, *names),
        name=clean_name,
        kind="standard",
        fields=tuple(Field(n) for n in names),
        templates=(CardTemplate("Card 1", f"{{{{{names[0]}}}}}", answer),),
        css=_CSS,
    )
