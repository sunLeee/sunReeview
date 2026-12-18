"""Scenario lane 'syncui': the sync, consent and login screen API over the demo backend.

Real app, real middleware (launch value, session cookie, Origin rule), httpx through the
Starlette test client. The demo backend is the in-memory ``DemoSyncBackend``.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient

from sunreeview.web.app import create_app
from sunreeview.web.demo_sync import CONSENT_ITEMS, DemoSyncBackend

PORT = 50321
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN}


def open_client(sync_backend: DemoSyncBackend | None) -> Iterator[TestClient]:
    app = create_app(port=PORT, sync_backend=sync_backend)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield client


@pytest.fixture
def client() -> Iterator[TestClient]:
    yield from open_client(DemoSyncBackend(approve_after=2, sync_delay=0))


@pytest.fixture
def bare_client() -> Iterator[TestClient]:
    yield from open_client(None)


def post(client: TestClient, path: str, body: dict | None = None):
    return (
        client.post(path, json=body, headers=JSON)
        if body is not None
        else client.post(path, headers=JSON)
    )


def state(client: TestClient) -> str:
    return client.get("/api/sync/status").json()["state"]


def test_login_consent_enable_and_sync_walk_through_the_states(client: TestClient) -> None:
    assert state(client) == "logged_out"
    start = post(client, "/api/sync/login/start").json()
    assert start["user_code"] and start["verification_uri"].startswith("https://")
    assert {"interval", "expires_in"} <= set(start)

    polls = [client.get("/api/sync/login/poll").json()["status"] for _ in range(3)]
    assert polls == ["pending", "pending", "ok"]
    assert state(client) == "needs_consent"

    text = client.get("/api/sync/consent").json()
    assert text["items"] == CONSENT_ITEMS and len(text["items"]) == 9
    assert text["sample_line"].startswith('{"v":1,') and text["version"]

    # Fewer than nine items is refused; all nine turn sync on.
    refused = post(client, "/api/sync/consent", {"items": text["items"][:8]})
    assert refused.status_code == 409 and refused.json()["code"] == "E_CONSENT"
    granted = post(client, "/api/sync/consent", {"items": text["items"]}).json()
    assert granted["state"] == "sync_on" and granted["epoch"] == 1

    # Turning sync off seals the waiting lines; a send is refused with E_SYNC_OFF.
    waiting = granted["pending_lines"]
    off = post(client, "/api/sync/enable", {"enabled": False}).json()
    assert off["state"] == "sync_off" and off["sealed_lines"] == waiting
    assert post(client, "/api/sync/now").json()["code"] == "E_SYNC_OFF"

    # Turning it on again raises the epoch (contract 10.3) and the next send works.
    on = post(client, "/api/sync/enable", {"enabled": True}).json()
    assert on["state"] == "sync_on" and on["epoch"] == 2
    post(client, "/api/sync/demo", {"scenario": "more_lines"})
    result = post(client, "/api/sync/now").json()
    assert result["sent_lines"] == 25 and result["merged"] in {"done", "queued", "pending"}
    done = client.get("/api/sync/status").json()
    assert done["pending_lines"] == 0 and done["last_sync_at"] and done["error"] is None

    # Erasure needs an explicit confirm, then the screen reads K4 and K5.
    assert post(client, "/api/sync/erasure", {}).status_code == 400
    assert post(client, "/api/sync/erasure", {"confirm": True}).json()["state"] == (
        "erasure_requested"
    )
    post(client, "/api/sync/demo", {"scenario": "erase_done"})
    assert state(client) == "erased"


def test_sync_without_consent_is_a_structured_error_and_faults_are_shown(
    client: TestClient,
) -> None:
    # Not logged in: structured error, not a crash.
    early = post(client, "/api/sync/now")
    assert early.status_code == 409 and early.json()["code"] == "E_AUTH"

    post(client, "/api/sync/login/start")
    for _ in range(3):
        client.get("/api/sync/login/poll")
    denied = post(client, "/api/sync/now")
    body = denied.json()
    assert denied.status_code == 409
    assert body["code"] == "E_CONSENT" and body["error"] == "E_CONSENT" and body["message"]
    assert state(client) == "needs_consent"

    # Wrong request shapes are 400 with a structured body, not 500.
    assert post(client, "/api/sync/enable", {"enabled": "yes"}).json()["code"] == "bad_request"
    assert post(client, "/api/sync/consent", {"items": "all"}).status_code == 400
    # The Origin rule of the middleware still applies.
    assert (
        client.post("/api/sync/now", headers={"Origin": "http://evil.example"}).status_code == 403
    )

    post(client, "/api/sync/consent", {"items": CONSENT_ITEMS})
    post(client, "/api/sync/demo", {"scenario": "offline"})
    offline = post(client, "/api/sync/now")
    assert offline.status_code == 503 and offline.json()["code"] == "E_OFFLINE"
    status = client.get("/api/sync/status").json()
    assert status["online"] is False and status["error"]["code"] == "E_OFFLINE"

    post(client, "/api/sync/demo", {"scenario": "reset"})
    post(client, "/api/sync/demo", {"scenario": "reject"})
    rejected = post(client, "/api/sync/now")
    assert rejected.status_code == 422 and rejected.json()["detail"]["line"] == 12

    post(client, "/api/sync/demo", {"scenario": "reset"})
    post(client, "/api/sync/demo", {"scenario": "relogin"})
    assert post(client, "/api/sync/now").json()["code"] == "E_AUTH"
    assert state(client) == "relogin_required"


def test_no_backend_answers_501_on_every_sync_route_and_the_page_still_loads(
    bare_client: TestClient,
) -> None:
    for path in ("/api/sync/status", "/api/sync/login/poll", "/api/sync/consent"):
        response = bare_client.get(path)
        assert response.status_code == 501 and response.json()["code"] == "sync_unavailable"
    for path in (
        "/api/sync/login/start",
        "/api/sync/consent",
        "/api/sync/enable",
        "/api/sync/now",
        "/api/sync/erasure",
        "/api/sync/logout",
    ):
        response = bare_client.post(path, json={}, headers=JSON)
        assert response.status_code == 501, path
        assert set(response.json()) >= {"code", "message"}
    # The page is static: it loads and its CSP forbids inline script.
    page = bare_client.get("/static/sync.html")
    assert page.status_code == 200 and "<script>" not in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert bare_client.get("/api/sync/demo").status_code in {404, 405}


def test_screen_script_carries_the_merge_delay_hint_in_both_languages(
    client: TestClient,
) -> None:
    """The sync screen ships the 40 minute hint in ko and en."""
    script = client.get("/static/sync.js").text
    assert "검증과 병합은 GitHub 사정으로 40분 이상 걸릴 수 있습니다." in script
    assert "Validation and merging can take 40 minutes or more" in script
