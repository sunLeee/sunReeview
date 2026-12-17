"""Spec tests for ``verify`` levels L0-L3 and the command line (contract 8.4, 8.5, 17).

The fixture is the synthetic records folder of ``tests/fixtures/make_records.py``. A fixed
receipt time (``NOW_MS``) replaces the wall clock, so no test depends on today's date.
"""

from __future__ import annotations

import os
import random
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from _cache_helpers import (
    DEV_A,
    DEV_B,
    NOW_MS,
    SIB,
    T0,
    after,
    append,
    cfg,
    copy_records,
    put,
    rev,
    tag,
    undo,
)

import sunreeview
from sunreeview import cli
from sunreeview import events as ev
from sunreeview import verify as vf
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import rebuild as rb

FIX_A = "d-laptopaaaa22"
FIX_B = "d-phonebbbb222"
FIX_I = "i-importzzzz22"


def run(records: Path, level: str, **kw: object) -> vf.VerifyReport:
    return vf.verify(records, level, now_ms=NOW_MS, **kw)  # type: ignore[arg-type]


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


@pytest.mark.parametrize("level", ["L0", "L1", "L2", "L3"])
def test_the_fixture_passes_every_level(tmp_path: Path, level: str) -> None:
    report = run(fresh(tmp_path), level)
    assert report.ok and report.exit_code == 0
    assert report.findings == []
    assert report.info["files"] == 7
    if level != "L0":
        assert report.info["events"] == 95


def test_levels_are_cumulative_and_a_lower_level_ignores_higher_rules(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    mutate_lines(records / "events" / FIX_A / "2026-12.jsonl", lambda ls: ls[:3] + ls[4:])  # hole
    assert run(records, "L0").ok
    report = run(records, "L1")
    assert report.codes() == {"E_SEQ"} and report.exit_code == 1


def test_level_names_are_case_insensitive_and_unknown_levels_are_refused() -> None:
    assert vf.parse_level("l2") == "L2"
    with pytest.raises(ValueError):
        vf.parse_level("L4")


def test_a_missing_records_folder_is_a_violation_and_a_folder_without_events_is_not(
    tmp_path: Path,
) -> None:
    missing = run(tmp_path / "nope", "L1")
    assert missing.codes() == {"E_PATH"}
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run(empty, "L3").ok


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


def test_L0_symbolic_links_are_refused(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    link = records / "events" / FIX_A / "2027-01.jsonl"
    try:
        link.symlink_to(records / "events" / FIX_A / "2026-11.jsonl")
    except OSError:
        pytest.skip("symbolic links are not available")
    report = run(records, "L0")
    assert ("E_PATH", f"events/{FIX_A}/2027-01.jsonl") in {(f.code, f.path) for f in report.errors}


def test_L0_a_hole_in_the_part_numbers(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    folder = records / "events" / FIX_A
    (folder / "2026-12.p2.jsonl").rename(folder / "2026-12.p3.jsonl")
    report = run(records, "L0")
    assert report.codes() == {"E_PATH"}
    assert "hole" in report.errors[0].detail


def test_L0_names_that_differ_only_in_case(tmp_path: Path) -> None:
    records = tmp_path / "records"
    events = records / "events"
    (events / "d-aaaaaaaaaaaa").mkdir(parents=True)
    try:
        (events / "D-AAAAAAAAAAAA").mkdir()
    except FileExistsError:
        pytest.skip("the file system folds case: two such names cannot exist")
    report = run(records, "L0")
    assert any("case" in f.detail for f in report.errors)


@pytest.mark.parametrize(
    ("label", "line", "code"),
    [
        ("cr", b'{"v":1}\r', "E_SCHEMA"),
        ("bom", b'\xef\xbb\xbf{"v":1}', "E_SCHEMA"),
        ("utf8", b'{"v":1,"x":"\xff"}', "E_SCHEMA"),
        ("empty", b"", "E_SCHEMA"),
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


def test_L0_a_crlf_checkout_flags_every_line(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_I / "2026-11.jsonl"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    report = run(records, "L0")
    assert [f.line for f in report.errors] == [1, 2, 3, 4, 5]
    assert report.codes() == {"E_SCHEMA"}


def test_L0_file_size_limit(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    small = ev.Limits(part_bytes=200, line_bytes=4096)
    report = vf.verify(records, "L0", now_ms=NOW_MS, limits=small)
    assert report.codes() == {"E_SIZE"} and len(report.errors) >= 1
    assert all(f.line is None for f in report.errors)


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


def test_L1_a_missing_seq_is_E_SEQ(tmp_path: Path) -> None:
    records = make(tmp_path, {(DEV_A, "2026-12.jsonl"): [cfg(1, T0), rev(3, T0 + 1)]})
    report = run(records, "L1")
    assert report.codes() == {"E_SEQ"}
    assert report.errors[0].path == f"events/{DEV_A}/2026-12.jsonl" and report.errors[0].line == 2


def test_L1_seq_must_continue_across_months_and_parts(tmp_path: Path) -> None:
    records = make(
        tmp_path,
        {
            (DEV_A, "2026-12.jsonl"): [cfg(1, T0), cfg(2, T0 + 1)],
            (DEV_A, "2026-12.p2.jsonl"): [cfg(3, T0 + 2)],
            (DEV_A, "2027-01.jsonl"): [cfg(4, T0 + 20 * 86_400_000)],
        },
    )
    assert run(records, "L1").ok
    put(records / "events", DEV_A, "2027-01.jsonl", [cfg(5, T0 + 20 * 86_400_000)])
    assert run(records, "L1").codes() == {"E_SEQ"}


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


def test_L1_ts_rules(tmp_path: Path) -> None:
    flat = make(tmp_path / "a", {(DEV_A, "2026-12.jsonl"): [cfg(1, T0), cfg(2, T0)]})
    assert run(flat, "L1").codes() == {"E_TS"}
    back = make(tmp_path / "b", {(DEV_A, "2026-12.jsonl"): [cfg(1, T0), cfg(2, T0 - 1)]})
    assert run(back, "L1").codes() == {"E_TS"}
    low = make(tmp_path / "c", {(DEV_A, "2026-12.jsonl"): [cfg(1, 1_600_000_000_000)]})
    assert run(low, "L1").codes() == {"E_TS"}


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


def test_L1_a_bad_line_does_not_pile_up_seq_errors(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_B / "2026-12.p2.jsonl"
    mutate_lines(path, lambda ls: [ls[0], b"{broken", *ls[1:]])
    report = run(records, "L1")
    assert where(report) == [("L1", "E_SCHEMA", f"events/{FIX_B}/2026-12.p2.jsonl", 2)]


def test_L1_undo_targets_must_exist_and_be_undoable_once(tmp_path: Path) -> None:
    gone = make(tmp_path / "a", {(DEV_A, "2026-12.jsonl"): [cfg(1, T0)]})
    with (gone / "events" / DEV_A / "2026-12.jsonl").open("ab") as handle:
        handle.write(f'{{"v":1,"seq":2,"ts":{T0 + 1},"k":"undo","tgt":7}}\n'.encode())
    assert run(gone, "L1").codes() == {"E_SCHEMA"}
    on_cfg = make(tmp_path / "b", {(DEV_A, "2026-12.jsonl"): [cfg(1, T0), undo(2, T0 + 1, 1)]})
    assert run(on_cfg, "L1").codes() == {"E_SCHEMA"}
    twice = make(
        tmp_path / "c",
        {(DEV_A, "2026-12.jsonl"): [rev(1, T0), undo(2, T0 + 1, 1), undo(3, T0 + 2, 1)]},
    )
    assert run(twice, "L1").codes() == {"E_SCHEMA"}
    fine = make(tmp_path / "d", {(DEV_A, "2026-12.jsonl"): [rev(1, T0), undo(2, T0 + 1, 1)]})
    assert run(fine, "L1").ok


def test_L1_import_device_undo_range_must_hit_a_line(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_I / "2026-11.jsonl"
    mutate_lines(
        path,
        lambda ls: [
            *ls[:4],
            ls[4].replace(
                b'"tgt":3,"td":"' + FIX_I.encode() + b'","to":4',
                b'"tgt":30,"td":"' + FIX_I.encode() + b'","to":40',
            ),
        ],
    )
    report = run(records, "L1")
    assert where(report) == [("L1", "E_SCHEMA", f"events/{FIX_I}/2026-11.jsonl", 5)]
    assert "does not exist" in report.errors[0].detail


def test_L1_a_newer_event_version_is_reported_with_E_FORMAT(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    path = records / "events" / FIX_A / "2026-12.p2.jsonl"
    mutate_lines(path, lambda ls: [ls[0].replace(b'"v":1', b'"v":2', 1), *ls[1:]])
    assert run(records, "L1").codes() == {"E_FORMAT"}
    report = run(records, "L2")
    assert "E_FORMAT" in report.codes("L2")  # the rebuild stops: app update needed
    assert any("app update needed" in f.detail for f in report.errors)


# ---------------------------------------------------------------------------
# L2: rebuild equivalence and fold consistency
# ---------------------------------------------------------------------------


def test_L2_reports_the_digest_of_a_full_rebuild(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    report = run(records, "L2")
    assert report.ok
    assert report.info["digest"] == rb.rebuild_digest(records / "events")
    assert report.info["forks"] > 0  # concurrent answers of the fixture, a diagnostic only


def test_L2_an_order_dependent_fold_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    records = fresh(tmp_path)
    real = fo.fold
    calls = {"n": 0}

    def fake(events: object, aliases: object = None) -> fo.State:
        calls["n"] += 1
        state = real(events, aliases)  # type: ignore[arg-type]
        if calls["n"] >= 4:  # the reversed and the shuffled run of verify
            state.app["d-zzzzzzzzzzzz"] = "9.9.9"
        return state

    monkeypatch.setattr(fo, "fold", fake)
    report = run(records, "L2")
    assert report.codes() == {"E_CACHE"}
    assert {"reversed", "shuffled"} == {
        w for f in report.errors for w in ("reversed", "shuffled") if w in f.detail
    }


def build_cache(records: Path, path: Path) -> str:
    conn = ca.connect(path)
    try:
        return rb.update_cache(conn, records / "events").digest
    finally:
        conn.close()


def test_L2_a_good_cache_file_passes_and_is_not_modified(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    cache = tmp_path / "cache.sqlite"
    build_cache(records, cache)
    before = cache.read_bytes()
    report = run(records, "L2", cache_path=cache)
    assert report.ok and report.info["cache"] == "ok"
    assert cache.read_bytes() == before


def test_L2_a_cache_that_is_behind_is_not_a_violation(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    cache = tmp_path / "cache.sqlite"
    build_cache(records, cache)
    folder = records / "events" / FIX_A / "2026-12.p2.jsonl"
    prev = ev.parse_line(folder.read_bytes().split(b"\n")[-2], device_id=FIX_A)
    append(records / "events", FIX_A, "2026-12.p2.jsonl", [rev(prev.seq + 1, prev.ts + 9)])
    report = run(records, "L2", cache_path=cache)
    assert report.ok and report.info["cache"] == "ok"


def tamper(cache: Path, sql: str) -> None:
    conn = ca.connect(cache)
    conn.execute(sql)
    conn.close()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE cards SET reps = reps + 1 WHERE has_state = 1",
        "UPDATE meta SET value = 'bad' WHERE key = 'digest'",
        "DELETE FROM tags",
        "DELETE FROM events WHERE (file_id, line_no) = "
        "(SELECT file_id, line_no FROM events LIMIT 1)",
        "UPDATE deck_day SET n = n + 1",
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


def test_L2_a_cache_file_that_is_not_a_database(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    cache = tmp_path / "cache.sqlite"
    cache.write_bytes(b"this is not sqlite" * 50)
    report = run(records, "L2", cache_path=cache)
    assert report.codes() == {"E_CACHE"}
    assert run(records, "L2", cache_path=cache, repair=True).info["cache"].startswith("rebuilt")
    assert run(records, "L2", cache_path=cache).ok


def test_L2_a_missing_cache_file_is_fine(tmp_path: Path) -> None:
    report = run(fresh(tmp_path), "L2", cache_path=tmp_path / "none.sqlite")
    assert report.ok and report.info["cache"] == "no cache file"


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


# ---------------------------------------------------------------------------
# L3: scheduler replay (warnings only)
# ---------------------------------------------------------------------------


def test_L3_without_a_scheduler_is_skipped(tmp_path: Path) -> None:
    report = run(fresh(tmp_path), "L3")
    assert report.ok and "skipped" in str(report.info["l3"])


def test_L3_replay_that_agrees_gives_no_warning_and_skips_two_device_cards(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    report = run(records, "L3", replay=lambda prev, r: r.after)  # type: ignore[arg-type,return-value]
    assert report.ok and report.warnings == []
    stats = report.info["l3"]
    assert stats["compared"] > 0 and stats["mismatched"] == 0
    assert stats["skipped_two_devices"] > 0  # the fixture has cards answered on two devices


def test_L3_a_mismatch_is_a_warning_and_never_fails_the_run(tmp_path: Path) -> None:
    records = fresh(tmp_path)

    def wrong(prev: ev.After | None, r: ev.Rev) -> ev.After:
        assert r.after is not None
        return after(ivl=r.after.ivl + 100)

    report = run(records, "L3", replay=wrong)
    assert report.ok and report.exit_code == 0
    assert report.warnings and {f.code for f in report.warnings} == {"W_REPLAY"}
    assert report.info["l3"]["mismatched"] == len(report.warnings)


def single_device(tmp_path: Path, extra: list[ev.Event] | None = None) -> Path:
    first = after(ivl=1, s=1.0)
    second = after(ivl=3, s=2.0)
    events = [
        rev(1, T0, after=first),
        rev(2, T0 + 10, after=second, pe=f"{DEV_A}:1"),
        *(extra or []),
    ]
    return make(tmp_path, {(DEV_A, "2026-12.jsonl"): events})


def test_L3_replays_consecutive_answers_of_one_device_with_the_previous_state(
    tmp_path: Path,
) -> None:
    records = single_device(tmp_path)
    seen: list[tuple[ev.After | None, int]] = []

    def replay(prev: ev.After | None, r: ev.Rev) -> ev.After:
        seen.append((prev, r.seq))
        assert r.after is not None
        return r.after

    report = run(records, "L3", replay=replay)
    assert report.ok and report.info["l3"]["compared"] == 2
    assert seen == [(None, 1), (after(ivl=1, s=1.0), 2)]


def test_L3_tolerance_applies_to_floats(tmp_path: Path) -> None:
    records = single_device(tmp_path)

    def off(prev: ev.After | None, r: ev.Rev) -> ev.After:
        assert r.after is not None
        return after(ivl=r.after.ivl, s=(r.after.s or 0) + 0.0005, d=r.after.d)

    strict = run(records, "L3", replay=off)
    loose = run(records, "L3", replay=off, tolerance=0.001)
    assert len(strict.warnings) == 2 and loose.warnings == []


def test_L3_skips_the_answer_after_a_parameter_change(tmp_path: Path) -> None:
    first = after(ivl=1, s=1.0)
    second = after(ivl=3, s=2.0)
    records = make(
        tmp_path,
        {
            (DEV_A, "2026-12.jsonl"): [
                rev(1, T0, after=first),
                cfg(2, T0 + 5, key="dr", scope="all", val=0.85),
                rev(3, T0 + 10, after=second, pe=f"{DEV_A}:1"),
            ]
        },
    )
    called: list[int] = []

    def replay(prev: ev.After | None, r: ev.Rev) -> ev.After:
        called.append(r.seq)
        return after(ivl=999)  # would be a mismatch if it were compared

    report = run(records, "L3", replay=replay)
    assert called == [1] and report.info["l3"]["skipped_after_param_change"] == 1
    assert len(report.warnings) == 1 and "1" in report.warnings[0].detail


def test_L3_ignores_cancelled_answers_and_cards_with_two_devices(tmp_path: Path) -> None:
    records = make(
        tmp_path,
        {
            (DEV_A, "2026-12.jsonl"): [
                rev(1, T0, after=after(ivl=1)),
                rev(2, T0 + 10, after=after(ivl=2), pe=f"{DEV_A}:1"),
                undo(3, T0 + 11, 2),
                rev(4, T0 + 12, card=SIB, after=after(ivl=5)),
                tag(5, T0 + 13),
            ],
            (DEV_B, "2026-12.jsonl"): [rev(1, T0 + 50, card=SIB, after=after(ivl=9))],
        },
    )
    seen: list[int] = []

    def replay(prev: ev.After | None, r: ev.Rev) -> ev.After:
        seen.append(r.seq)
        assert r.after is not None
        return r.after

    report = run(records, "L3", replay=replay)
    assert report.ok
    assert seen == [1]  # seq 2 is undone, SIB was answered on two devices
    assert report.info["l3"]["skipped_two_devices"] == 2


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vf, "_now_ms", lambda: NOW_MS)


def test_cli_exit_code_is_0_when_verify_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fixed_clock: None
) -> None:
    code = cli.main(["verify", "--level", "L2", str(fresh(tmp_path))])
    out = capsys.readouterr().out
    assert code == 0
    assert out.strip().endswith("verify L2: OK (0 error(s), 0 warning(s))")


def test_cli_exit_code_is_1_for_a_violation_and_names_code_file_and_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fixed_clock: None
) -> None:
    records = fresh(tmp_path)
    mutate_lines(records / "events" / FIX_A / "2026-12.jsonl", lambda ls: ls[:3] + ls[4:])
    code = cli.main(["verify", "--level", "L1", str(records)])
    out = capsys.readouterr().out
    assert code == 1
    assert f"L1 E_SEQ events/{FIX_A}/2026-12.jsonl:4:" in out
    assert "FAILED" in out


def test_cli_default_level_is_L1_and_l3_warnings_keep_exit_code_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fixed_clock: None
) -> None:
    assert cli.main(["verify", str(fresh(tmp_path))]) == 0
    assert "verify L1: OK" in capsys.readouterr().out
    assert cli.main(["verify", "--level", "l3", str(fresh(tmp_path / "x"))]) == 0
    assert "skipped" not in capsys.readouterr().out  # info is not printed, only findings


def test_cli_cache_and_repair_options(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fixed_clock: None
) -> None:
    records = fresh(tmp_path)
    cache = tmp_path / "cache.sqlite"
    build_cache(records, cache)
    assert cli.main(["verify", "--level", "L2", "--cache", str(cache), str(records)]) == 0
    tamper(cache, "UPDATE cards SET reps = reps + 1 WHERE has_state = 1")
    assert cli.main(["verify", "--level", "L2", "--cache", str(cache), str(records)]) == 1
    assert "L2 E_CACHE" in capsys.readouterr().out
    assert (
        cli.main(["verify", "--level", "L2", "--cache", str(cache), "--repair", str(records)]) == 1
    )
    assert cli.main(["verify", "--level", "L2", "--cache", str(cache), str(records)]) == 0


@pytest.mark.parametrize(
    "argv",
    [[], ["verify"], ["verify", "--level", "L9", "x"], ["unknown"], ["verify", "--bad", "x"]],
)
def test_cli_usage_errors_exit_with_2(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(argv) == 2
    assert capsys.readouterr().err


def test_cli_a_missing_records_folder_is_a_violation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["verify", str(tmp_path / "nope")]) == 1
    assert "E_PATH" in capsys.readouterr().out


def test_package_main_exits_with_the_status_of_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["sunreeview", "verify", "--level", "L0", str(fresh(tmp_path))]
    )
    with pytest.raises(SystemExit) as info:
        sunreeview.main()
    assert info.value.code == 0
    monkeypatch.setattr(sys, "argv", ["sunreeview", "verify", str(tmp_path / "nope")])
    with pytest.raises(SystemExit) as bad:
        sunreeview.main()
    assert bad.value.code == 1


def test_the_entry_point_works_in_a_real_process(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    code = "import sys; from sunreeview import main; main()"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    good = subprocess.run(
        [sys.executable, "-c", code, "verify", "--level", "L0", str(records)],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=False,
    )
    assert good.returncode == 0 and "OK" in good.stdout
    mutate_lines(records / "events" / FIX_A / "2026-12.jsonl", lambda ls: [b'{"v":1}\r', *ls[1:]])
    bad = subprocess.run(
        [sys.executable, "-c", code, "verify", "--level", "L0", str(records)],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=False,
    )
    assert bad.returncode == 1 and "E_SCHEMA" in bad.stdout


# ---------------------------------------------------------------------------
# L2 without a cache file runs the incremental path (8.4, L2)
# ---------------------------------------------------------------------------


def test_L2_without_a_cache_file_fails_when_the_incremental_path_is_broken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A broken incremental update must fail ``verify L2 RECORDS`` with no ``--cache``."""
    from sunreeview.store import incremental as inc

    real = inc.refold

    def forgets_most_new_lines(conn: object, new_lines: list[object], **kw: object) -> object:
        return real(conn, new_lines[:1], **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(inc, "refold", forgets_most_new_lines)
    report = run(fresh(tmp_path), "L2")
    assert report.codes("L2") == {"E_CACHE"}
    assert report.exit_code == 1
    assert any("incremental" in f.detail for f in report.errors)


def test_L2_without_a_cache_file_fails_when_the_incremental_path_ignores_new_aliases_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An incremental update that never refolds a group (a no-op) is caught too."""
    from sunreeview.store import incremental as inc

    monkeypatch.setattr(inc, "_write_group", lambda conn, grp, state, deck, nid: (0, nid, 0))
    report = run(fresh(tmp_path), "L2")
    assert report.codes("L2") == {"E_CACHE"}


def test_L2_simulation_leaves_the_records_untouched(tmp_path: Path) -> None:
    records = fresh(tmp_path)
    before = {p: p.read_bytes() for p in records.rglob("*") if p.is_file()}
    assert run(records, "L2").ok
    assert {p: p.read_bytes() for p in records.rglob("*") if p.is_file()} == before


# ---------------------------------------------------------------------------
# L1: an undo range from a line is never walked (robustness)
# ---------------------------------------------------------------------------


def test_L1_an_undo_with_a_huge_range_and_no_target_is_reported_quickly(tmp_path: Path) -> None:
    """One valid line with ``to`` = 2^53-1 must not make verify loop over the range."""
    big = ev.Undo(seq=1, ts=T0, tgt=1, td="i-aaaaaaaaaaaa", to=2**53 - 1)
    records = make(tmp_path, {(DEV_A, "2026-12.jsonl"): [big]})
    started = time.monotonic()
    report = run(records, "L1")
    assert time.monotonic() - started < 5
    assert report.codes() == {"E_SCHEMA"}
    assert "does not exist" in report.errors[0].detail


def test_L1_an_undo_range_with_a_target_inside_it_is_accepted(tmp_path: Path) -> None:
    imp = ev.Rev(
        seq=7, ts=T0 + 7, card=SIB, rating=3, rk=1, ms=0, ivl=1, lastivl=0, fac=0, sched="import"
    )
    # Undo ranges: found at the low end, in the middle, at the high end, and just outside.
    for index, (tgt, to, found) in enumerate(
        [(1, 7, True), (7, 9, True), (3, 2**53 - 1, True), (8, 2**53 - 1, False), (1, 6, False)]
    ):
        files = {
            ("i-aaaaaaaaaaaa", "2026-12.jsonl"): [
                *[cfg(i, T0 + i) for i in range(1, 7)],
                imp,
            ],
            (DEV_A, "2026-12.jsonl"): [
                ev.Undo(seq=1, ts=T0 + 100, tgt=tgt, td="i-aaaaaaaaaaaa", to=to)
            ],
        }
        records = make(tmp_path / f"c{index}", files)
        assert run(records, "L1").ok is found, (tgt, to)


def test_L1_a_td_undo_of_a_normal_device_line_is_checked_like_an_import_one(
    tmp_path: Path,
) -> None:
    """CI-18: ``td`` may name any device of the learner, and its target must exist (V09)."""
    line = rev(1, T0 + 1)
    for index, (tgt, found) in enumerate([(1, True), (2, False)]):
        files = {
            (DEV_A, "2026-12.jsonl"): [line],
            (DEV_B, "2026-12.jsonl"): [undo(1, T0 + 100, tgt, td=DEV_A)],
        }
        report = run(make(tmp_path / f"c{index}", files), "L1")
        assert report.ok is found, tgt
        if not found:
            assert report.codes() == {"E_SCHEMA"} and "does not exist" in report.errors[0].detail
