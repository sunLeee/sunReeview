"""Scenarios of the local backend: a damaged cache, the fork trace (pe) and "Study more".

They run the real ``LocalBackend`` on real files in ``tmp_path``.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path

import pytest
from _local_helpers import TZ, Clock, answer_all, write_v11_apkg

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.backend import BadRequestError


def _open(tmp_path: Path, clock: Clock) -> LocalBackend:
    return LocalBackend(tmp_path / "data", now=clock, tz_offset_minutes=TZ)


def _forks(backend: LocalBackend) -> int:
    return backend._conn.execute("SELECT count(*) FROM forks").fetchone()[0]


def _picture(backend: LocalBackend) -> tuple[str, int]:
    return backend.cache_digest(), len(backend.list_decks())


def test_a_damaged_cache_is_set_aside_and_rebuilt_from_the_log(tmp_path: Path) -> None:
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
    answer_all(backend, [3, 4])
    before = _picture(backend)
    cache = backend.layout.cache_path
    backend.close()

    garbage = secrets.token_bytes(3000)  # a random file, not a SQLite header
    cache.write_bytes(garbage)
    backend = _open(tmp_path, clock)  # starts instead of raising DatabaseError
    assert _picture(backend) == before
    assert cache.with_name(cache.name + ".corrupt").read_bytes() == garbage
    backend.close()


def test_answering_a_card_twice_on_one_device_is_not_a_fork(tmp_path: Path) -> None:
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
    card = backend.next_card().card
    assert card is not None
    card_id = card.card_id
    for _ in range(2):
        clock.advance(30)
        token = backend._snapshot().tokens[card_id]
        backend.answer(card_id, 1, ms=1000, card_token=token)
    lines = [
        json.loads(ln)
        for p in backend.layout.events_root.rglob("*.jsonl")
        for ln in p.read_text().splitlines()
    ]
    assert lines[0].get("pe") is None
    assert lines[1]["pe"] == f"{backend.device_id}:{lines[0]['seq']}"
    assert _forks(backend) == 0
    backend.rebuild_cache()  # the full fold agrees
    assert _forks(backend) == 0
    backend.close()


def test_study_more_adds_cards_beyond_the_daily_limit_and_undo_takes_it_back(
    tmp_path: Path,
) -> None:
    clock = Clock()
    backend = _open(tmp_path, clock)
    backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
    for deck in backend.store.decks:  # a limit of one new card in every deck
        backend.set_option("new_limit", f"d:{deck}", 1)
    answer_all(backend, [4])
    assert backend.next_card().card is None  # today's limit is used up
    with pytest.raises(BadRequestError):
        backend.extend_limits(None, new=0, rev=0)
    with pytest.raises(BadRequestError):
        backend.extend_limits(None, new=-1)

    backend.extend_limits(None, new=1)
    assert backend.next_card().card is not None
    answer_all(backend, [4])
    assert backend.next_card().card is None  # one more card, not all of them

    backend.extend_limits(None, new=1)  # the extension adds up over the day
    assert backend.next_card().card is not None
    backend.undo()
    assert backend.next_card().card is None
    backend.close()


def test_a_restart_with_a_right_clock_moves_back_lines_a_wrong_clock_wrote(
    tmp_path: Path,
) -> None:
    """A laptop clock that ran ahead for one session leaves no line the server would refuse."""
    right = Clock()
    ahead = Clock(right.t + 4 * 365 * 86_400)
    backend = _open(tmp_path, ahead)
    backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
    answer_all(backend, [3, 3])
    digest = backend.cache_digest()
    backend.close()

    backend = _open(tmp_path, right)  # the clock is right again: the start repairs the log
    now_ms = int(right() * 1000)
    newest = backend._conn.execute("SELECT max(ts) FROM events").fetchone()[0]
    assert newest <= now_ms + 1000
    assert backend.cache_digest() == digest  # same answers, only their ts moved
    assert backend.next_card().card is not None
    backend.close()
