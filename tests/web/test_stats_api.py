"""Contract of the stats route: the keys of the 200 body and the 501 without an implementation."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient
from web_constants import ORIGIN, PORT

from sunreeview.web.app import create_app
from sunreeview.web.demo_backend import DemoBackend

TOP_KEYS = {
    "deck",
    "today",
    "daily",
    "streak",
    "heatmap",
    "buttons",
    "states",
    "forecast",
    "retention",
}
TODAY_KEYS = {
    "day",
    "answers",
    "new",
    "learn",
    "review",
    "passed",
    "judged",
    "accuracy",
    "ms_total",
    "ms_avg",
    "queue",
}


def _client(backend) -> Iterator[TestClient]:
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as c:
        launch = app.state.policy.tokens.launch_value
        assert c.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield c


@pytest.fixture
def demo() -> Iterator[TestClient]:
    yield from _client(DemoBackend())


@pytest.fixture
def plain() -> Iterator[TestClient]:
    """A study backend that does not implement ``StatsBackend``."""

    class PlainBackend(DemoBackend):
        pass

    yield from _client(PlainBackend())


def test_stats_returns_json_with_the_documented_keys(demo: TestClient) -> None:
    response = demo.get("/api/stats")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == TOP_KEYS and body["deck"] == "all"
    assert set(body["today"]) == TODAY_KEYS
    assert len(body["daily"]) == 30 and len(body["forecast"]) == 30
    assert len(body["heatmap"]["counts"]) == 84

    deck_id = demo.get("/api/decks").json()["decks"][0]["deck_id"]
    one = demo.get("/api/stats", params={"deck": deck_id}).json()
    assert set(one) == TOP_KEYS and one["deck"] == deck_id
    assert demo.get("/api/stats", params={"deck": "nope"}).status_code == 404
    assert demo.get("/stats").status_code == 200


def test_stats_is_501_without_an_implementation(plain: TestClient) -> None:
    response = plain.get("/api/stats")
    assert response.status_code == 501
    assert response.json()["error"] == "not_implemented"
