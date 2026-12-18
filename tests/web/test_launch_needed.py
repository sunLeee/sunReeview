"""Scenario checks: a bare address gets a guide page, the API keeps its JSON refusal."""

from __future__ import annotations

from starlette.testclient import TestClient

BROWSER_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"


def test_browser_without_cookie_gets_the_guide_page(app, anon: TestClient) -> None:
    secrets = app.state.policy.tokens.secret_values()
    page = anon.get("/", headers={"Accept": BROWSER_ACCEPT})
    assert page.status_code == 401
    assert page.headers["content-type"].startswith("text/html")
    assert "앱 창에서만 열립니다" in page.text
    assert "only opens inside the sunReeview app window" in page.text
    assert "<script" not in page.text
    assert not any(secret in page.text for secret in secrets)
    assert "/static/launch-needed.css" in page.text
    # The page styles itself without a cookie.
    assert anon.get("/static/launch-needed.css").status_code == 200

    # The same request that wants JSON (fetch, curl) keeps the JSON refusal.
    data = anon.get("/", headers={"Accept": "application/json"})
    assert data.status_code == 401
    assert data.json()["error"] == "token_required"


def test_api_path_stays_json_even_when_html_is_accepted(anon: TestClient) -> None:
    for accept in ("application/json", BROWSER_ACCEPT):
        response = anon.get("/api/decks", headers={"Accept": accept})
        assert response.status_code == 401
        assert response.headers["content-type"].startswith("application/json")
        assert response.json()["error"] == "token_required"
    # A spent launch address typed into a browser gets the page too, never JSON.
    reused = anon.get("/?launch=wrong", headers={"Accept": BROWSER_ACCEPT})
    assert reused.status_code == 401
    assert reused.headers["content-type"].startswith("text/html")


def test_launch_exchange_moves_on_by_itself_for_a_browser(app, anon: TestClient) -> None:
    """A browser gets a page that refreshes to ``/``; a program keeps the plain 303."""
    tokens = app.state.policy.tokens
    first = tokens.launch_value
    page = anon.get(f"/?launch={first}", headers={"Accept": BROWSER_ACCEPT}, follow_redirects=False)
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert 'http-equiv="refresh" content="0;url=/"' in page.text
    assert "<script" not in page.text and first not in page.text
    assert "samesite=strict" in page.headers["set-cookie"].lower()
    assert page.headers["referrer-policy"] == "no-referrer"

    tokens.reissue_launch()
    plain = anon.get(f"/?launch={tokens.launch_value}", follow_redirects=False)
    assert plain.status_code == 303 and plain.headers["location"] == "/"
