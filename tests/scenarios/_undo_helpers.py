"""Small helpers of the undo scenarios: write device logs, open a cache, read one card."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from sunreeview import events as ev
from sunreeview.store import cache as ca
from sunreeview.store.eventlog import EventLogWriter, LocalLayout

DEV_A = "d-aaaaaaaaaaaa"  # the phone
DEV_B = "d-bbbbbbbbbbbb"  # the laptop of the same learner
CARD = "e4ajq7ngxz5k2mrw-t9f3a1c07"
DECK = "m5xk2r7tq3ab"
DAY = "2026-12-17"
T0 = 1_797_471_000_000  # a fixed clock: no test reads the real time

Build = Callable[[int, int], ev.Event]


def layout(tmp_path: Path) -> LocalLayout:
    return LocalLayout.for_user(tmp_path, "1234567")


def answer(interval: int, card: str = CARD) -> Build:
    """A review whose resulting schedule is 'due in `interval` days' (identifiable later)."""

    def build(seq: int, ts: int) -> ev.Event:
        after = ev.After(
            ty=2, qu=2, due=f"2026-12-{17 + interval}", ivl=interval, fac=0, left=0, s=2.0, d=3.0
        )
        return ev.Rev(
            seq=seq, ts=ts, card=card, rating=3, rk=1, ms=1000, ivl=interval, lastivl=0,
            fac=0, sched="fsrs6", fq="review", did=DECK, day=DAY, off=540,
            cv="a1b2c3d4e5f6", after=after,
        )  # fmt: skip

    return build


def undo(tgt: int, td: str | None = None, to: int | None = None) -> Build:
    return lambda seq, ts: ev.Undo(seq=seq, ts=ts, tgt=tgt, td=td, to=to)


def write(tmp_path: Path, device: str, clock: int, *builds: Build) -> None:
    """Append lines to `device`'s log the way the app does, with a fixed clock."""
    with EventLogWriter(layout(tmp_path), device, clock=lambda: clock, durable=False) as w:
        for build in builds:
            w.append_new(build)


def log_lines(tmp_path: Path, device: str) -> list[str]:
    """All lines of a device's files, as they are on disk."""
    folder = layout(tmp_path).events_dir(device)
    return [ln for p in sorted(folder.iterdir()) for ln in p.read_text().splitlines()]


def open_cache(tmp_path: Path) -> sqlite3.Connection:
    return ca.connect(tmp_path / "cache.sqlite")


def card_state(conn: sqlite3.Connection, card: str = CARD) -> tuple[int | None, int] | None:
    """The visible state of a card: (interval in days of its schedule, reps)."""
    row = conn.execute("SELECT sched, reps FROM cards WHERE card_key = ?", (card,)).fetchone()
    if row is None or row[0] is None:
        return None
    return json.loads(row[0])["ivl"], row[1]


def issues(conn: sqlite3.Connection) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for kind, ref in conn.execute("SELECT kind, ref FROM issues ORDER BY kind, ref"):
        out.setdefault(kind, []).append(ref)
    return out
