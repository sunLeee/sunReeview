"""Spec tests for the SQLite cache and the rebuild (contract 8.2, 8.3, 8.5, 9.4; T23).

The fixture is the synthetic records folder of ``tests/fixtures/make_records.py``: two normal
devices with concurrent answers, ``ts`` ties, undo, ``bs`` and ``lk`` side effects, a month
change and ``.p2`` files, plus an import device. Random inputs use fixed seeds.
"""

from __future__ import annotations

import random
import shutil
import sqlite3
from pathlib import Path

import pytest
from _cache_helpers import (
    CARD,
    DAY1,
    DEV_A,
    DEV_B,
    RECORDS,
    T0,
    append,
    cfg,
    copy_records,
    full_digest,
    memory_cache,
    put,
    rev,
    undo,
)

from sunreeview import events as ev
from sunreeview.ids import Aliases
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import rebuild as rb

ROOT = RECORDS / "events"


def fold_of(events_root: Path, aliases: Aliases | None = None) -> fo.State:
    """Fold the files with the fold alone (no cache), the reference of these tests."""
    pairs = []
    for f in rb.list_event_files(events_root):
        for raw in f.path.read_bytes().split(b"\n")[:-1]:
            pairs.append((f.device, rb.parse_stored_line(raw, f.device)))
    return fo.fold(pairs, aliases)


# ---------------------------------------------------------------------------
# The fixture itself
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Rebuild equals the fold, and is deterministic (8.3 rule 1, L2)
# ---------------------------------------------------------------------------


def test_cache_digest_equals_the_digest_of_the_fold() -> None:
    conn, report = memory_cache(ROOT)
    state = fold_of(ROOT)
    assert report.mode == "full" and report.refolded
    assert report.digest == ca.cache_digest(conn) == fo.digest(state)
    assert ca.digest_lines(conn) == fo.dump_lines(state)
    assert ca.get_meta(conn, "digest") == report.digest


def test_T23_two_consecutive_full_rebuilds_give_the_same_digest() -> None:
    conn = ca.connect()
    first = rb.update_cache(conn, ROOT, full=True)
    second = rb.update_cache(conn, ROOT, full=True)
    assert first.digest == second.digest
    assert first.mode == second.mode == "full"


def test_T23_deleting_the_cache_and_rebuilding_gives_the_same_digest(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite"
    conn = ca.connect(path)
    first = rb.update_cache(conn, ROOT)
    conn.close()
    path.unlink()
    conn = ca.connect(path)
    again = rb.update_cache(conn, ROOT)
    conn.close()
    assert again.mode == "full" and again.digest == first.digest


# ---------------------------------------------------------------------------
# Integer card ids (8.3 rules 2 and 3, M2)
# ---------------------------------------------------------------------------


DEV_FIX_A = "d-laptopaaaa22"


# ---------------------------------------------------------------------------
# SQLite: deterministic functions and transact()
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T23: incremental cache equals a full rebuild (8.5 rules 1 and 6)
# ---------------------------------------------------------------------------


def split_in_chunks(data: bytes, rng: random.Random) -> list[bytes]:
    """Cut file bytes into 1 to 3 pieces at line ends."""
    lines = data.split(b"\n")[:-1]
    pieces = rng.randint(1, min(3, len(lines))) if lines else 1
    cuts = sorted(rng.sample(range(1, len(lines)), pieces - 1)) if pieces > 1 else []
    bounds = [0, *cuts, len(lines)]
    return [
        b"".join(line + b"\n" for line in lines[a:b])
        for a, b in zip(bounds, bounds[1:], strict=False)
    ]


def test_T23_incremental_cache_equals_full_rebuild_for_100_random_arrival_orders(
    tmp_path: Path,
) -> None:
    files = [(f.device, f.name, f.path.read_bytes()) for f in rb.list_event_files(ROOT)]
    want = full_digest(ROOT)
    rng = random.Random(23)
    seen: set[str] = set()
    fallbacks = 0
    for trial in range(100):
        dst = tmp_path / f"t{trial}" / "events"
        queues = [
            [(dev, name, chunk) for chunk in split_in_chunks(data, rng)]
            for dev, name, data in files
        ]
        conn = ca.connect()
        while any(queues):
            live = [q for q in queues if q]
            dev, name, chunk = rng.choice(live).pop(0)  # every file arrives in order
            path = dst / dev / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as handle:
                handle.write(chunk)
            if rng.random() < 0.6:
                step = rb.update_cache(conn, dst)
                seen.add(step.mode)
                fallbacks += step.fallback_full
        final = rb.update_cache(conn, dst)
        seen.add(final.mode)
        fallbacks += final.fallback_full
        assert final.digest == want, f"trial {trial}"
        assert ca.cache_digest(conn) == want
        shutil.rmtree(tmp_path / f"t{trial}")
    assert {"full", "incremental"} <= seen  # the incremental path really ran
    assert fallbacks == 0  # append-only arrival never needs the full-rebuild fallback


def test_T07_two_devices_answering_the_same_card_give_one_digest_in_both_arrival_orders(
    tmp_path: Path,
) -> None:
    a = [
        rev(
            8,
            T0,
            rating=3,
            after=ev.After(ty=2, qu=2, due=DAY1, ivl=1, fac=0, left=0, s=1.0, d=2.0),
        )
    ]
    b = [
        rev(3, T0, rating=1, after=ev.After(ty=3, qu=1, due=1, ivl=1, fac=0, left=0, s=0.5, d=5.0)),
        undo(4, T0 + 400, 3),
    ]
    # B has seq 1 and 2 as cfg lines so that seq 3 and 4 exist; A needs seq 1..7 before seq 8.
    b_full = [cfg(1, T0 - 2), cfg(2, T0 - 1, key="rollover", val=4), *b]
    a_full = [cfg(i, T0 - 20 + i, key="rollover", val=i % 24) for i in range(1, 8)] + a
    digests = []
    for order in ((DEV_A, DEV_B), (DEV_B, DEV_A)):
        root = tmp_path / "-".join(order) / "events"
        conn = ca.connect()
        for dev in order:
            put(root, dev, "2026-12.jsonl", a_full if dev == DEV_A else b_full)
            rb.update_cache(conn, root)
        digests.append(ca.cache_digest(conn))
    assert digests[0] == digests[1] == full_digest(tmp_path / f"{DEV_A}-{DEV_B}" / "events")
    conn = ca.connect()
    rb.update_cache(conn, tmp_path / f"{DEV_A}-{DEV_B}" / "events")
    # B3 is undone, so A8 decides and counts once (7.4).
    assert conn.execute("SELECT reps FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (1,)


# ---------------------------------------------------------------------------
# Incremental update reads only the new lines (8.3 rule 4)
# ---------------------------------------------------------------------------


def last_line(path: Path) -> ev.Event | ev.UnknownEvent:
    return ev.parse_line(path.read_bytes().split(b"\n")[-2], device_id=path.parent.name)


# ---------------------------------------------------------------------------
# A change without a new valid line still reaches the cache
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# A rewritten file: the prefix does not match (8.3 rule 4, B12)
# ---------------------------------------------------------------------------


def test_a_failed_digest_check_falls_back_to_a_full_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B9: if the tables do not dump to the digest of the fold, rebuild from scratch."""
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    prev = last_line(root / DEV_FIX_A / "2026-12.p2.jsonl")
    append(root, DEV_FIX_A, "2026-12.p2.jsonl", [rev(prev.seq + 1, prev.ts + 5)])
    real = ca.cache_digest
    calls = {"n": 0}

    def flaky(c: sqlite3.Connection) -> str:
        calls["n"] += 1
        return "0" * 64 if calls["n"] == 1 else real(c)

    monkeypatch.setattr(ca, "cache_digest", flaky)
    report = rb.update_cache(conn, root, check=True)
    assert report.mode == "full" and report.fallback_full
    assert report.digest == full_digest(root)


# ---------------------------------------------------------------------------
# Truncated and broken lines (T11, 8.3 rules 7 and 9, B10)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Same key, other content (T14) and undo (T10) through the cache
# ---------------------------------------------------------------------------


def test_T10_an_undo_that_arrives_later_in_another_update_restores_the_state(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    conn, first = memory_cache(root)
    assert conn.execute("SELECT reps FROM cards").fetchone() == (1,)
    append(root, DEV_A, "2026-12.jsonl", [undo(3, T0 + 2, 2)])
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental"
    assert conn.execute("SELECT count(*) FROM cards").fetchone() == (0,)
    assert report.digest == full_digest(root) != first.digest


# ---------------------------------------------------------------------------
# Aliases and the "today" dump (8.4)
# ---------------------------------------------------------------------------


def test_today_dump_of_the_tables_equals_the_dump_of_the_fold() -> None:
    conn, _ = memory_cache(ROOT)
    state = fold_of(ROOT)
    for day in ("2026-11-29", "2026-12-01", "2026-12-03", "2026-12-17"):
        assert ca.today_dump(conn, day) == ca.state_today_dump(state, day)
    assert ca.today_dump(conn, "2026-12-01") != ca.today_dump(conn, "2026-12-17")


# ---------------------------------------------------------------------------
# Local part of the sync procedure (9.4)
# ---------------------------------------------------------------------------


def test_receive_remote_file_replacing_with_other_bytes_rebuilds_the_cache(tmp_path: Path) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0)])
    old = ev.serialize_line(rev(1, T0 + 1), device_id=DEV_B)
    rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", old)
    conn, _ = memory_cache(root)
    new = ev.serialize_line(rev(1, T0 + 1, rating=1), device_id=DEV_B)
    assert new != old
    assert rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", new) == "replaced"
    report = rb.update_cache(conn, root)
    assert report.mode == "full" and report.fallback_full
    assert report.digest == full_digest(root)
