"""The reviewer action routes (undo, bury, suspend, mark, flag, forget, set due, card info)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient
from web_constants import ORIGIN, PORT

from sunreeview.web.app import create_app
from sunreeview.web.backend import NothingToUndoError
from sunreeview.web.demo_actions import DemoActionsBackend
from sunreeview.web.demo_backend import DemoBackend

JSON_HEADERS = {"Origin": ORIGIN, "Content-Type": "application/json"}


def _client(backend) -> Iterator[TestClient]:
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as c:
        launch = app.state.policy.tokens.launch_value
        assert c.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield c


@pytest.fixture
def api() -> Iterator[TestClient]:
    yield from _client(DemoActionsBackend())


def _post(client: TestClient, name: str, body: dict):
    return client.post(f"/api/study/{name}", json=body, headers=JSON_HEADERS)


def test_bury_hides_the_card_and_undo_brings_it_back(api: TestClient) -> None:
    first = api.get("/api/study/next").json()["card"]
    reply = _post(api, "bury", {"card_id": first["card_id"], "scope": "card"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["action"] == "bury" and body["next"]["card"]["card_id"] != first["card_id"]
    assert "question_url" in body["next"]["card"]

    undone = _post(api, "undo", {}).json()
    assert undone["undone"] == "bury" and undone["next"]["card"]["card_id"] == first["card_id"]


def test_undo_takes_back_an_answer_and_reports_an_empty_history(api: TestClient) -> None:
    assert _post(api, "undo", {}).json()["error"] == "nothing_to_undo"
    card = api.get("/api/study/next").json()["card"]
    answer = {"card_id": card["card_id"], "rating": 3, "ms": 900, "card_token": card["card_token"]}
    assert api.post("/api/study/answer", json=answer, headers=JSON_HEADERS).status_code == 200
    undone = _post(api, "undo", {})
    assert undone.status_code == 200 and undone.json()["undone"] == "answer"
    assert undone.json()["next"]["card"]["card_id"] == card["card_id"]
    # The earlier token works again after the undo.
    assert api.post("/api/study/answer", json=answer, headers=JSON_HEADERS).status_code == 200


def test_mark_flag_and_card_info_show_the_state(api: TestClient) -> None:
    card = api.get("/api/study/next").json()["card"]
    cid = card["card_id"]
    assert _post(api, "mark", {"card_id": cid}).json()["marked"] is True
    assert _post(api, "flag", {"card_id": cid, "flag": 3}).json()["flag"] == 3
    info = api.get("/api/study/card_info", params={"card_id": cid}).json()
    assert info["marked"] is True and info["flag"] == 3 and info["state"] in {"new", "review"}
    assert set(info) >= {"deck_name", "reps", "lapses", "interval_label", "reviews"}
    assert _post(api, "flag", {"card_id": cid, "flag": 0}).json()["flag"] == 0


def test_forget_and_set_due_move_the_card_in_the_queue(api: TestClient) -> None:
    cid = api.get("/api/study/next").json()["card"]["card_id"]
    later = _post(api, "set_due", {"card_id": cid, "spec": "5!"})
    assert later.status_code == 200
    assert later.json()["next"]["card"]["card_id"] != cid
    assert api.get("/api/study/card_info", params={"card_id": cid}).json()["interval_label"] == "5d"
    assert _post(api, "forget", {"card_id": cid}).status_code == 200
    assert api.get("/api/study/card_info", params={"card_id": cid}).json()["state"] == "new"


def test_bad_bodies_are_refused_before_the_backend(api: TestClient) -> None:
    cid = api.get("/api/study/next").json()["card"]["card_id"]
    bad = [
        ("bury", {"card_id": cid, "scope": "deck"}),
        ("bury", {"card_id": "../x", "scope": "card"}),
        ("flag", {"card_id": cid, "flag": 8}),
        ("flag", {"card_id": cid, "flag": True}),
        ("set_due", {"card_id": cid, "spec": "soon"}),
        ("mark", {"card_id": cid, "extra": 1}),
    ]
    for name, body in bad:
        reply = _post(api, name, body)
        assert reply.status_code == 400 and reply.json()["error"] == "bad_request", (name, body)
    assert api.get("/api/study/card_info").status_code == 400


def test_a_backend_without_actions_answers_501() -> None:
    for client in _client(DemoBackend()):
        cid = client.get("/api/study/next").json()["card"]["card_id"]
        posts = {
            "undo": {},
            "bury": {"card_id": cid, "scope": "card"},
            "mark": {"card_id": cid},
            "set_due": {"card_id": cid, "spec": "1"},
        }
        for name, body in posts.items():
            reply = _post(client, name, body)
            assert reply.status_code == 501, name
            assert reply.json()["error"] == "not_implemented" and reply.json()["message"]
        info = client.get("/api/study/card_info", params={"card_id": cid})
        assert info.status_code == 501


def test_suspending_a_note_takes_all_its_cloze_cards_out_of_the_queue() -> None:
    backend = DemoActionsBackend()
    deck = backend.list_decks()[1].deck_id
    before = backend.list_decks()[1].counts
    card = backend.next_card(deck).card
    assert card is not None
    outcome = backend.suspend(card.card_id, scope="note")
    after = backend.list_decks()[1].counts
    assert outcome.affected >= 1
    assert after.new + after.review == before.new + before.review - outcome.affected
    backend.undo()
    assert backend.list_decks()[1].counts == before
    with pytest.raises(NothingToUndoError):
        backend.undo()
