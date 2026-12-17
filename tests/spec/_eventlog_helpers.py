"""Shared helpers of the event log spec tests (writer, lock and CRLF tests)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sunreeview import events as ev
from sunreeview.store.eventlog import EventLogWriter, LocalLayout

DEV = "d-k3q7x2m6a4tb"
OTHER_DEV = "d-aaaaaaaaaaaa"

# 2026-12-17 in the contract example; the month files below are 2026-12 and 2027-01.
T0 = 1797471000000
DAY_MS = 86_400_000


def month_start_ms(year: int, month: int) -> int:
    return int(datetime(year, month, 1, tzinfo=UTC).timestamp() * 1000)


REV_LINE = {
    "v": 1,
    "seq": 3,
    "ts": 1797471123456,
    "k": "rev",
    "card": "e4ajq7ngxz5k2mrw-t9f3a1c07",
    "rating": 3,
    "rk": 0,
    "fq": "new",
    "did": "m5xk2r7tq3ab",
    "ms": 8421,
    "ivl": -600,
    "lastivl": 0,
    "fac": 0,
    "day": "2026-12-17",
    "off": 540,
    "sched": "fsrs6",
    "cv": "a1b2c3d4e5f6",
    "bs": ["t5d0e77b2"],
    "pe": None,
    "after": {
        "ty": 1,
        "qu": 1,
        "due": 1797471723,
        "ivl": 0,
        "fac": 0,
        "left": 1001,
        "s": 2.3065,
        "d": 2.1175,
        "lrt": 1797471123,
    },
}


def cfg(seq: int, ts: int) -> ev.Event:
    """A small valid event (about 75 bytes)."""
    return ev.Cfg(seq=seq, ts=ts, key="app", scope="all", val="0.1.0")


def rev(seq: int, ts: int) -> ev.Event:
    """A review event of about 400 bytes."""
    event = ev.event_from_dict({**REV_LINE, "seq": seq, "ts": ts}, device_id=DEV)
    assert not isinstance(event, ev.UnknownEvent)
    return event


def layout_of(tmp_path: Path) -> LocalLayout:
    return LocalLayout.for_user(tmp_path, "1234567")


def make_writer(tmp_path: Path, **kwargs: Any) -> EventLogWriter:
    """An unopened writer with a fixed clock unless ``clock`` is given."""
    kwargs.setdefault("clock", lambda: T0)
    device = kwargs.pop("device_id", DEV)
    return EventLogWriter(layout_of(tmp_path), device, **kwargs)


def snapshot(events_dir: Path) -> dict[str, bytes]:
    """Return ``{file name: bytes}`` of a device folder."""
    return {p.name: p.read_bytes() for p in sorted(events_dir.iterdir()) if p.is_file()}


def all_lines(events_dir: Path) -> list[dict[str, Any]]:
    """Decoded lines of every part in file order."""
    out: list[dict[str, Any]] = []
    for name in sorted(snapshot(events_dir), key=_order):
        for raw in (events_dir / name).read_bytes().split(b"\n")[:-1]:
            out.append(json.loads(raw))
    return out


def _order(name: str) -> tuple[str, int]:
    stem = name[: -len(".jsonl")]
    month, _, part = stem.partition(".p")
    return month, int(part) if part else 1
