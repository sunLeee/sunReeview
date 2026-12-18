"""Scenario checks of the shared page chrome: style tokens and the public favicon."""

from __future__ import annotations

import re
from pathlib import Path

from starlette.testclient import TestClient

STATIC = Path(__file__).resolve().parents[2] / "src" / "sunreeview" / "web" / "static"


def test_every_css_variable_in_use_is_defined() -> None:
    """A var(--x) with no fallback must have a definition in some style sheet."""
    sheets = [p for p in STATIC.rglob("*.css") if "vendor" not in p.parts]
    defined: set[str] = set()
    used: dict[str, str] = {}
    for sheet in sheets:
        text = sheet.read_text(encoding="utf-8")
        defined |= set(re.findall(r"(--[\w-]+)\s*:", text))
        for name, comma in re.findall(r"var\(\s*(--[\w-]+)\s*(,)?", text):
            if not comma:
                used.setdefault(name, sheet.name)
    missing = {name: sheet for name, sheet in used.items() if name not in defined}
    assert missing == {}


def test_every_page_uses_the_shared_top_bar() -> None:
    """Each static page marks its header for chrome.js and loads it, so the menus stay equal."""
    # launch-needed.html is the public guide page for a bare address: no bar, no script.
    pages = sorted(p for p in STATIC.glob("*.html") if p.name != "launch-needed.html")
    assert len(pages) >= 6
    for page in pages:
        text = page.read_text(encoding="utf-8")
        # connection.js wraps fetch, so it must come before every script that calls fetch.
        assert text.index("/static/connection.js") < text.index("/static/chrome.js"), page.name
        assert re.search(r'<header class="topbar" id="topbar" data-chrome="\w+"', text), page.name
        assert "/static/chrome.js" in text, page.name
        assert 'class="ops-top"' not in text, page.name


def test_only_the_favicon_is_public(anon: TestClient) -> None:
    """The page icon is fetched without a cookie; every other static file still needs one."""
    icon = anon.get("/static/favicon.svg")
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/svg+xml")
    for path in ("/static/style.css", "/static/chrome.js", "/static/notes.html"):
        assert anon.get(path).status_code == 401
    assert anon.post("/static/favicon.svg").status_code in (401, 403, 405)


def test_streak_chip_is_not_in_the_top_bar() -> None:
    """The chip lives in the deck list and the study screen, so the shared bar stays on one line."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    bar = page[page.index('<header class="topbar"') : page.index("</header>")]
    assert "streak" not in bar
    assert "streakChip" in (STATIC / "app.js").read_text(encoding="utf-8")


def test_narrow_bar_hides_language_and_theme_choices() -> None:
    """Under 640px the bar drops the two selects; the settings dialog is the place for them."""
    script = (STATIC / "chrome.js").read_text(encoding="utf-8")
    assert script.count("data-chrome-pref") >= 2  # the marker on the box of each select
    sheet = (STATIC / "style.css").read_text(encoding="utf-8")
    block = re.search(r"@media \(max-width: 639\.98px\) \{(.*?)\n\}", sheet, re.DOTALL)
    assert block is not None
    assert "[data-chrome-pref] { display: none; }" in block.group(1)
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'name="lang"' in index and 'name="theme"' in index  # the dialog still has both
