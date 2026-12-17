"""Scenario lane 'latex': a learner's cards with math are drawn, Anki tags and all.

L1 renders real cards through the renderer (Anki tags, entities, broken or unsafe TeX).
L2 fetches a card frame over HTTP and checks the KaTeX links, the CSP and the asset route.
"""

from __future__ import annotations

from dataclasses import replace

from starlette.testclient import TestClient

from sunreeview.render.engine import render_card
from sunreeview.render.types import CardTemplate, Field, Note, Notetype
from sunreeview.web.app import create_app
from sunreeview.web.demo_backend import DemoBackend
from sunreeview.web.security import CARD_CSP

PORT = 49161
ORIGIN = f"http://127.0.0.1:{PORT}"
BASIC = Notetype(
    "nt",
    "Basic",
    "standard",
    (Field("Front"), Field("Back")),
    (CardTemplate("c1", "{{Front}}", "{{FrontSide}}<hr id=answer>{{Back}}"),),
)


def _render(front: str, back: str = "") -> tuple[str, str, tuple[str, ...]]:
    note = Note("n" * 16, "nt", {"Front": front, "Back": back})
    card = render_card(note, BASIC, 0)
    return card.question_html, card.answer_html, card.warnings


def test_l1_anki_latex_tags_become_katex_delimiters_and_the_note_is_unchanged() -> None:
    front = "Pythagoras [$]a^2 &lt; b^2[/$] and [$$]\\frac{1}{2}<br>x[/$$]"
    back = "[latex]\\int_0^1 x^2dx[/latex] [LaTeX]text $a_1$ and $$b$$[/LaTeX] \\(<b>y</b>\\)"
    question, answer, warnings = _render(front, back)
    assert "\\(a^2 &lt; b^2\\)" in question  # entity kept, so the page script reads a "<"
    assert "\\[\\frac{1}{2}\nx\\]" in question
    assert "\\[\\int_0^1 x^2dx\\]" in answer
    assert "text \\(a_1\\) and \\[b\\]" in answer
    assert "\\(y\\)" in answer  # tags inside an existing span are removed
    assert "[$" not in question + answer and "[latex" not in answer.lower()
    assert warnings == ()

    # Packages, tikz and file access cannot become math: kept as written, with a warning.
    hostile = "[latex]\\usepackage{tikz}\\input{/etc/passwd}[/latex] [latex]\\write18{ls}[/latex]"
    question, _, warnings = _render(hostile)
    assert "[latex]\\usepackage{tikz}" in question and "\\write18" in question
    assert warnings == ("latex_not_rendered",)

    # An unclosed tag and a lone bracket stay text; the render still ends normally.
    question, _, warnings = _render("[$]no end and [latex] and [$$]")
    assert question.startswith("[$]no end") and warnings == ()


class MathDemo(DemoBackend):
    """The demo backend with one card whose side holds math and one that holds none."""

    def next_card(self, deck_id=None):
        state = super().next_card(deck_id)
        if state.card is None:
            return state
        math = "<div>\\(e^{i\\pi}+1=0\\) <span>\\ce{H2O}</span></div>"
        return replace(state, card=replace(state.card, question_html=math))


def _client() -> TestClient:
    app = create_app(port=PORT, backend=MathDemo())
    client = TestClient(app, base_url=ORIGIN)
    launch = app.state.policy.tokens.launch_value
    assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
    return client


def test_l2_a_math_card_frame_links_katex_and_allows_only_those_scripts() -> None:
    with _client() as client:
        card = client.get("/api/study/next").json()["card"]
        frame = client.get(card["question_url"])
        assert frame.status_code == 200
        for name in ("katex.min.css", "katex.min.js", "auto-render.min.js", "mhchem.min.js"):
            assert "/card/assets/katex/" in frame.text and name in frame.text
        assert "/card/assets/mathrender.js" in frame.text and "e^{i\\pi}+1=0" in frame.text
        csp = frame.headers["content-security-policy"]
        directives = dict(part.split(" ", 1) for part in csp.split("; "))
        assert directives["script-src"] == f"'unsafe-inline' {ORIGIN}/card/assets/"
        assert directives["connect-src"] == "'none'" and "sandbox allow-scripts" in csp
        assert "'unsafe-eval'" not in csp and "*" not in csp

        # The answer side holds no math here: the strict CSP stays, and no KaTeX is linked.
        answer = client.get(card["answer_url"])
        assert answer.headers["content-security-policy"] == CARD_CSP
        assert "katex" not in answer.text
        sample = client.get("/card/content/sample")
        assert sample.headers["content-security-policy"] == CARD_CSP


def test_l2_the_asset_route_is_open_for_katex_only_and_nothing_else_is() -> None:
    with TestClient(create_app(port=PORT, backend=MathDemo()), base_url=ORIGIN) as anon:
        # No cookie (like a sandboxed frame): the math files load, the app files do not.
        js = anon.get("/card/assets/katex/katex.min.js")
        assert js.status_code == 200 and js.headers["access-control-allow-origin"] == "*"
        font = anon.get("/card/assets/katex/fonts/KaTeX_Main-Regular.woff2")
        assert font.status_code == 200 and font.headers["content-type"] == "font/woff2"
        assert anon.get("/card/assets/mathrender.js").status_code == 200
        assert anon.get("/static/app.js").status_code == 401
        assert anon.get("/api/decks").status_code == 401
        # Only listed roots and file types; no way out of the folder; GET only.
        assert anon.get("/card/assets/app.js").status_code == 404
        assert anon.get("/card/assets/katex/LICENSE").status_code == 404
        assert anon.get("/card/assets/katex/../../app.js").status_code in (401, 403, 404)
        assert anon.get("/card/assets/katex/%2e%2e/%2e%2e/app.js").status_code in (401, 403, 404)
        post = anon.post("/card/assets/katex/katex.min.js", headers={"Origin": ORIGIN})
        assert post.status_code == 401
        bad_host = anon.get("/card/assets/katex/katex.min.js", headers={"Host": "evil.test"})
        assert bad_host.status_code == 403
