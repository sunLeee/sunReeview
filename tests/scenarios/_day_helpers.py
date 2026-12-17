"""Helpers of the 'day' scenarios: one learner who studies for several days (contract 6, 7).

The scheduler does not exist yet, so the ``after`` objects are written by hand following the
rules of 6.4 (``fac`` does not depend on FSRS, ``left`` is the number of steps still to go).
Time is injected: every line gets the timestamp of a (day index, minute) pair.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sunreeview import events as ev
from sunreeview.store import append, eventlog
from sunreeview.store import cache as ca

DEV = "d-k3q7x2m6a4tb"
GITHUB_ID = "4242"

DECK_A = "m5xk2r7tq3ab"
DECK_B = "n5xk2r7tq3ab"
DAYS = ("2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20")
T0 = 1797471000000  # 2026-12-17 09:50 local time at UTC+9
DAY_MS = 86_400_000

N1, N2, N3, N4, N5 = (c + "4ajq7ngxz5k2mrw" for c in "efghi")
SUFFIX_MAIN, SUFFIX_SIB = "t9f3a1c07", "t5d0e77b2"
C1, S1 = f"{N1}-{SUFFIX_MAIN}", f"{N1}-{SUFFIX_SIB}"  # two sibling cards of one note
C2, C3 = f"{N2}-{SUFFIX_MAIN}", f"{N3}-{SUFFIX_MAIN}"  # deck A
C4, C5 = f"{N4}-{SUFFIX_MAIN}", f"{N5}-{SUFFIX_MAIN}"  # deck B


def after(ty: int, qu: int, due: int | str, ivl: int, fac: int, left: int) -> ev.After:
    """A full schedule state. FSRS values are fixed because no scheduler runs here."""
    return ev.After(ty=ty, qu=qu, due=due, ivl=ivl, fac=fac, left=left, s=2.5, d=5.0)


def answer(
    card: str, deck: str, day: str, fq: str, rating: int, st: ev.After, ms: int, **kw: Any
) -> Callable[[int, int], ev.Rev]:
    """A review answer. ``rk``: 0 learn, 1 review, 2 relearn (pass ``rk=2`` for fq learn)."""
    rk = {"new": 0, "learn": kw.pop("rk", 0), "day": 1, "review": 1}[fq]

    def build(seq: int, ts: int) -> ev.Rev:
        return ev.Rev(
            seq=seq,
            ts=ts,
            card=card,
            rating=rating,
            rk=rk,
            ms=ms,
            ivl=st.ivl,
            lastivl=0,
            fac=0,
            sched="fsrs6",
            fq=fq,
            did=deck,
            day=day,
            off=540,
            cv="a1b2c3d4e5f6",
            after=st,
            **kw,
        )

    return build


def override(op: str, tgt: str, val: Any, **kw: Any) -> Callable[[int, int], ev.Ovr]:
    return lambda seq, ts: ev.Ovr(seq=seq, ts=ts, op=op, tgt=tgt, val=val, **kw)


def bury(card: str, on: bool, day: str) -> Callable[[int, int], ev.Ovr]:
    return override("bury", card, on, day=day, off=540)


def extend(deck: str, new: int, rev: int, day: str) -> Callable[[int, int], ev.Ovr]:
    return override("extend", deck, ev.ExtendVal(new=new, rev=rev), day=day, off=540)


def tag(note: str, name: str) -> Callable[[int, int], ev.Ovr]:
    return override("tag", note, ev.TagVal(n=name, on=True))


def setting(key: str, scope: str, val: Any) -> Callable[[int, int], ev.Cfg]:
    return lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key=key, scope=scope, val=val)


class Learner:
    """One learner on one device: real event files and a real SQLite cache in ``root``."""

    def __init__(self, root: Path) -> None:
        self.layout = eventlog.LocalLayout.for_user(root, GITHUB_ID)
        self.events_root = self.layout.events_root
        self.cache_path = root / "cache.sqlite"
        self.conn = ca.connect(self.cache_path)
        self.now = T0
        self.writer = self._open_writer()

    def _open_writer(self) -> eventlog.EventLogWriter:
        return eventlog.EventLogWriter(
            self.layout, DEV, clock=lambda: self.now, durable=False
        ).open()

    def add(self, day: int, minute: int, build: Callable[[int, int], ev.Event]) -> None:
        """Write one line at a fixed moment and bring the cache up to date, as the app does."""
        self.now = T0 + day * DAY_MS + minute * 60_000
        out = append.append_new_and_update_cache(self.writer, build, self.conn)
        assert out.cache_error is None
        assert out.cache_updated

    def restart(self) -> None:
        """Close the app and open it again (new process: writer state comes from the files)."""
        self.writer.close()
        self.conn.close()
        self.conn = ca.connect(self.cache_path)
        self.writer = self._open_writer()

    def close(self) -> None:
        self.writer.close()
        self.conn.close()


def card_rows(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """The card table as the screens read it: schedule fields, suspend, bury, counts."""
    import json

    out: dict[str, dict[str, Any]] = {}
    sql = "SELECT card_key, sched, susp, bury_day, bury_src, flag, reps, lapses FROM cards"
    for key, sched, susp, bday, bsrc, flag, reps, lapses in conn.execute(sql):
        s = json.loads(sched) if sched else {}
        out[key] = {
            "state": (
                s.get("ty"),
                s.get("qu"),
                s.get("due"),
                s.get("ivl"),
                s.get("fac"),
                s.get("left"),
            ),
            "susp": susp,
            "bury": None if bday is None else (bday, bsrc),
            "flag": flag,
            "reps": reps,
            "lapses": lapses,
        }
    return out
