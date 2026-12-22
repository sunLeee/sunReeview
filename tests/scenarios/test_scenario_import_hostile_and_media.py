"""Imported decks: a hostile collection database or card style, audio and typed answers in the
card frame."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from _local_helpers import _SCHEMA, TZ, Clock
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.ioport.apkg import _collection
from sunreeview.ioport.model import CorruptPackageError, ImportLimits, LimitExceededError
from sunreeview.render.sanitize import MediaRewriter, sanitize_css
from sunreeview.web.app import create_app

PORT = 49153
ORIGIN = f"http://127.0.0.1:{PORT}"
JSON = {"Origin": ORIGIN, "Content-Type": "application/json"}

_MODEL = {
    "10": {
        "name": "Basic",
        "type": 0,
        "sortf": 0,
        "css": "",
        "flds": [{"name": "Front", "ord": 0}, {"name": "Back", "ord": 1}],
        "tmpls": [{"name": "Card 1", "ord": 0, "qfmt": "{{Front}}", "afmt": "{{Back}}"}],
    }
}
_DECKS = {"1": {"name": "Default", "desc": "", "dyn": 0}}


def _collection_file(path: Path, extra_sql: str = "", *, notes: bool = True) -> Path:
    with closing(sqlite3.connect(path)) as db:
        db.executescript(_SCHEMA.replace("create table notes", "create table notes_real"))
        db.execute(
            "insert into col values (1,0,0,0,11,0,0,0,'{}',?,?,'{}','{}')",
            (json.dumps(_MODEL), json.dumps(_DECKS)),
        )
        if notes:
            db.execute("alter table notes_real rename to notes")
        db.executescript(extra_sql)
        db.commit()
    return path


def test_a_view_or_trigger_in_the_collection_is_refused_before_it_can_run(tmp_path: Path) -> None:
    # The view is named like a table and would count to a huge number if it were queried.
    view = (
        "drop table notes;"
        "create view notes as with recursive c(x) as (select 1 union all select x+1 from c "
        "limit 100000000000) select x as id, 'g' as guid, 10 as mid, '' as tags, 'a' as flds "
        "from c;"
    )
    path = _collection_file(tmp_path / "view.db", view)
    with pytest.raises(CorruptPackageError, match="view"):
        _collection.read_collection(path, "collection.anki2", ImportLimits())

    trigger = (
        "create trigger t after insert on notes begin select 1; end;"  # never fires: read only
    )
    path = _collection_file(tmp_path / "trigger.db", trigger)
    with pytest.raises(CorruptPackageError, match="trigger"):
        _collection.read_collection(path, "collection.anki2", ImportLimits())


def test_a_query_that_runs_past_its_time_budget_is_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _collection_file(tmp_path / "ok.db")
    read = _collection.read_collection(path, "collection.anki2", ImportLimits())
    assert read.notes == []  # the file itself is fine
    monkeypatch.setattr(_collection, "QUERY_BUDGET_SECONDS", -1.0)
    monkeypatch.setattr(_collection, "_PROGRESS_STEPS", 1)
    with pytest.raises(LimitExceededError, match="took longer"):
        _collection.read_collection(path, "collection.anki2", ImportLimits())


def test_an_escaped_external_load_is_dropped_even_next_to_a_harmless_url() -> None:
    warnings: list[str] = []
    media = MediaRewriter("/media/", warnings.append)
    harmless = "a{background:url(a.png)}"
    for evil in (
        "b{background:u\\72l(http://evil.example/x)}",
        "@\\69mport 'http://evil.example/x.css';",
        "b{background:\\65xpression(alert(1))}",
    ):
        assert sanitize_css(harmless + evil, media) == ""
    assert "css_escape_blocked" in warnings
    # An escape that hides nothing keeps the sheet.
    kept = sanitize_css("a{background:url(a.png)} b{content:'\\2192'}", media)
    assert "/media/a.png" in kept and "\\2192" in kept


def test_audio_and_typed_answer_work_in_the_card_frame(tmp_path: Path) -> None:
    """An imported card with [sound:] gets a player that the sandboxed frame can load, and a
    'type in the answer' card gets the script that compares what was typed."""
    deck = tmp_path / "deck"
    deck.mkdir()
    (deck / "words.csv").write_text(
        "#notetype:Basic (type in the answer)\nhi [sound:hi.mp3],hola\n", encoding="utf-8"
    )
    (deck / "hi.mp3").write_bytes(b"ID3" + bytes(range(64)))
    backend = LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        done = client.post("/api/import", json={"path": str(deck)}, headers=JSON)
        assert done.status_code == 200, done.text
        card = client.get("/api/study/next").json()["card"]
        frame = client.get(card["question_url"])
        src = f"{card['question_url']}/media/hi.mp3"
        assert f'<audio class="sound" controls preload="none" src="{src}"' in frame.text
        assert 'id="typeans"' in frame.text and "sunreeview-typed:" in frame.text
        assert '<code id="typeans">hola</code>' in client.get(card["answer_url"]).text
        # A card frame sends no session cookie: the audio must load without it.
        with TestClient(app, base_url=ORIGIN) as bare:
            url = card["question_url"] + "/media/hi.mp3"
            got = bare.get(url)
            assert got.status_code == 200 and got.headers["content-type"] == "audio/mpeg"
            assert got.content.startswith(b"ID3")
            part = bare.get(url, headers={"Range": "bytes=0-2"})
            assert part.status_code == 206 and part.content == b"ID3"
            assert bare.get(card["question_url"] + "/media/words.csv").status_code == 404
            assert bare.get("/card/frame/nope/media/hi.mp3").status_code == 404
    backend.close()
