"""Scenario: the screens served to the browser keep their accessibility and consent wording.

The checks read the pages and scripts exactly as the web app serves them, so they notice when
a screen again claims something the consent text contradicts, or loses a translated name.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient

from sunreeview.web.app import create_app

PORT = 50377
ORIGIN = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(port=PORT)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield client


def dictionary_keys(script: str, lang: str) -> set[str]:
    start = script.index(f"{lang}: {{")
    other = "en" if lang == "ko" else "ko"
    end = script.find(f"{other}: {{", start)
    return set(re.findall(r'"([A-Za-z0-9_.]+)":', script[start : end if end > 0 else None]))


def test_login_text_matches_the_consent_and_ops_names_follow_the_language(
    client: TestClient,
) -> None:
    sync_js = client.get("/static/sync.js").text
    # The consent screen says public_repo can write to public repositories; the login screen
    # must not promise the opposite.
    assert "접근하지 않습니다" not in sync_js
    assert "does not access your GitHub repositories" not in sync_js
    assert "consent.public.l4" in sync_js
    # A status card that is rebuilt on each poll is not a live region.
    sync_html = client.get("/static/sync.html").text
    assert re.search(r'id="status-card"[^>]*aria-live', sync_html) is None
    assert 'id="status-live"' in sync_html

    ops_html = client.get("/static/ops.html").text
    ops_js = client.get("/static/ops.js").text
    labels = re.findall(r'data-i18n-label="([^"]+)"', ops_html)
    assert sorted(labels) == ["region.dispatch", "region.joincode"]
    for lang in ("ko", "en"):
        keys = dictionary_keys(ops_js, lang)
        assert set(labels) <= keys and {"table.show", "chart.summary", "rec.failed"} <= keys
    assert dictionary_keys(ops_js, "ko") == dictionary_keys(ops_js, "en")
