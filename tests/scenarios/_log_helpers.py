"""Helpers of the log scenarios: a learner's folder, a fixed-clock writer and review lines."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from sunreeview import events as ev
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb
from sunreeview.store.eventlog import EventLogWriter, LocalLayout

DEV = "d-k3q7x2m6a4tb"
NOTE = "e4ajq7ngxz5k2mrw"
CARDS = tuple(f"{NOTE}-t{suffix}" for suffix in ("9f3a1c07", "5d0e77b2", "1a2b3c4d"))
DECK = "m5xk2r7tq3ab"

T_DEC = 1_797_471_000_000  # 2026-12-17 in UTC
T_JAN = int(datetime(2027, 1, 5, 9, 0, tzinfo=UTC).timestamp() * 1000)
STEP = 60_000
NOW_MS = T_JAN + 86_400_000  # a fixed receipt time for verify


def layout(tmp_path: Path) -> LocalLayout:
    return LocalLayout.for_user(tmp_path, "1234567")


def writer(tmp_path: Path, **kw: object) -> EventLogWriter:
    """An unopened writer with a fixed clock; ``with`` opens it and takes the lock."""
    return EventLogWriter(layout(tmp_path), DEV, clock=lambda: T_DEC, **kw)  # type: ignore[arg-type]  # kwargs are forwarded as given by the test


def review(seq: int, ts: int, card: str | None = None) -> ev.Rev:
    """One answer; the card cycles through ``CARDS`` by seq so several cards get state."""
    day = datetime.fromtimestamp(ts / 1000, tz=UTC).strftime("%Y-%m-%d")
    return ev.Rev(
        seq=seq,
        ts=ts,
        card=card or CARDS[seq % len(CARDS)],
        rating=3,
        rk=1,
        ms=1000 + seq,
        ivl=seq,
        lastivl=0,
        fac=0,
        sched="fsrs6",
        fq="review",
        did=DECK,
        day=day,
        off=540,
        cv="a1b2c3d4e5f6",
        after=ev.After(ty=2, qu=2, due=day, ivl=seq, fac=0, left=0, s=2.0 + seq / 10, d=3.0),
    )


def reps_by_card(conn: sqlite3.Connection) -> dict[str, int]:
    """What the learner sees per card: the number of effective answers."""
    rows = conn.execute("SELECT card_key, reps FROM cards ORDER BY card_key")
    return {key: reps for key, reps in rows}


def open_cache(tmp_path: Path) -> tuple[sqlite3.Connection, Path]:
    path = layout(tmp_path).cache_path
    path.parent.mkdir(parents=True, exist_ok=True)
    return ca.connect(path), path


def digest_of_files(tmp_path: Path) -> str:
    return rb.rebuild_digest(layout(tmp_path).events_root)


def lines_of(path: Path) -> list[bytes]:
    return path.read_bytes().splitlines(keepends=True)
