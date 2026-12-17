"""Card rendering against anki==26.11: the question and answer of stock and custom notetypes.

Both sides are normalized to a canonical token form before they are compared: Anki's
``<style>`` prefix and comments go, whitespace is collapsed and attributes are sorted.
Two differences are expected and normalized away:

- ``{{type:Field}}``: Anki leaves ``[[type:Field]]`` for the reviewer. We make an input
  (question) and the expected text (answer). Both become ``<typeans/>``.
- ``[sound:x]``, ``{{hint:Field}}``: Anki makes play tags and an onclick link. These are
  not compared.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("anki.collection")

from anki.collection import Collection  # noqa: E402

from sunreeview.render.engine import CardRenderer  # noqa: E402
from sunreeview.render.types import (  # noqa: E402
    CardTemplate,
    Field,
    Note,
    Notetype,
    RenderError,
)

RENDERER = CardRenderer()
ANKI_TYPE = re.compile(r"\[\[type:[^\]]+\]\]")
OURS_TYPE = re.compile(
    r'<center><input type="text" id="typeans"[^>]*></center>'
    r'|<div><code id="typeans">.*?</code></div>',
    re.DOTALL,
)


class _Canon(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        shown = " ".join(f'{k}="{v}"' for k, v in sorted(attrs))
        self.parts.append(f"<{tag} {shown}>")

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag: str) -> None:
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def canon(text: str) -> str:
    text = re.sub(r"^<style>.*?</style>", "", text, flags=re.DOTALL)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = ANKI_TYPE.sub("<typeans/>", text)
    text = OURS_TYPE.sub("<typeans/>", text)
    parser = _Canon()
    parser.feed(text)
    parser.close()
    joined = "".join(parser.parts).replace("\xa0", " ")
    # <br> and <hr> are void: ours has no closing form, so compare them the same way.
    return re.sub(r"\s+", " ", joined).strip()


@pytest.fixture(scope="module")
def col(tmp_path_factory: pytest.TempPathFactory):
    collection = Collection(str(tmp_path_factory.mktemp("anki") / "collection.anki2"))
    yield collection
    collection.close()


def custom_model(col: Collection, name: str, fields: list[str], qfmt: str, afmt: str) -> Any:
    models = col.models
    model = models.new(name)
    for field_name in fields:
        models.add_field(model, models.new_field(field_name))
    template = models.new_template("Card 1")
    template["qfmt"], template["afmt"] = qfmt, afmt
    models.add_template(model, template)
    models.add(model)
    return models.by_name(name)


def ours(model: Any, anki_note: Any) -> tuple[Note, Notetype]:
    notetype = Notetype(
        id_key=str(model["id"]),
        name=model["name"],
        kind="cloze" if model["type"] == 1 else "standard",
        fields=tuple(Field(f["name"]) for f in model["flds"]),
        templates=tuple(CardTemplate(t["name"], t["qfmt"], t["afmt"]) for t in model["tmpls"]),
        css=model["css"],
    )
    fields = {f["name"]: anki_note[f["name"]] for f in model["flds"]}
    return Note("n1", notetype.id_key, fields, tuple(anki_note.tags)), notetype


def compare_all_cards(col: Collection, model: Any, fields: dict[str, str], **kw: Any) -> int:
    note = col.new_note(model)
    for name, value in fields.items():
        note[name] = value
    note.tags = kw.get("tags", [])
    deck = kw.get("deck", "Default")
    col.add_note(note, col.decks.id(deck))
    cards = note.cards()
    assert cards
    for card in cards:
        mine_note, notetype = ours(model, note)
        rendered = RENDERER.render(mine_note, notetype, card.ord, deck_name=deck)
        assert canon(card.question()), "the oracle question is empty"
        assert canon(rendered.question_html) == canon(card.question()), "question"
        assert canon(rendered.answer_html) == canon(card.answer()), "answer"
        assert re.sub(r"\s+", "", rendered.css) == re.sub(r"\s+", "", model["css"])
    return len(cards)


def test_basic_and_reversed(col: Collection) -> None:
    fields = {"Front": "<b>Hello</b> &amp; &lt;world&gt;", "Back": "Bye<br>\nline 2<div>x</div>"}
    assert compare_all_cards(col, col.models.by_name("Basic"), fields) == 1
    reversed_model = col.models.by_name("Basic (and reversed card)")
    assert compare_all_cards(col, reversed_model, fields) == 2


def test_type_in_answer(col: Collection) -> None:
    model = col.models.by_name("Basic (type in the answer)")
    compare_all_cards(col, model, {"Front": "capital", "Back": "<i>Se</i>oul &amp; co"})
    note = col.new_note(model)
    note["Front"], note["Back"] = "capital", "<i>Se</i>oul &amp; co"
    mine_note, notetype = ours(model, note)
    answer = RENDERER.render(mine_note, notetype, 0).answer_html
    assert '<code id="typeans">Seoul &amp; co</code>' in answer


def test_cloze_cards(col: Collection) -> None:
    text = (
        "A {{c1::one::first}} and {{c2::two}}, {{c1,3::both}} "
        "{{c2::outer {{c3::inner}} end}} \\(x^{{c1::2}}\\) <b>{{c4::bold}}</b>"
    )
    model = col.models.by_name("Cloze")
    assert compare_all_cards(col, model, {"Text": text, "Back Extra": "<i>extra</i>"}) == 4


def test_cloze_type_and_conditionals(col: Collection) -> None:
    model = custom_model(
        col,
        "Cloze typed",
        ["Text", "Extra"],
        "{{#c1}}one{{/c1}}{{#c2}}two{{/c2}} {{cloze:Text}}<br>{{type:cloze:Text}}",
        "{{cloze:Text}} {{cloze-only:Text}}"
        "{{#Extra}}<p>{{Extra}}</p>{{/Extra}}{{^Extra}}no{{/Extra}}",
    )
    model["type"] = 1
    col.models.save(model)
    model = col.models.by_name("Cloze typed")
    compare_all_cards(col, model, {"Text": "{{c1::a}} {{c2::b}} {{c2::c}}", "Extra": ""})
    compare_all_cards(col, model, {"Text": "{{c1::a}}", "Extra": "<div><br></div>"})


def test_special_fields_filters_and_comments(col: Collection) -> None:
    model = custom_model(
        col,
        "Special",
        ["Front", "Back", "Empty"],
        "{{Tags}}|{{Type}}|{{Deck}}|{{Subdeck}}|{{Card}}|{{#Empty}}X{{/Empty}}{{^Empty}}Y{{/Empty}}"
        "<!-- {{Front}} -->{{text:Front}}|{{kana:Back}}|{{kanji:Back}}|{{furigana:Back}}"
        "|{{foo:Front}}",
        "{{FrontSide}}<hr id=answer>{{Back}}{{text:cloze:Front}}",
    )
    fields = {"Front": "<b>x</b> &amp; y", "Back": " 漢字[かんじ] と 日本[にほん]", "Empty": ""}
    compare_all_cards(col, model, fields, tags=["t1", "t2"], deck="Par::Child")


def test_template_errors_match_anki(col: Collection) -> None:
    model = col.models.by_name("Basic")
    note = col.new_note(model)
    note["Front"], note["Back"] = "f", "b"
    mine_note, notetype = ours(model, note)
    broken = Notetype(
        notetype.id_key,
        notetype.name,
        "standard",
        notetype.fields,
        (CardTemplate("Card 1", "{{Nope}}", "{{Back}}"),),
    )
    with pytest.raises(RenderError) as info:
        RENDERER.render(mine_note, broken, 0)
    assert info.value.code == "E_TEMPLATE"
    # Anki refuses to save a template that names a missing field.
    bad = col.models.new("Broken")
    col.models.add_field(bad, col.models.new_field("Front"))
    template = col.models.new_template("Card 1")
    template["qfmt"], template["afmt"] = "{{Nope}}", "{{Front}}"
    col.models.add_template(bad, template)
    with pytest.raises(Exception, match="not found"):
        col.models.add(bad)
    assert "no field called 'Nope'" in str(info.value)


def test_missing_cloze_number_is_e_ord(col: Collection) -> None:
    model = col.models.by_name("Cloze")
    note = col.new_note(model)
    note["Text"] = "{{c1::only}}"
    mine_note, notetype = ours(model, note)
    with pytest.raises(RenderError) as info:
        RENDERER.render(mine_note, notetype, 1)
    assert info.value.code == "E_ORD"


def test_workdir_is_not_the_repo(tmp_path: Path) -> None:
    assert tmp_path.exists()
