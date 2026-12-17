"""The study JSON API, the card frames and the upload route, end to end on the demo backend."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from web_constants import ORIGIN, PORT

from sunreeview.web.app import create_app
from sunreeview.web.demo_backend import DemoBackend
from sunreeview.web.security import CARD_CSP

JSON_HEADERS = {"Origin": ORIGIN, "Content-Type": "application/json"}
UPLOAD_CAP = 4096


def _client_for(app) -> Iterator[TestClient]:
    with TestClient(app, base_url=ORIGIN) as c:
        launch = app.state.policy.tokens.launch_value
        assert c.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield c


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(port=PORT, backend=DemoBackend(), max_upload_bytes=UPLOAD_CAP)
    yield from _client_for(app)


def _answer(client: TestClient, card: dict, rating: int = 3, **override):
    body = {
        "card_id": card["card_id"],
        "rating": rating,
        "ms": 1500,
        "card_token": card["card_token"],
        **override,
    }
    return client.post("/api/study/answer", json=body, headers=JSON_HEADERS)


def test_decks_and_next_card_follow_the_api_spec(api: TestClient) -> None:
    decks = api.get("/api/decks").json()["decks"]
    assert [d["name"] for d in decks] == ["Korean basics", "Cloze sample"]
    assert set(decks[0]) == {"deck_id", "name", "path", "counts", "total_cards", "next_due_label"}

    state = api.get("/api/study/next", params={"deck": decks[0]["deck_id"]}).json()
    card = state["card"]
    assert set(state) == {"card", "counts", "next_due_label"}
    assert set(card["intervals"]) == {"1", "2", "3", "4"}
    assert card["deck_id"] == decks[0]["deck_id"]
    # Asking again without an answer gives the same card.
    again = api.get("/api/study/next", params={"deck": decks[0]["deck_id"]}).json()["card"]
    assert again["card_id"] == card["card_id"]


def test_answer_writes_once_and_returns_the_next_state(api: TestClient) -> None:
    card = api.get("/api/study/next").json()["card"]
    first = _answer(api, card)
    assert first.status_code == 200
    body = first.json()
    assert body["rating"] == 3 and body["event_id"].startswith("d-")
    assert body["next"]["card"]["card_id"] != card["card_id"]
    assert "question_url" in body["next"]["card"]
    stale = _answer(api, card)
    assert stale.status_code == 409 and stale.json()["error"] == "stale_card"


@pytest.mark.parametrize(
    "override",
    [
        {"rating": True},
        {"rating": 5},
        {"ms": 3_600_001},
        {"card_id": "../../etc/passwd"},
        {"card_token": "x" * 129},
        {"extra": 1},
    ],
)
def test_bad_answer_bodies_are_400(api: TestClient, override: dict) -> None:
    card = api.get("/api/study/next").json()["card"]
    assert _answer(api, card, **override).status_code == 400


def test_unknown_deck_is_404_and_a_repeated_deck_key_is_400(api: TestClient) -> None:
    assert api.get("/api/study/next", params={"deck": "nope"}).status_code == 404
    assert api.get("/api/study/next?deck=a&deck=b").status_code == 400


def test_a_deck_can_be_studied_to_the_end(api: TestClient) -> None:
    deck = api.get("/api/decks").json()["decks"][1]["deck_id"]
    state = api.get("/api/study/next", params={"deck": deck}).json()
    seen = 0
    while state["card"] is not None and seen < 40:
        rating = 1 if seen == 0 else 3  # the Again card comes back once
        state = _answer(api, state["card"], rating).json()["next"]
        seen += 1
    assert state["card"] is None and state["counts"] == {"new": 0, "learn": 0, "review": 0}
    assert seen == 7  # 6 cloze cards plus the one Again


def test_card_frame_is_a_locked_down_document_and_the_page_has_no_card_html(
    api: TestClient,
) -> None:
    card = api.get("/api/study/next").json()["card"]
    frame = api.get(card["question_url"])
    assert frame.status_code == 200
    assert frame.headers["content-security-policy"] == CARD_CSP
    assert "Hello" in frame.text and "sunreeview-card-height" in frame.text
    assert api.get("/card/frame/unknown").status_code == 404
    page = api.get("/").text
    assert 'sandbox="allow-scripts"' in (Path("src/sunreeview/web/static/app.js").read_text())
    assert "allow-same-origin" not in page and "innerHTML" not in page


def test_a_hostile_card_cannot_break_out_of_the_frame_style(api: TestClient) -> None:
    class Hostile(DemoBackend):
        def next_card(self, deck_id=None):
            state = super().next_card(deck_id)
            evil = replace(state.card, css="</style><script>top.x=1</script>")
            return replace(state, card=evil)

    app = create_app(port=PORT, backend=Hostile())
    for client in _client_for(app):
        url = client.get("/api/study/next").json()["card"]["question_url"]
        text = client.get(url).text
        assert "</style><script>top.x" not in text


def test_import_by_path_and_its_errors(api: TestClient, tmp_path: Path) -> None:
    source = tmp_path / "words.csv"
    source.write_text("one,uno\ntwo,dos\n", encoding="utf-8")
    ok = api.post("/api/import", json={"path": str(source)}, headers=JSON_HEADERS)
    assert ok.status_code == 200 and ok.json()["notes_added"] == 2
    assert api.get("/api/decks").json()["decks"][-1]["name"] == "words"
    for path, status in [
        ("relative.csv", 400),
        ("file:///etc/hosts", 400),
        (str(tmp_path / "x"), 404),
    ]:
        reply = api.post("/api/import", json={"path": path}, headers=JSON_HEADERS)
        assert reply.status_code == status, path
    bad = tmp_path / "pic.png"
    bad.write_bytes(b"x")
    failed = api.post("/api/import", json={"path": str(bad)}, headers=JSON_HEADERS)
    assert failed.status_code == 422 and failed.json()["detail"]["code"] == "E_FORMAT"
    assert str(tmp_path) not in failed.text


def test_upload_has_its_own_cap_and_keeps_the_token_and_origin_checks(
    api: TestClient, app_without_cookie: TestClient
) -> None:
    data = b"cat,gato\n"
    headers = {"Origin": ORIGIN, "Content-Type": "application/octet-stream"}
    url = "/api/import/upload?name=../evil/pets.csv"
    before = set(Path(tempfile.gettempdir()).glob("sunreeview-upload-*"))
    ok = api.post(url, content=data, headers=headers)
    assert ok.status_code == 200 and ok.json()["decks"] == ["pets"]
    # Above the upload cap but far below the 200 MiB default: 413, by length and by stream.
    big = b"x" * (UPLOAD_CAP + 1)
    assert api.post(url, content=big, headers=headers).status_code == 413
    assert api.post(url, content=iter([big[:3000], big[3000:]]), headers=headers).status_code == 413
    # JSON routes keep the small cap, whatever the upload cap is.
    assert (
        api.post(
            "/api/study/answer", content=b"{" + b" " * 2_000_000, headers=JSON_HEADERS
        ).status_code
        == 413
    )
    # Token and Origin still apply, and only raw bytes are accepted.
    assert app_without_cookie.post(url, content=data, headers=headers).status_code == 401
    assert (
        api.post(url, content=data, headers={"Content-Type": headers["Content-Type"]}).status_code
        == 403
    )
    assert (
        api.post(
            url, content=data, headers={"Origin": ORIGIN, "Content-Type": "text/csv"}
        ).status_code
        == 415
    )
    assert set(Path(tempfile.gettempdir()).glob("sunreeview-upload-*")) == before


@pytest.fixture
def app_without_cookie() -> Iterator[TestClient]:
    app = create_app(port=PORT, backend=DemoBackend(), max_upload_bytes=UPLOAD_CAP)
    with TestClient(app, base_url=ORIGIN) as c:
        yield c


def test_start_page_static_files_and_media(api: TestClient) -> None:
    page = api.get("/")
    assert page.status_code == 200 and "/static/app.js" in page.text
    for name in ("app.js", "style.css", "i18n.js"):
        assert api.get(f"/static/{name}").status_code == 200
    assert api.get("/static/../server.py").status_code in (403, 404)
    assert api.get("/static/%2e%2e/server.py").status_code in (403, 404)
    assert api.get("/media/missing.png").status_code == 404
    assert api.get("/api/media/a%2Fb.png").status_code == 403


def test_icon_link_needs_no_cookie_and_static_files_keep_their_token_rule(
    api: TestClient, app_without_cookie: TestClient
) -> None:
    # The deck page links a data: URI icon. favicon.svg alone is public for the other pages;
    # every other file under /static/ stays behind the token.
    page = api.get("/").text
    assert 'rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in page
    assert app_without_cookie.get("/static/favicon.svg").status_code == 200
    assert app_without_cookie.get("/static/style.css").status_code == 401


def test_without_a_backend_the_api_says_503() -> None:
    app = create_app(port=PORT)
    for client in _client_for(app):
        assert client.get("/api/decks").status_code == 503
        assert client.get("/").status_code == 200
