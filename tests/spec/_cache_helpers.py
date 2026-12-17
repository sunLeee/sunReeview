"""Helpers for the cache, rebuild and verify spec tests (contract 8).

The synthetic records folder comes from ``tests/fixtures/make_records.py``. The committed
copy is ``tests/fixtures/records``; tests copy it into ``tmp_path`` before they change it.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType
from typing import Any

from sunreeview import events as ev
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
RECORDS = FIXTURES / "records"

DEV_A = "d-aaaaaaaaaaaa"
DEV_B = "d-bbbbbbbbbbbb"
DEV_I = "i-aaaaaaaaaaaa"

NOTE = "e4ajq7ngxz5k2mrw"
CARD = NOTE + "-t9f3a1c07"
SIB = NOTE + "-t5d0e77b2"
DECK = "m5xk2r7tq3ab"
DAY1 = "2026-12-17"
DAY2 = "2026-12-18"

T0 = 1_797_471_000_000
"""Base ``ts`` for hand-made events (2026-12-17, above the lower bound of 6.2)."""
NOW_MS = T0 + 30 * 86_400_000
"""A fixed receipt time for verify, so the tests do not depend on the wall clock."""


def load_maker() -> ModuleType:
    """Import ``tests/fixtures/make_records.py`` without putting the folder on ``sys.path``."""
    name = "_make_records"
    cached = sys.modules.get(name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(name, FIXTURES / "make_records.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def copy_records(tmp_path: Path, name: str = "records") -> Path:
    """Copy the committed fixture into ``tmp_path`` and return the records folder."""
    dst = tmp_path / name
    shutil.copytree(RECORDS, dst)
    return dst


def after(**kw: Any) -> ev.After:
    base: dict[str, Any] = {
        "ty": 2,
        "qu": 2,
        "due": DAY2,
        "ivl": 1,
        "fac": 0,
        "left": 0,
        "s": 2.0,
        "d": 3.0,
    }
    base.update(kw)
    return ev.After(**base)


def rev(seq: int, ts: int, **kw: Any) -> ev.Rev:
    base: dict[str, Any] = {
        "seq": seq,
        "ts": ts,
        "card": CARD,
        "rating": 3,
        "rk": 1,
        "ms": 1000,
        "ivl": 1,
        "lastivl": 0,
        "fac": 0,
        "sched": "fsrs6",
        "fq": "review",
        "did": DECK,
        "day": DAY1,
        "off": 540,
        "cv": "a1b2c3d4e5f6",
        "after": after(),
    }
    base.update(kw)
    return ev.Rev(**base)


def cfg(seq: int, ts: int, key: str = "app", scope: str = "all", val: Any = "0.1.0") -> ev.Cfg:
    return ev.Cfg(seq=seq, ts=ts, key=key, scope=scope, val=val)


def undo(seq: int, ts: int, tgt: int, **kw: Any) -> ev.Undo:
    return ev.Undo(seq=seq, ts=ts, tgt=tgt, **kw)


def tag(seq: int, ts: int, note: str = NOTE, on: bool = True) -> ev.Ovr:
    return ev.Ovr(seq=seq, ts=ts, op="tag", tgt=note, val=ev.TagVal(n="marked", on=on))


def lines_of(dev: str, events: Iterable[ev.Event]) -> bytes:
    """Canonical bytes of events, as the writer would write them."""
    return b"".join(ev.serialize_line(e, device_id=dev) for e in events)


def put(root: Path, dev: str, name: str, events: Iterable[ev.Event]) -> Path:
    """Write ``events`` as a new (or replaced) event file ``root/<dev>/<name>``."""
    path = root / dev / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(lines_of(dev, events))
    return path


def append(root: Path, dev: str, name: str, events: Iterable[ev.Event]) -> Path:
    path = root / dev / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.write(lines_of(dev, events))
    return path


def full_digest(events_root: Path, **kw: Any) -> str:
    return rb.rebuild_digest(events_root, **kw)


def memory_cache(events_root: Path, **kw: Any) -> tuple[Any, rb.RebuildReport]:
    """Open an in-memory cache and do a first update (a full rebuild)."""
    conn = ca.connect()
    return conn, rb.update_cache(conn, events_root, **kw)
