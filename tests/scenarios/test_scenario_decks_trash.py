"""Scenarios D1 and D2: delete a deck to the trash, restore it, delete it for good.

The event log is the source of truth and is append-only. Deleting a deck moves its folder and
notes to the trash; the cards become orphans (contract 7.8) and the log keeps every line.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _decks_helpers import (
    JSON,
    ORIGIN,
    client_for,
    deck_ids,
    imported_backend,
    log_lines,
    open_backend,
)

from sunreeview.web.backend import NotFoundError
from sunreeview.web.deck_api import DeckManagementBackend


def _note_files(backend) -> list[Path]:
    return sorted((backend.store.repo.root / "decks").rglob("notes/*/*.json"))


def test_d1_delete_then_restore_keeps_notes_and_history(tmp_path: Path) -> None:
    backend, clock = imported_backend(tmp_path, answers=3)
    assert isinstance(backend, DeckManagementBackend)
    before_decks = [d.to_dict() for d in backend.list_decks()]
    before_digest = backend.cache_digest()
    before_note_ids = set(backend.store.notes)
    before_files = [p.name for p in _note_files(backend)]
    lines = log_lines(backend)
    assert lines == 3 and len(before_note_ids) == 6

    out = backend.delete_deck(deck_ids(backend)["Lang"])
    assert out["decks"] == 2 and out["notes"] == 6 and out["cards"] == 7
    # The deck list and the queue lose the deck; the log keeps every line.
    assert backend.list_decks() == []
    assert backend.next_card().card is None
    assert log_lines(backend) == lines
    assert _note_files(backend) == []
    [item] = backend.list_trash()
    assert item["notes"] == 6 and item["decks"] == 2 and item["name"] == "Lang"
    assert item["trash_id"].startswith("lang-") and item["trash_id"].endswith("Z")
    # The trash item holds the notes byte for byte, so the delete can be undone.
    item_dir = tmp_path / "data" / "local" / "trash" / item["trash_id"]
    assert sorted(p.name for p in item_dir.rglob("notes/*/*.json")) == sorted(before_files)
    # After a rebuild the orphan history is still there and the digest is stable.
    backend.rebuild_cache()
    orphan_digest = backend.cache_digest()
    backend.close()
    backend = open_backend(tmp_path, clock)  # a restart sees the same picture
    assert backend.list_decks() == [] and backend.cache_digest() == orphan_digest

    restored = backend.restore_trash(item["trash_id"])
    assert restored["name"] == "Lang" and not restored["renamed"]
    assert restored["notes_restored"] == 6 and restored["notes_skipped"] == 0
    assert set(backend.store.notes) == before_note_ids
    assert [d.to_dict() for d in backend.list_decks()] == before_decks
    assert backend.list_trash() == []
    assert log_lines(backend) == lines
    assert backend.cache_digest() == before_digest
    backend.rebuild_cache()
    assert backend.cache_digest() == before_digest  # earlier answers continue
    backend.close()


def test_d1_restore_gets_a_safe_name_when_the_name_is_taken(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=0)
    backend.delete_deck(deck_ids(backend)["Lang::Korean"])
    assert [d.name for d in backend.list_decks()] == ["Lang"]
    backend.import_file(tmp_path / "in.apkg")  # the same notes come back in a new deck
    assert sorted(deck_ids(backend)) == ["Lang", "Lang::Korean"]
    [item] = backend.list_trash()
    out = backend.restore_trash(item["trash_id"])
    assert out["renamed"] and out["name"] == "Lang::Korean (복원)"
    assert out["notes_restored"] == 0 and out["notes_skipped"] == 6  # the notes are live again
    assert sorted(deck_ids(backend)) == ["Lang", "Lang::Korean", "Lang::Korean (복원)"]
    assert len(backend.store.notes) == 6 and not backend.store.problems
    backend.close()


def test_d2_purge_removes_only_the_trash_folder(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=3)
    stats_before = backend.stats(None)
    backend.delete_deck(deck_ids(backend)["Lang"])
    stats_trashed = backend.stats(None)
    # The past stays in the numbers; orphan cards leave the card states and the queue.
    for key in ("daily", "streak", "heatmap", "buttons", "retention"):
        assert stats_trashed[key] == stats_before[key]
    assert stats_trashed["today"]["answers"] == 3
    assert stats_trashed["states"]["total"] == 0 and stats_trashed["today"]["queue"]["learn"] == 0
    lines = log_lines(backend)
    [item] = backend.list_trash()
    client = client_for(backend)
    url = f"/api/trash/{item['trash_id']}"
    # No confirmation, no deletion.
    assert client.delete(url, headers={"Origin": ORIGIN}).status_code == 400
    assert len(client.get("/api/trash").json()["items"]) == 1
    # A request from another origin is refused by the security middleware.
    assert (
        client.delete(
            url + "?confirm=permanent", headers={"Origin": "http://evil.test"}
        ).status_code
        == 403
    )
    done = client.delete(url + "?confirm=permanent", headers={"Origin": ORIGIN})
    assert done.status_code == 200, done.text
    assert client.get("/api/trash").json() == {"items": []}
    assert not (tmp_path / "data" / "local" / "trash" / item["trash_id"]).exists()
    assert log_lines(backend) == lines
    assert backend.stats(None) == stats_trashed  # a purge changes no number
    gone = client.delete(url + "?confirm=permanent", headers={"Origin": ORIGIN})
    assert gone.status_code == 404 and gone.json()["error"] == "not_found"
    backend.rebuild_cache()
    assert log_lines(backend) == lines
    backend.close()


def test_delete_over_http_and_bad_ids(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=0)
    client = client_for(backend)
    deck = deck_ids(backend)["Lang"]
    post = lambda path, body=None: client.post(path, json=body or {}, headers=JSON)  # noqa: E731
    for bad in ("..", "%2e%2e", "a", "x" * 13, "AAAAAAAAAAAA", "ab%2fcd", "ab%00cd"):
        res = post(f"/api/decks/{bad}/delete")
        assert res.status_code in (400, 404), (bad, res.status_code)
        assert res.status_code == 404 or res.json()["error"] == "bad_request"
        res = post(f"/api/trash/{bad}/restore")
        assert res.status_code in (400, 404), (bad, res.status_code)
    for bad in ("../../etc", "lang-20260101T000000Z/../x", "LANG-20260101T000000Z", ".purge-x"):
        with pytest.raises(NotFoundError):
            backend.purge_trash(bad)
        with pytest.raises(NotFoundError):
            backend.restore_trash(bad)
    unknown = post("/api/decks/aaaaaaaaaaaa/delete")
    assert unknown.status_code == 404 and unknown.json()["error"] == "not_found"
    ok = post(f"/api/decks/{deck}/delete")
    assert ok.status_code == 200 and ok.json()["notes"] == 6
    assert client.get("/api/decks").json() == {"decks": []}
    [item] = client.get("/api/trash").json()["items"]
    res = post(f"/api/trash/{item['trash_id']}/restore")
    assert res.status_code == 200 and res.json()["name"] == "Lang"
    assert len(client.get("/api/decks").json()["decks"]) == 2
    backend.close()
