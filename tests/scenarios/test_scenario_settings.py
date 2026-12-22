"""Scenario lane 'settings': a learner edits the study settings of a deck (contract 6.7, 7.7).

Real files and real modules: the event writer and cache for ``cfg`` lines, a preset JSON file
in a deck repository folder, the web API of the settings screen and the SM-2 scheduler.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from _settings_helpers import DECK, PRESET, FileSettingsBackend, post, web_client
from starlette.testclient import TestClient

from sunreeview.sched import config as sc
from sunreeview.sched.sm2 import Sm2Scheduler
from sunreeview.sched.types import CardState, Rating
from sunreeview.store import cache as ca
from sunreeview.store import rebuild
from sunreeview.web.app import create_app
from sunreeview.web.demo_settings import DemoSettingsBackend

TODAY = dt.date(2026, 12, 17)
NOW = 1797471000


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[FileSettingsBackend]:
    backend = FileSettingsBackend(tmp_path)
    yield backend
    backend.close()


@pytest.fixture
def client(backend: FileSettingsBackend) -> Iterator[TestClient]:
    yield from web_client(backend)


def effective_from_files(backend: FileSettingsBackend, tmp_path: Path) -> sc.EffectiveConfig:
    """Fold the log into a fresh cache (a restart) and merge with the preset on disk."""
    fresh = ca.connect(tmp_path / "restart.sqlite")
    try:
        rebuild.update_cache(fresh, backend.layout.events_root)
        cfg = {
            (k, s): json.loads(v) for k, s, v in fresh.execute("SELECT key, scope, val FROM cfg")
        }
    finally:
        fresh.close()
    preset = (
        json.loads(backend.preset_path.read_text("utf-8"))
        if backend.preset_path.is_file()
        else None
    )
    return sc.effective_config(cfg, deck_id=DECK, preset_id=PRESET, preset=preset)


def good_on_new_card(cfg) -> str:
    """The label of Good on a new card, then Good again on the card in its first step."""
    sm2 = Sm2Scheduler()
    first = sm2.answer(CardState.new_card(1), Rating.GOOD, NOW, TODAY, cfg)
    return first.next_due_label


def test_changing_steps_and_limit_reaches_the_scheduler(
    backend: FileSettingsBackend, client: TestClient, tmp_path: Path
) -> None:
    before = effective_from_files(backend, tmp_path)
    assert before.config.learn_steps_min == (1.0, 10.0)
    assert good_on_new_card(before.config) == "10m"

    reply = post(client, {"learn_steps_min": [5, 45], "new_per_day": 7, "fsrs_enabled": True})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["values"]["learn_steps_min"] == [5.0, 45.0]
    assert body["sources"]["learn_steps_min"] == "teacher"  # steps live in the preset
    assert body["sources"]["new_per_day"] == "learner"
    assert body["fsrs_parity_warning"] is True

    # The log holds only contract 6.7 lines; the steps went to the preset file.
    lines = backend.log_lines()
    assert [(x["k"], x["key"], x["scope"], x["val"]) for x in lines] == [
        ("cfg", "new_limit", f"d:{DECK}", 7),
        ("cfg", "fsrs", "all", True),
    ]
    assert json.loads(backend.preset_path.read_text("utf-8")) == {"learn_steps_min": [5.0, 45.0]}

    after = effective_from_files(backend, tmp_path)
    assert after.config.new_per_day == 7
    assert after.config.fsrs_enabled is True
    assert after.config.learn_steps_min == (5.0, 45.0)
    # The next answer of the same deck now has another interval.
    assert good_on_new_card(after.config) == "45m"

    # Reset: null removes the learner line and the preset value.
    reset = post(client, {"new_per_day": None, "learn_steps_min": None})
    assert reset.status_code == 200
    assert reset.json()["values"]["new_per_day"] == 20
    assert reset.json()["sources"]["new_per_day"] == "default"
    assert good_on_new_card(effective_from_files(backend, tmp_path).config) == "10m"


def test_teacher_preset_and_learner_layers_have_a_fixed_order(
    backend: FileSettingsBackend, client: TestClient
) -> None:
    backend.put_preset(
        {
            "desired_retention": 0.92,
            "new_per_day": 15,
            "review_per_day": 100,
            "locked": ["review_per_day"],
        }
    )

    def view() -> dict:
        return client.get("/api/settings", params={"deck": DECK}).json()

    first = view()
    assert first["values"]["desired_retention"] == 0.92
    assert first["sources"]["desired_retention"] == "teacher"
    assert first["sources"]["learn_steps_min"] == "default"
    assert first["locked"] == ["review_per_day"]

    backend.write_cfg("dr", "all", 0.85)
    assert view()["values"]["desired_retention"] == 0.85  # cfg all beats the preset
    backend.write_cfg("dr", f"p:{PRESET}", 0.80)
    assert view()["values"]["desired_retention"] == 0.80  # cfg p: beats cfg all
    backend.write_cfg("dr", f"d:{DECK}", 0.95)
    last = view()
    assert last["values"]["desired_retention"] == 0.95  # cfg d: wins
    assert last["sources"]["desired_retention"] == "learner"

    # Clearing the deck line falls back to the preset line below it.
    cleared = post(client, {"desired_retention": None})
    assert cleared.json()["values"]["desired_retention"] == 0.80

    # A locked field cannot be changed, and an old cfg line for it has no effect.
    refused = post(client, {"review_per_day": 50})
    assert refused.status_code == 400
    assert refused.json()["detail"]["fields"] == {"review_per_day": "locked by the teacher"}
    backend.write_cfg("review_limit", f"d:{DECK}", 5)
    assert view()["values"]["review_per_day"] == 100
    assert view()["values"]["new_per_day"] == 15  # teacher value, nobody overrode it


@pytest.mark.parametrize(
    "changes",
    [
        {"new_per_day": -1},
        {"new_per_day": True},
        {"new_per_day": 1.5},
        {"learn_steps_min": "1 10"},
        {"learn_steps_min": [1, "x"]},
        {"learn_steps_min": [0, 10]},
        {"relearn_steps_min": [-5]},
        {"desired_retention": 1.2},
        {"starting_ease": 100},
        {"rollover_hour": 24},
        {"no_such_setting": 1},
    ],
)
def test_invalid_values_are_refused_and_nothing_is_written(
    backend: FileSettingsBackend, client: TestClient, changes: dict
) -> None:
    # A valid change in the same request must not slip through either.
    reply = post(client, {**changes, "review_per_day": 30})
    assert reply.status_code == 400
    body = reply.json()
    assert body["error"] == "bad_request"
    assert set(body["detail"]["fields"]) == set(changes)
    assert backend.log_lines() == []
    assert not backend.preset_path.exists()
    assert backend.cfg_state() == {}


def test_malformed_requests_are_refused(backend: FileSettingsBackend, client: TestClient) -> None:
    headers = {"Origin": "http://127.0.0.1:49152", "Content-Type": "application/json"}
    for raw in (b'{"deck": "%s", "changes": {"new_per_day": NaN}}' % DECK.encode(),):
        assert client.post("/api/settings", content=raw, headers=headers).status_code == 400
    assert post(client, {}, deck="x").status_code == 400
    assert post(client, {"new_per_day": 3}, deck="a" * 12).status_code == 404
    assert client.get("/api/settings").status_code == 400
    assert backend.log_lines() == []


def test_demo_backend_serves_the_whole_screen() -> None:
    app = create_app(port=49152, backend=DemoSettingsBackend())
    for client in web_client_of(app):
        decks = client.get("/api/decks").json()["decks"]
        deck = decks[0]["deck_id"]
        page = client.get("/static/options.html")
        assert page.status_code == 200
        assert "script-src 'self'" in page.headers["content-security-policy"]
        for name in ("options.js", "options.css"):
            assert client.get(f"/static/{name}").status_code == 200
        assert "<script>" not in page.text and " style=" not in page.text
        view = client.get("/api/settings", params={"deck": deck}).json()
        assert view["sources"]["learn_steps_min"] == "teacher"
        reply = post(client, {"new_per_day": 12, "learn_steps_min": [3]}, deck=deck)
        assert reply.status_code == 200
        assert reply.json()["values"]["new_per_day"] == 12
        other = decks[1]["deck_id"]
        assert client.get("/api/settings", params={"deck": other}).json()["values"][
            "learn_steps_min"
        ] == [1.0, 10.0]


def test_deck_menu_links_to_the_options_screen() -> None:
    """The deck "..." menu script points at the options page by deck id."""
    app = create_app(port=49152, backend=DemoSettingsBackend())
    for client in web_client_of(app):
        script = client.get("/static/decks_manage.js")
        assert script.status_code == 200
        assert '"/static/options.html?deck=" + encodeURIComponent(deck.id)' in script.text
        assert client.get("/static/options.html").status_code == 200


def test_a_backend_without_settings_answers_501() -> None:
    from sunreeview.web.demo_backend import DemoBackend

    app = create_app(port=49152, backend=DemoBackend())
    for client in web_client_of(app):
        assert client.get("/api/settings", params={"deck": "m5xk2r7tq3ab"}).status_code == 501


def web_client_of(app) -> Iterator[TestClient]:
    with TestClient(app, base_url="http://127.0.0.1:49152") as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield client
