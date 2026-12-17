"""The notes screen: static files, CSP contract and the rules that keep card HTML sandboxed."""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient
from web_constants import ORIGIN, PORT

from sunreeview.web.app import create_app
from sunreeview.web.demo_backend import DemoBackend
from sunreeview.web.study_api import STATIC_DIR


@pytest.fixture
def demo() -> Iterator[TestClient]:
    app = create_app(port=PORT, backend=DemoBackend())
    with TestClient(app, base_url=ORIGIN) as c:
        launch = app.state.policy.tokens.launch_value
        assert c.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield c


def test_notes_page_is_served_under_the_app_csp(demo: TestClient) -> None:
    page = demo.get("/static/notes.html")
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp
    for name in ("notes.js", "notes.css"):
        assert demo.get(f"/static/{name}").status_code == 200
    assert "/static/notes.html" in demo.get("/static/chrome.js").text  # the shared top bar links it


def test_notes_screen_keeps_the_csp_and_the_card_sandbox() -> None:
    html = (STATIC_DIR / "notes.html").read_text(encoding="utf-8")
    js = (STATIC_DIR / "notes.js").read_text(encoding="utf-8")
    # No inline script, no inline handler, no style attribute (the CSP forbids all three).
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert not re.search(r"\son[a-z]+\s*=", html)
    assert not re.search(r"\sstyle\s*=", html)
    assert not re.search(r"""setAttribute\(\s*["']style["']""", js)
    # Server and user text never goes in as HTML; no contenteditable; the card frame stays
    # sandboxed without allow-same-origin.
    assert ".innerHTML" not in js and "insertAdjacentHTML" not in js
    assert "contenteditable" not in (html + js).lower()
    assert 'sandbox: "allow-scripts"' in js and "allow-same-origin" not in js
