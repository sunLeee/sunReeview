"""Spec tests for ``verify`` levels L0-L3 and the command line (contract 8.4, 8.5, 17).

The fixture is the synthetic records folder of ``tests/fixtures/make_records.py``. A fixed
receipt time (``NOW_MS``) replaces the wall clock, so no test depends on today's date.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from pathlib import Path

import pytest
from _cache_helpers import (
    DEV_A,
    NOW_MS,
    T0,
    cfg,
    copy_records,
    put,
    rev,
)

from sunreeview import events as ev
from sunreeview import verify as vf
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb

FIX_A = "d-laptopaaaa22"
FIX_B = "d-phonebbbb222"


def run(records: Path, level: str, **kw: object) -> vf.VerifyReport:
    return vf.verify(records, level, now_ms=NOW_MS, **kw)  # type: ignore[arg-type]  # kwargs are forwarded as given by the test


def fresh(tmp_path: Path) -> Path:
    return copy_records(tmp_path)


def make(tmp_path: Path, files: dict[tuple[str, str], list[ev.Event]]) -> Path:
    """A records folder with the given ``(device, file name) -> events``."""
    records = tmp_path / "records"
    for (dev, name), events in files.items():
        put(records / "events", dev, name, events)
    return records


def mutate_lines(path: Path, fn: Callable[[list[bytes]], list[bytes]]) -> None:
    lines = path.read_bytes().split(b"\n")[:-1]
    path.write_bytes(b"".join(line + b"\n" for line in fn(lines)))


def where(report: vf.VerifyReport) -> list[tuple[str, str, str | None, int | None]]:
    return [(f.level, f.code, f.path, f.line) for f in report.errors]


# ---------------------------------------------------------------------------
# The good fixture
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("level", ["L0", "L3"])
def test_the_fixture_passes_every_level(tmp_path: Path, level: str) -> None:
    report = run(fresh(tmp_path), level)
    assert report.ok and report.exit_code == 0
    assert report.findings == []
    assert report.info["files"] == 7
    if level != "L0":
        assert report.info["events"] == 95


# ---------------------------------------------------------------------------
# L0: structure
# ---------------------------------------------------------------------------


def test_L0_paths_and_file_names(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    events = records / "events"
    (events / FIX_A / "notes.txt").write_text("x")
    (events / "not-a-device").mkdir()
    (events / "stray.jsonl").write_text("x")
    report = run(records, "L0")
    got = {(f.code, f.path) for f in report.errors}
    assert got == {
        ("E_PATH", f"events/{FIX_A}/notes.txt"),
        ("E_PATH", "events/not-a-device"),
        ("E_PATH", "events/stray.jsonl"),
    }


@pytest.mark.parametrize(
    ("label", "line", "code"),
    [
        ("cr", b'{"v":1}\r', "E_SCHEMA"),
        ("long", b'{"v":1,"x":"' + b"a" * 5000 + b'"}', "E_SIZE"),
    ],
)
def test_L0_line_format(tmp_path: Path, label: str, line: bytes, code: str) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_B / "2026-12.p2.jsonl"
    mutate_lines(path, lambda ls: [*ls[:1], line, *ls[1:]])
    report = run(records, "L0")
    assert where(report) == [("L0", code, f"events/{FIX_B}/2026-12.p2.jsonl", 2)], label
    # L1 does not report the same line a second time.
    assert [f for f in run(records, "L1").errors if f.level == "L1" and f.line == 2] == []


def test_T11_a_truncated_last_line_is_not_a_violation(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_A / "2026-12.p2.jsonl"
    with path.open("ab") as handle:
        handle.write(b'{"v":1,"seq":99,"ts":17')
    report = run(records, "L3")
    assert report.ok and report.info["truncated_tails"] == 1


# ---------------------------------------------------------------------------
# L1: events
# ---------------------------------------------------------------------------


def test_T14_same_device_and_seq_with_other_content_is_E_SEQ_and_a_fold_warning(
    tmp_path: Path,
) -> None:
    records = make(
        tmp_path,
        {
            (DEV_A, "2026-12.jsonl"): [rev(1, T0, rating=3), cfg(2, T0 + 1)],
            (DEV_A, "2027-01.jsonl"): [rev(1, T0 + 5, rating=1)],
        },
    )
    report = run(records, "L2")
    assert "E_SEQ" in report.codes("L1")
    assert any(f.code == "W_FOLD" and f"{DEV_A}:1" in f.detail for f in report.warnings)


def test_T15_a_future_ts_beyond_ten_minutes_is_E_TS(tmp_path: Path) -> None:
    ten = 600_000
    late = make(tmp_path / "late", {(DEV_A, "2026-12.jsonl"): [cfg(1, NOW_MS + ten + 60_000)]})
    report = run(late, "L1")
    assert report.codes() == {"E_TS"} and report.errors[0].line == 1
    ok = make(tmp_path / "ok", {(DEV_A, "2026-12.jsonl"): [cfg(1, NOW_MS + ten - 60_000)]})
    assert run(ok, "L1").ok


def test_T19_unknown_keys_and_cfg_keys_outside_the_table_are_E_SCHEMA(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_A / "2026-11.jsonl"
    mutate_lines(path, lambda ls: [ls[0].replace(b'"k":"cfg"', b'"k":"cfg","zzz":1'), *ls[1:]])
    report = run(records, "L1")
    assert where(report) == [("L1", "E_SCHEMA", f"events/{FIX_A}/2026-11.jsonl", 1)]
    other = fresh(tmp_path / "other")
    mutate_lines(
        other / "events" / FIX_A / "2026-11.jsonl",
        lambda ls: [ls[0].replace(b'"key":"rollover"', b'"key":"language"'), *ls[1:]],
    )
    assert run(other, "L1").codes() == {"E_SCHEMA"}


# ---------------------------------------------------------------------------
# L2: rebuild equivalence and fold consistency
# ---------------------------------------------------------------------------


def build_cache(records: Path, path: Path) -> str:
    conn = ca.connect(path)
    try:
        return rb.update_cache(conn, records / "events").digest
    finally:
        conn.close()


def tamper(cache: Path, sql: str) -> None:
    conn = ca.connect(cache)
    conn.execute(sql)
    conn.close()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE cards SET reps = reps + 1 WHERE has_state = 1",
        "DELETE FROM tags",
    ],
)
def test_L2_a_damaged_cache_is_E_CACHE_and_repair_rebuilds_it(tmp_path: Path, sql: str) -> None:
    records = fresh(tmp_path)
    cache = tmp_path / "cache.sqlite"
    build_cache(records, cache)
    tamper(cache, sql)
    broken = cache.read_bytes()
    report = run(records, "L2", cache_path=cache)
    assert report.codes() == {"E_CACHE"} and report.exit_code == 1
    assert cache.read_bytes() == broken  # a plain verify never touches the file
    fixed = run(records, "L2", cache_path=cache, repair=True)
    assert fixed.codes() == {"E_CACHE"}  # the run still reports what it found
    assert str(fixed.info["cache"]).startswith("rebuilt")
    assert run(records, "L2", cache_path=cache).ok


def test_T23_L2_incremental_cache_and_full_rebuild_agree_in_100_random_arrivals(
    tmp_path: Path,
) -> None:
    """Files grow in random slices; after every slice the verify says the cache is right."""
    src = fresh(tmp_path)
    rng = random.Random(2323)
    files = [(f.device, f.name, f.path.read_bytes()) for f in rb.list_event_files(src / "events")]
    cache = tmp_path / "cache.sqlite"
    dst = tmp_path / "grow"
    for step in range(100):
        dev, name, data = rng.choice(files)
        path = dst / "events" / dev / name
        path.parent.mkdir(parents=True, exist_ok=True)
        have = path.read_bytes() if path.exists() else b""
        lines = data.split(b"\n")[:-1]
        done = have.count(b"\n")
        if done < len(lines):
            take = rng.randint(1, min(8, len(lines) - done))
            with path.open("ab") as handle:
                handle.write(b"".join(line + b"\n" for line in lines[done : done + take]))
        if rng.random() < 0.5:
            conn = ca.connect(cache)
            rb.update_cache(conn, dst / "events")
            conn.close()
        report = vf.verify(dst, "L2", cache_path=cache, now_ms=NOW_MS)
        assert report.codes("L2") == set(), f"step {step}"
