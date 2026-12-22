"""Type-in cards: the frame announces its input and takes a focus request from the page."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import TZ, Clock
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.app import create_app
from sunreeview.web.study_api import STATIC_DIR

PORT = 49154
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN, "Content-Type": "application/json"}


def test_typed_answer_frame_announces_its_input_and_takes_a_focus_request(
    tmp_path: Path,
) -> None:
    """The question frame posts the type-in message and focuses on the page's request."""
    deck = tmp_path / "deck"
    deck.mkdir()
    (deck / "words.csv").write_text(
        "#notetype:Basic (type in the answer)\nhello,hola\n", encoding="utf-8"
    )
    backend = LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        done = client.post("/api/import", json={"path": str(deck)}, headers=JSON)
        assert done.status_code == 200, done.text
        card = client.get("/api/study/next").json()["card"]
        question = client.get(card["question_url"]).text
        answer = client.get(card["answer_url"]).text
    backend.close()
    # The announcement comes before the first focus, so the page knows a typed answer is coming.
    assert question.index('"sunreeview-card-typein"') < question.index("input.focus(")
    assert '"sunreeview-focus-input"' in question
    # The answer side has no input: it neither announces nor takes the focus request.
    assert '<code id="typeans">hola</code>' in answer
    assert 'id="typeans" class="typeans"' not in answer


def test_study_page_answers_the_typein_message_and_refocuses_after_the_frame_loads() -> None:
    """app.js keeps the frame focused for type-in cards and asks it to focus its input."""
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for needle in (
        '"sunreeview-card-typein"',
        '"sunreeview-focus-input"',
        "hasTypeIn",
        "focusTypeIn(s, frame)",
    ):
        assert needle in js
