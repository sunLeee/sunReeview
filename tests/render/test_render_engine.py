"""Card rendering: templates, cloze, filters, type-in answers and limits."""

from __future__ import annotations

import time

import pytest

from sunreeview.render.engine import CardRenderer, question_is_empty
from sunreeview.render.types import CardTemplate, Field, Note, Notetype, Renderer, RenderError

R = CardRenderer()


def notetype(qfmt: str, afmt: str = "{{FrontSide}}<hr id=answer>{{Back}}", **kw) -> Notetype:
    fields = (Field("Front"), Field("Back"), Field("Extra"))
    templates = (
        CardTemplate("Card 1", qfmt, afmt),
        CardTemplate("Card 2", "{{Back}}", "{{Front}}"),
    )
    return Notetype("nt1", "Basic", kw.pop("kind", "standard"), fields, templates, **kw)


def note(**fields: str) -> Note:
    return Note("n1", "nt1", {"Front": "f", "Back": "b", "Extra": "", **fields}, ("t1", "t2"))


def test_renderer_protocol_and_sides() -> None:
    assert isinstance(R, Renderer)
    card = R.render(note(Front="<b>Q</b>"), notetype("{{Front}}"), 0)
    assert card.question_html == "<b>Q</b>"
    assert card.answer_html == '<b>Q</b><hr id="answer">b'
    assert card.card_ord == 0 and card.warnings == ()
    assert R.render(note(), notetype("{{Front}}"), 1).question_html == "b"
    with pytest.raises(RenderError) as info:
        R.render(note(), notetype("{{Front}}"), 2)
    assert info.value.code == "E_ORD"


def test_conditionals_special_fields_and_comments() -> None:
    qfmt = (
        "{{#Extra}}E{{/Extra}}{{^Extra}}no extra{{/Extra}}|{{Tags}}|{{Type}}|{{Deck}}|"
        "{{Subdeck}}|{{Card}}|<!-- {{Nope}} -->"
    )
    card = R.render(note(), notetype(qfmt), 0, deck_name="Lang::Korean")
    assert card.question_html == "no extra|t1 t2|Basic|Lang::Korean|Korean|Card 1|"
    assert R.render(note(Extra="x"), notetype("{{#Extra}}E{{/Extra}}"), 0).question_html == "E"
    legacy = R.render(note(), notetype("{{=<% %>=}}<% Front %> {{Back}}"), 0)
    assert legacy.question_html == "f {{Back}}"


def test_broken_templates_are_errors_not_pages() -> None:
    for bad in (
        "{{Nope}}",
        "{{#Front}}x",
        "{{/Front}}",
        "{{#Front}}x{{/Back}}",
        "{{#Nope}}{{/Nope}}",
    ):
        with pytest.raises(RenderError) as info:
            R.render(note(), notetype(bad), 0)
        assert info.value.code == "E_TEMPLATE"
    with pytest.raises(RenderError, match="no field called 'Nope'"):
        R.render(note(Extra="x"), notetype("{{#Extra}}{{Nope}}{{/Extra}}"), 0)


def test_empty_question_is_reported_not_raised() -> None:
    empty = note(Front="<br>")
    nt = notetype("{{Front}}")
    assert R.render(empty, nt, 0).question_html == "<br>"
    assert question_is_empty(empty, nt, 0)
    assert not question_is_empty(note(), nt, 0)


def test_cloze_card_numbers_hints_and_missing_number() -> None:
    cloze = notetype("{{cloze:Front}}", "{{cloze:Front}}<br>{{Back}}", kind="cloze")
    text = "A {{c1::one::hint}} {{c2::two}} {{c1::uno}}"
    first = R.render(note(Front=text), cloze, 0)
    assert first.question_html.count('class="cloze"') == 2 and "[hint]" in first.question_html
    assert 'class="cloze-inactive" data-ordinal="2">two' in first.question_html
    assert 'class="cloze" data-ordinal="1">one<' in first.answer_html
    assert first.card_ord == 0 and R.render(note(Front=text), cloze, 1).card_ord == 1
    for ord_ in (2, 500):
        with pytest.raises(RenderError) as info:
            R.render(note(Front=text), cloze, ord_)
        assert info.value.code == "E_ORD"


def test_filters_hint_text_unknown_and_ruby() -> None:
    qfmt = "{{hint:Extra}}|{{text:Front}}|{{foo:Back}}|{{furigana:Back}}"
    card = R.render(
        note(Front="<i>a</i> &amp; b", Back="漢字[かんじ]", Extra="why"), notetype(qfmt), 0
    )
    assert '<details class="hint"><summary class="hint">Extra</summary>' in card.question_html
    assert "|a & b|" in card.question_html
    assert "<ruby><rb>漢字</rb><rt>かんじ</rt></ruby>" in card.question_html
    assert card.warnings == ("unknown_filter:foo",)


def test_type_in_answer_input_and_expected_text() -> None:
    nt = notetype("{{Front}}{{type:Back}}", "{{Front}}<hr id=answer>{{type:Back}}")
    card = R.render(note(Back="<i>Se</i>oul<br>&amp; x"), nt, 0)
    assert card.question_html.count('<input type="text" id="typeans"') == 1
    assert "[[type" not in card.answer_html
    assert '<code id="typeans">Seoul &amp; x</code>' in card.answer_html
    cloze = notetype("{{type:cloze:Front}}", "{{type:cloze:Front}}", kind="cloze")
    c2 = R.render(note(Front="{{c1::a}} {{c2::b}}"), cloze, 1)
    assert '<code id="typeans">b</code>' in c2.answer_html


def test_media_refs_are_rewritten_and_checked() -> None:
    front = (
        '<img src="a%20b.png"> [sound:s.mp3] [sound:v.mp4] <img src="a%20b.png">'
        '<img src="../etc/passwd"><img src="%2e%2e%2fx.png"><img src="https://evil.test/x.png">'
        '<img src="data:image/png;base64,AAAA"><video src="clip.webm" poster="p.jpg"></video>'
    )
    nt = notetype("{{Front}}", css='.card{background:url("bg.png")} @font-face{src:url(_f.ttf)}')
    card = R.render(note(Front=front), nt, 0, media_base="/media/")
    html = card.question_html
    assert '<img src="/media/a%20b.png">' in html
    assert 'src="/media/s.mp3"' in html and "<video" in html and 'src="/media/v.mp4"' in html
    assert "passwd" not in html and "evil.test" not in html and "x.png" not in html
    assert 'src="data:image/png;base64,AAAA"' in html
    assert card.media_refs == (
        "a b.png",
        "s.mp3",
        "v.mp4",
        "clip.webm",
        "p.jpg",
        "bg.png",
        "_f.ttf",
    )
    assert 'url("/media/bg.png")' in card.css
    assert {"unsafe_media_ref", "external_resource_blocked"} <= set(card.warnings)


def test_untrusted_html_is_reduced_to_the_allowlist() -> None:
    evil = (
        '<script>alert(1)</script><b onclick="x()">bold</b><a href="javascript:alert(1)">l</a>'
        '<a href=" JaVa\nscript:alert(1)">m</a><a href="https://ok.test/">ok</a>'
        '<iframe src="https://evil.test"></iframe><form action="https://evil.test">'
        "<input name=a><button>go</button></form><svg onload=alert(1)><script>1</script></svg>"
        '<p style="background:url(https://evil.test/a.png);color:red">x</p><style>@import "x.css";'
        "p{color:blue}</style><img src=x.png onerror=alert(1)>&lt;b&gt;<!-- c -->"
        "<p style=\"background:image-set('b.png' 1x)\">y</p>"
    )
    html = R.render(note(Front=evil), notetype("{{Front}}"), 0).question_html
    lowered = html.lower()
    for bad in ("<script", "onclick", "onerror", "javascript", "<iframe", "<form", "<input"):
        assert bad not in lowered
    for bad in ("<button", "<svg", "evil.test", "image-set", "@import", "<!--"):
        assert bad not in lowered
    for good in ("<b>bold</b>", 'href="https://ok.test/"', "color:red", "p{color:blue}"):
        assert good in html
    assert '<img src="/media/x.png">' in html and "&lt;b&gt;" in html
    css = R.render(note(), notetype("x", css="</style><script>alert(1)</script>"), 0).css
    assert "<" not in css


def test_size_and_amplification_limits() -> None:
    nt = notetype("{{Front}}")
    with pytest.raises(RenderError) as info:
        R.render(note(Front="x" * 1_000_001), nt, 0)
    assert info.value.code == "E_LIMIT"
    big = note(Front="x" * 400_000)
    with pytest.raises(RenderError) as info:
        R.render(big, notetype("{{Front}}" * 20), 0)
    assert info.value.code == "E_LIMIT"
    deep = "{{#Front}}" * 80 + "x" + "{{/Front}}" * 80
    with pytest.raises(RenderError) as info:
        R.render(note(), notetype(deep), 0)
    assert info.value.code == "E_LIMIT"
    # Unclosed openers must stay fast.
    assert R.render(note(Front="{{c1::" * 5000 + "\\(" * 5000), notetype("{{Front}}"), 0)


def test_hostile_unclosed_openers_and_repeated_specials_stay_fast() -> None:
    # Each of these took minutes with the stock HTML parser and the first regex scans.
    started = time.monotonic()
    for hostile in ("<a " * 300_000, "<!--x>" * 150_000, "<![CDATA[x>" * 90_000):
        assert R.render(note(Front=hostile), notetype("{{Front}}"), 0)
    for hostile in ("[sound:" * 140_000, "[[type:" * 140_000, "[[type:Front]]" * 70_000):
        try:
            R.render(note(Front=hostile), notetype("{{Front}}{{type:Front}}"), 0)
        except RenderError as error:
            assert error.code == "E_LIMIT"
    assert time.monotonic() - started < 30
