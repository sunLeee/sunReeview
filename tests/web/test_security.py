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
    COOKIE_NAME,
    MEDIA_CSP,
    TokenStore,
    validate_bind_host,
)

JSON = {"Content-Type": "application/json"}


# --- bind address (requirement 1) -------------------------------------------------------


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "::1", "192.168.1.5", "localhost", ""])
def test_create_app_refuses_any_other_bind_address(host: str) -> None:
    with pytest.raises(ValueError):
        create_app(port=PORT, host=host)
    with pytest.raises(ValueError):
        validate_bind_host(host)


def test_loopback_is_accepted() -> None:
    assert validate_bind_host("127.0.0.1") == "127.0.0.1"
    create_app(port=PORT, host="127.0.0.1")


@pytest.mark.parametrize("port", [0, -1, 65536])
def test_create_app_needs_the_real_port(port: int) -> None:
    with pytest.raises(ValueError):
        create_app(port=port)


# --- Host check (requirement 4) ---------------------------------------------------------


def test_health_is_200_without_a_token(anon: TestClient) -> None:
    response = anon.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}  # one status value, nothing else


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        f"evil.example:{PORT}",
        "127.0.0.1",
        "localhost",
        "0.0.0.0:49152",
        "",
        "[::1]",
    ],
)
def test_wrong_host_is_403(anon: TestClient, host: str) -> None:
    for path in ("/health", "/", "/card"):
        assert anon.get(path, headers={"Host": host}).status_code == 403


def test_both_allowed_hosts_work(anon: TestClient) -> None:
    for host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"LOCALHOST:{PORT}"):
        assert anon.get("/health", headers={"Host": host}).status_code == 200


def test_wrong_host_wins_over_missing_token(anon: TestClient) -> None:
    assert anon.get("/", headers={"Host": "evil.example"}).status_code == 403


def test_other_port_in_host_is_403(anon: TestClient) -> None:
    assert anon.get("/health", headers={"Host": "127.0.0.1:1"}).status_code == 403


# --- token (requirement 3) --------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/card", "/card/content/sample", "/media/a.txt", "/nope"])
def test_request_without_token_is_401(anon: TestClient, path: str) -> None:
    assert anon.get(path).status_code == 401


def test_post_without_token_is_401_even_with_a_bad_origin(anon: TestClient) -> None:
    response = anon.post("/api/probe", json={}, headers={"Origin": "http://evil.example"})
    assert response.status_code == 401


def test_wrong_cookie_is_401(anon: TestClient) -> None:
    anon.cookies.set(COOKIE_NAME, "not-the-token")
    assert anon.get("/").status_code == 401


def test_launch_value_is_exchanged_for_a_cookie(app, anon: TestClient) -> None:
    tokens = app.state.policy.tokens
    launch = tokens.launch_value
    response = anon.get(f"/?launch={launch}", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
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


def test_wrong_launch_value_is_401_and_keeps_the_real_one_valid(app, anon: TestClient) -> None:
    assert anon.get("/?launch=wrong", follow_redirects=False).status_code == 401
    assert anon.get("/?launch=", follow_redirects=False).status_code == 401
    launch = app.state.policy.tokens.launch_value
    assert anon.get(f"/?launch={launch}", follow_redirects=False).status_code == 303


def test_launch_value_expires(app, clock, anon: TestClient) -> None:
    launch = app.state.policy.tokens.launch_value
    clock.now += 61.0
    assert anon.get(f"/?launch={launch}", follow_redirects=False).status_code == 401
    assert app.state.policy.tokens.launch_value is None


def test_launch_exchange_keeps_the_path_and_other_query(app, anon: TestClient) -> None:
    launch = app.state.policy.tokens.launch_value
    response = anon.get(f"/card?x=1&launch={launch}", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/card?x=1"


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


def test_launch_value_is_not_accepted_on_a_state_changing_request(app, anon: TestClient) -> None:
    launch = app.state.policy.tokens.launch_value
    response = anon.post(f"/api/probe?launch={launch}", json={}, headers={"Origin": ORIGIN})
    assert response.status_code == 401
    assert app.state.policy.tokens.launch_value == launch  # not spent


def test_tokens_differ_between_runs() -> None:
    first, second = TokenStore(), TokenStore()
    assert first.session_cookie_value() != second.session_cookie_value()
    assert first.launch_value != second.launch_value
    assert first.launch_value != first.session_cookie_value()
    assert len(first.session_cookie_value()) >= 32


def test_non_ascii_cookie_does_not_crash(anon: TestClient) -> None:
    cookie = f"{COOKIE_NAME}=t\u00f6ken".encode()
    assert anon.get("/", headers={"Cookie": cookie}).status_code == 401
    assert anon.get("/?launch=l%C3%A4unch", follow_redirects=False).status_code == 401


def test_websocket_is_refused(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass


# --- Origin (requirement 5) -------------------------------------------------------------


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "https://127.0.0.1:49152",
        "http://127.0.0.1:1",
        "http://localhost:49152",
        "http://127.0.0.1:49152.evil.example",
        "null",
        "",
    ],
)
def test_foreign_origin_is_403(client: TestClient, origin: str) -> None:
    response = client.post("/api/probe", json={}, headers={"Origin": origin})
    assert response.status_code == 403


def test_missing_origin_on_a_state_change_is_403(client: TestClient) -> None:
    assert client.post("/api/probe", json={}).status_code == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_every_state_changing_method_needs_the_origin(client: TestClient, method: str) -> None:
    response = client.request(method, "/api/probe", headers={"Origin": "http://evil.example"})
    assert response.status_code == 403


def test_own_origin_is_accepted(client: TestClient) -> None:
    response = client.post("/api/probe", json={"a": 1}, headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"received": 7}


def test_get_does_not_need_an_origin(client: TestClient) -> None:
    assert client.get("/", headers={"Origin": "http://evil.example"}).status_code == 200


# --- input limits (requirement 9) -------------------------------------------------------


def test_body_over_the_cap_is_413(client: TestClient) -> None:
    response = client.post("/api/probe", content=b"x" * 1025, headers={**JSON, "Origin": ORIGIN})
    assert response.status_code == 413


def test_body_at_the_cap_is_accepted(client: TestClient) -> None:
    response = client.post("/api/probe", content=b"x" * 1024, headers={**JSON, "Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"received": 1024}


def test_chunked_body_over_the_cap_is_413(client: TestClient) -> None:
    def chunks():
        for _ in range(10):
            yield b"x" * 200

    response = client.post("/api/probe", content=chunks(), headers={**JSON, "Origin": ORIGIN})
    assert response.status_code == 413


def test_non_json_body_is_415(client: TestClient) -> None:
    response = client.post(
        "/api/probe",
        content=b"a=1",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Origin": ORIGIN},
    )
    assert response.status_code == 415


def test_bad_content_length_is_400(client: TestClient) -> None:
    response = client.post(
        "/api/probe", content=b"{}", headers={**JSON, "Origin": ORIGIN, "Content-Length": "x1"}
    )
    # httpx may refuse to send a lying header; if it does the middleware is not reached.
    assert response.status_code in (400, 413)


# --- CSP and the sandboxed card frame (requirement 8, headers only) ---------------------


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


def test_every_response_has_the_default_headers(client: TestClient, anon: TestClient) -> None:
    for response in (client.get("/"), anon.get("/"), anon.get("/health"), client.get("/nope")):
        assert response.headers["content-security-policy"]
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"


# --- path safety (requirement 7) --------------------------------------------------------


def test_media_serves_a_file_with_a_locked_down_csp(client: TestClient) -> None:
    response = client.get("/media/a.txt")
    assert response.status_code == 200
    assert response.text == "hello"
    assert response.headers["content-security-policy"] == MEDIA_CSP


@pytest.mark.parametrize(
    "path",
    [
        "/media/%2e%2e/secret.txt",
        "/media/%2E%2E%2Fsecret.txt",
        "/media/a/../../secret.txt",
        "/media//etc/passwd",
        "/media/%2Fetc%2Fpasswd",
        "/media/..%5Csecret.txt",
        "/media/c:/windows/win.ini",
        "/media/a%00.txt",
    ],
)
def test_unsafe_media_paths_are_refused(client: TestClient, path: str) -> None:
    assert client.get(path).status_code in (403, 404)


def test_dotdot_is_403_not_a_leak(client: TestClient) -> None:
    response = client.get("/media/%2e%2e/secret.txt")
    assert response.status_code == 403
    assert "secret" not in response.text


def test_symlink_escape_is_refused(client: TestClient, media_dir) -> None:
    (media_dir / "link.txt").symlink_to(media_dir.parent / "secret.txt")
    (media_dir / "linkdir").symlink_to(media_dir.parent, target_is_directory=True)
    assert client.get("/media/link.txt").status_code == 403
    assert client.get("/media/linkdir/secret.txt").status_code == 403


def test_missing_media_is_404(client: TestClient) -> None:
    assert client.get("/media/none.txt").status_code == 404


def test_media_without_a_media_dir_is_404() -> None:
    app = create_app(port=PORT)
    with TestClient(app, base_url=ORIGIN) as c:
        c.get(f"/?launch={app.state.policy.tokens.launch_value}", follow_redirects=False)
        assert c.get("/media/a.txt").status_code == 404


# --- no token in logs (requirement 10) --------------------------------------------------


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
        c.cookies.set(COOKIE_NAME, session)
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


# --- body framing headers (review finding security-1) ------------------------------------


def _raw_post(app, headers: list[tuple[str, str]], chunks: list[bytes]) -> tuple[int, dict]:
    """Call the ASGI app directly, so headers that httpx would refuse can be sent."""
    import asyncio
    import json

    sent: list[dict] = []
    pending = [{"type": "http.request", "body": c, "more_body": True} for c in chunks]
    pending.append({"type": "http.request", "body": b"", "more_body": False})

    async def receive() -> dict:
        return pending.pop(0) if pending else {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        sent.append(message)

    cookie = f"{COOKIE_NAME}={app.state.policy.tokens.session_cookie_value()}"
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/probe",
        "raw_path": b"/api/probe",
        "query_string": b"",
        "headers": [
            (k.lower().encode(), v.encode())
            for k, v in [
                ("Host", f"127.0.0.1:{PORT}"),
                ("Cookie", cookie),
                ("Origin", ORIGIN),
                *headers,
            ]
        ],
    }
    asyncio.run(app(scope, receive, send))
    start = sent[0]
    body = b"".join(m.get("body", b"") for m in sent[1:])
    return start["status"], json.loads(body)


def test_content_length_zero_with_chunked_body_cannot_skip_the_json_rule(app) -> None:
    status, body = _raw_post(
        app,
        [
            ("Content-Type", "text/plain"),
            ("Content-Length", "0"),
            ("Transfer-Encoding", "chunked"),
        ],
        [b"0123456789"],
    )
    assert status == 400
    assert body["error"] == "conflicting_body_headers"


def test_content_length_with_transfer_encoding_is_400_even_for_json(app) -> None:
    status, body = _raw_post(
        app,
        [
            ("Content-Type", "application/json"),
            ("Content-Length", "2"),
            ("Transfer-Encoding", "chunked"),
        ],
        [b"{}"],
    )
    assert status == 400
    assert body["error"] == "conflicting_body_headers"


def test_chunked_body_without_content_length_still_needs_json(app) -> None:
    status, body = _raw_post(
        app, [("Content-Type", "text/plain"), ("Transfer-Encoding", "chunked")], [b"abc"]
    )
    assert status == 415
    assert body["error"] == "json_content_type_required"


def test_chunked_json_body_is_accepted(app) -> None:
    status, body = _raw_post(
        app, [("Content-Type", "application/json"), ("Transfer-Encoding", "chunked")], [b"{}"]
    )
    assert (status, body) == (200, {"received": 2})


def test_refusals_carry_a_catalog_message(anon: TestClient) -> None:
    from sunreeview import catalog

    body = anon.get("/api/probe").json()
    assert body == {"error": "token_required", "message": catalog.get("error.token_required")}
