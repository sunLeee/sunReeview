"""Fixtures for the web security tests. No test here opens a window or a real server."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from web_constants import ORIGIN, PORT

from sunreeview.web.app import create_app
from sunreeview.web.security import TokenStore


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def media_dir(tmp_path: Path) -> Path:
    root = tmp_path / "media"
    root.mkdir()
    (root / "a.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    return root


@pytest.fixture
def app(media_dir: Path, clock: FakeClock):
    tokens = TokenStore(launch_ttl=60.0, clock=clock)
    return create_app(port=PORT, media_dir=media_dir, max_body_bytes=1024, tokens=tokens)


@pytest.fixture
def anon(app) -> Iterator[TestClient]:
    """A client without a session cookie."""
    with TestClient(app, base_url=ORIGIN) as client:
        yield client


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    """A client that already traded the launch value for the session cookie."""
    with TestClient(app, base_url=ORIGIN) as c:
        launch = app.state.policy.tokens.launch_value
        response = c.get(f"/?launch={launch}", follow_redirects=False)
        assert response.status_code == 303
        yield c


@pytest.fixture(autouse=True)
def _english_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Messages are compared in English whatever the developer's environment says."""
    monkeypatch.delenv("SUNREEVIEW_LOCALE", raising=False)
