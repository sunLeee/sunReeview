"""Scenarios D3 and D4: rename a deck (with its sub decks) and reset the study progress."""

from __future__ import annotations

from pathlib import Path

import pytest
from _decks_helpers import (
    JSON,
    client_for,
    deck_ids,
    imported_backend,
    log_lines,
    open_backend,
)
from _local_helpers import write_csv_folder

from sunreeview.web.backend import BadRequestError, NotFoundError
from sunreeview.web.deck_api import ConflictError


def test_d3_rename_moves_sub_decks_and_refuses_a_taken_name(tmp_path: Path) -> None:
    backend, clock = imported_backend(tmp_path, answers=2)
    ids_before = deck_ids(backend)
    lines = log_lines(backend)
    digest = backend.cache_digest()

    out = backend.rename_deck(ids_before["Lang"], "Language")
    assert out == {"deck_id": ids_before["Lang"], "name": "Language"}
    assert deck_ids(backend) == {
        "Language": ids_before["Lang"],
        "Language::Korean": ids_before["Lang::Korean"],
    }
    # The deck keeps its id and its notes, so history and options stay attached.
    assert log_lines(backend) == lines and backend.cache_digest() == digest
    assert backend.next_card().card is not None
    assert backend.next_card(ids_before["Lang::Korean"]).card is not None

    # A name that is taken (also by case) is a conflict. Nothing changes.
    backend.import_file(write_csv_folder(tmp_path))
    assert sorted(deck_ids(backend)) == [
        "Language",
        "Language::Korean",
        "Spanish",
        "Spanish::Verbs",
    ]
    for taken in ("Language", "language"):
        with pytest.raises(ConflictError):
            backend.rename_deck(ids_before["Lang::Korean"], taken)
    with pytest.raises(ConflictError):
        backend.rename_deck(deck_ids(backend)["Spanish"], "language")
    backend.rename_deck(deck_ids(backend)["Spanish"], "Espanol")
    assert "Espanol::Verbs" in deck_ids(backend)
    backend.rename_deck(deck_ids(backend)["Espanol"], "Spanish")
    for taken in ("Language", "language"):
        with pytest.raises(ConflictError):
            backend.rename_deck(ids_before["Lang::Korean"], taken)
    with pytest.raises(BadRequestError):
        backend.rename_deck(ids_before["Lang"], "Language::Inner")  # into itself
    with pytest.raises(BadRequestError):
        backend.rename_deck(ids_before["Lang"], "A::::B")

    # A new parent is created, the old name is free again and a new deck can use it.
    backend.rename_deck(ids_before["Lang::Korean"], "Asia::Korean")
    assert sorted(deck_ids(backend)) == [
        "Asia",
        "Asia::Korean",
        "Language",
        "Spanish",
        "Spanish::Verbs",
    ]
    assert deck_ids(backend)["Asia::Korean"] == ids_before["Lang::Korean"]
    backend.rename_deck(ids_before["Lang"], "Lang")
    assert "Lang" in deck_ids(backend) and "Language" not in deck_ids(backend)
    backend.close()

    backend = open_backend(tmp_path, clock)  # the names survive a restart
    assert {"Asia", "Asia::Korean", "Lang"} <= set(deck_ids(backend))
    assert not backend.store.problems
    backend.close()


def test_d3_rename_over_http_and_bad_input(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=0)
    client = client_for(backend)
    korean = deck_ids(backend)["Lang::Korean"]
    url = f"/api/decks/{korean}/rename"
    ok = client.post(url, json={"name": "Lang::Hangul"}, headers=JSON)
    assert ok.status_code == 200 and ok.json()["name"] == "Lang::Hangul"
    clash = client.post(url, json={"name": "Lang"}, headers=JSON)
    assert clash.status_code == 409 and clash.json()["error"] == "conflict"
    for body in ({}, {"name": ""}, {"name": 5}, {"name": "a\x00b"}, {"name": "a::"}, {"x": 1}):
        res = client.post(url, json=body, headers=JSON)
        assert res.status_code == 400 and res.json()["error"] == "bad_request", body
    assert (
        client.post("/api/decks/aaaaaaaaaaaa/rename", json={"name": "X"}, headers=JSON).status_code
        == 404
    )
    assert client.post(
        "/api/decks/..%2f..%2fx/rename", json={"name": "X"}, headers=JSON
    ).status_code in (400, 404)
    assert (
        client.post(url, content=b"{}", headers={**JSON, "Content-Type": "text/plain"}).status_code
        == 415
    )
    backend.close()


def test_d4_reset_makes_every_card_new_again(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=4)
    ids = deck_ids(backend)
    top = {d.name: d for d in backend.list_decks()}["Lang"]
    assert top.counts.new == 3 and top.total_cards == 7
    lines = log_lines(backend)
    out = backend.reset_deck(ids["Lang"])
    assert out == {"cards_reset": 4}
    assert log_lines(backend) == lines + 4  # one line per card, nothing removed
    after = {d.name: d for d in backend.list_decks()}["Lang"]
    assert after.counts.new == 7 and after.counts.learn == 0 and after.counts.review == 0
    state = backend.next_card()
    assert state.card is not None and state.card.queue == "new"
    # A second reset has nothing to do and writes nothing.
    assert backend.reset_deck(ids["Lang"]) == {"cards_reset": 0}
    assert log_lines(backend) == lines + 4
    # The card can be studied again and the cache is the same after a rebuild.
    digest = backend.cache_digest()
    backend.rebuild_cache()
    assert backend.cache_digest() == digest
    backend.close()


def test_d4_reset_over_http_needs_a_confirmation_and_a_good_id(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=2)
    client = client_for(backend)
    deck = deck_ids(backend)["Lang::Korean"]
    lines = log_lines(backend)
    for body in ({}, {"confirm": False}, {"confirm": "yes"}, {"confirm": True, "x": 1}):
        res = client.post(f"/api/decks/{deck}/reset", json=body, headers=JSON)
        assert res.status_code == 400, body
    assert log_lines(backend) == lines
    ok = client.post(f"/api/decks/{deck}/reset", json={"confirm": True}, headers=JSON)
    assert ok.status_code == 200 and ok.json() == {"cards_reset": 2}
    unknown = client.post("/api/decks/aaaaaaaaaaaa/reset", json={"confirm": True}, headers=JSON)
    assert unknown.status_code == 404
    with pytest.raises(NotFoundError):
        backend.reset_deck("../../etc")
    backend.close()


def test_d3_rename_parent_is_matched_ignoring_case(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=0)
    ids_ = deck_ids(backend)
    backend.rename_deck(ids_["Lang::Korean"], "lang::Hangul")  # the parent is "Lang"
    assert sorted(deck_ids(backend)) == ["Lang", "Lang::Hangul"]
    with pytest.raises(BadRequestError):  # "LANG::x" is inside the deck itself
        backend.rename_deck(ids_["Lang"], "LANG::x")
    backend.close()


def test_d4_reset_confirm_must_be_true_not_one(tmp_path: Path) -> None:
    backend, _ = imported_backend(tmp_path, answers=1)
    client = client_for(backend)
    deck = deck_ids(backend)["Lang"]
    lines = log_lines(backend)
    for bad in ({"confirm": 1}, {"confirm": 1.0}, {"confirm": True, "x": 1}):
        res = client.post(f"/api/decks/{deck}/reset", json=bad, headers=JSON)
        assert res.status_code == 400, bad
    assert log_lines(backend) == lines
    backend.close()
