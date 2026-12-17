"""Exit check 10 (security part), in process with the Starlette TestClient.

Not covered here (needs a browser, see plan v2 7.6 exit check 10): a card script cannot reach
its parent page or the network. Only the headers and the iframe attributes that cause this are
checked.
"""

from __future__ import annotations

import logging
import re

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from web_constants import ORIGIN, PORT

from sunreeview.web.app import create_app
from sunreeview.web.security import (
    APP_CSP,
    CARD_CSP,
    validate_bind_host,
)

JSON = {"Content-Type": "application/json"}


@pytest.mark.parametrize("host", ["0.0.0.0", "localhost"])
def test_create_app_refuses_any_other_bind_address(host: str) -> None:
    with pytest.raises(ValueError):
        create_app(port=PORT, host=host)
    with pytest.raises(ValueError):
        validate_bind_host(host)


@pytest.mark.parametrize("host", ["evil.example"])
def test_wrong_host_is_403(anon: TestClient, host: str) -> None:
    for path in ("/health", "/", "/card"):
        assert anon.get(path, headers={"Host": host}).status_code == 403


def test_launch_value_is_exchanged_for_a_cookie(app, anon: TestClient) -> None:
    tokens = app.state.policy.tokens
    launch = tokens.launch_value
    response = anon.get(f"/?launch={launch}", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{app.state.policy.cookie_name}=")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert launch not in cookie  # the cookie is not the launch value
    assert tokens.launch_value is None  # spent
    assert anon.get("/").status_code == 200  # the cookie works


def test_launch_value_cannot_be_reused(app) -> None:
    launch = app.state.policy.tokens.launch_value
    with TestClient(app, base_url=ORIGIN) as first, TestClient(app, base_url=ORIGIN) as second:
        assert first.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        assert first.get(f"/?launch={launch}", follow_redirects=False).status_code == 401
        assert second.get(f"/?launch={launch}", follow_redirects=False).status_code == 401
        assert second.get("/").status_code == 401  # the failed reuse gave no cookie


def test_launch_exchange_cannot_redirect_off_site(app) -> None:
    """Call the ASGI app with a raw path that starts with two slashes."""
    import asyncio

    launch = app.state.policy.tokens.launch_value
    sent: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "//evil.example/x",
        "raw_path": b"//evil.example/x",
        "query_string": f"launch={launch}".encode(),
        "headers": [(b"host", f"127.0.0.1:{PORT}".encode())],
    }
    asyncio.run(app(scope, receive, send))
    start = sent[0]
    assert start["status"] == 303
    location = dict(start["headers"])[b"location"].decode()
    assert location == "/evil.example/x"


@pytest.mark.parametrize("origin", ["http://evil.example"])
def test_foreign_origin_is_403(client: TestClient, origin: str) -> None:
    response = client.post("/api/probe", json={}, headers={"Origin": origin})
    assert response.status_code == 403


def test_chunked_body_over_the_cap_is_413(client: TestClient) -> None:
    def chunks():
        for _ in range(10):
            yield b"x" * 200

    response = client.post("/api/probe", content=chunks(), headers={**JSON, "Origin": ORIGIN})
    assert response.status_code == 413


def test_card_response_has_the_strict_csp(client: TestClient) -> None:
    response = client.get("/card/content/sample")
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert csp == CARD_CSP
    directives = {d.split()[0]: d.split()[1:] for d in csp.split("; ")}
    assert directives["default-src"] == ["'none'"]
    assert directives["connect-src"] == ["'none'"]
    assert directives["frame-src"] == ["'none'"]
    assert directives["form-action"] == ["'none'"]
    assert directives["object-src"] == ["'none'"]
    assert directives["frame-ancestors"] == ["'self'"]
    assert "sandbox" in directives
    assert "allow-same-origin" not in directives["sandbox"]
    for forbidden in ("*", "http:", "https:", "'unsafe-eval'"):
        assert forbidden not in csp.replace("default-src 'none'", "")
    assert response.headers["x-content-type-options"] == "nosniff"


def test_card_page_embeds_a_sandboxed_iframe(client: TestClient) -> None:
    response = client.get("/card")
    assert response.status_code == 200
    html = response.text
    frame = re.search(r"<iframe[^>]*>", html)
    assert frame is not None
    tag = frame.group(0)
    sandbox = re.search(r'sandbox="([^"]*)"', tag)
    assert sandbox is not None
    tokens = sandbox.group(1).split()
    assert "allow-same-origin" not in tokens  # keeps the card origin opaque
    assert "allow-top-navigation" not in tokens
    assert "allow-forms" not in tokens
    assert "/card/content/sample" in tag
    assert response.headers["content-security-policy"] == APP_CSP
    assert "frame-ancestors 'none'" in APP_CSP


@pytest.mark.parametrize("path", ["/media/%2e%2e/secret.txt", "/media//etc/passwd"])
def test_unsafe_media_paths_are_refused(client: TestClient, path: str) -> None:
    assert client.get(path).status_code in (403, 404)


def test_tokens_never_reach_the_log(app, caplog: pytest.LogCaptureFixture) -> None:
    tokens = app.state.policy.tokens
    launch = tokens.launch_value
    session = tokens.session_cookie_value()
    caplog.set_level(logging.DEBUG)
    with TestClient(app, base_url=ORIGIN) as c:
        c.get(f"/?launch={launch}x")  # wrong launch value in the query
        c.get(f"/?launch={launch}", follow_redirects=False)  # right one
        c.get(f"/?launch={launch}", follow_redirects=False)  # reuse
        c.get("/", headers={"Host": "evil.example"})
        c.post("/api/probe", json={}, headers={"Origin": "http://evil.example"})
        c.get("/media/%2e%2e/x")
        c.cookies.set(app.state.policy.cookie_name, session)
        c.get("/card?launch=zzz")
        c.get("/media/%2e%2e/x")
        c.post("/api/probe", json={}, headers={"Origin": "http://evil.example"})
    # Only the server's own records count; the test client (httpx) logs its URLs itself.
    server_records = [r for r in caplog.records if r.name == "sunreeview.web"]
    assert server_records, "rejections should be logged"
    text = "\n".join(r.getMessage() for r in server_records)
    assert launch not in text
    assert session not in text
    assert tokens.session_cookie_value() not in text


def test_websocket_is_refused(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass


def test_a_secret_in_the_path_is_scrubbed_from_the_log(
    app, anon: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    tokens = app.state.policy.tokens
    launch = tokens.launch_value
    session = tokens.session_cookie_value()
    caplog.set_level(logging.DEBUG)
    anon.get(f"/{launch}/{session}")
    text = "\n".join(r.getMessage() for r in caplog.records if r.name == "sunreeview.web")
    assert text
    assert launch not in text
    assert session not in text
    assert "[redacted]" in text
