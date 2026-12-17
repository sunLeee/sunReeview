"""Spec tests for the local event log (contract 6.9, 6.10, 9.1, 9.2, 9.6).

Test names carry the contract's T numbers (section 17): T11 (truncated line), T12 (part
rollover), T13 (device fork). The remaining tests check the writer rules without a T number.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import random
from pathlib import Path

import pytest
from _eventlog_helpers import (
    DAY_MS,
    DEV,
    OTHER_DEV,
    T0,
    all_lines,
    cfg,
    layout_of,
    make_writer,
    month_start_ms,
    rev,
    snapshot,
)
from hypothesis import given, settings
from hypothesis import strategies as st

from sunreeview import events as ev
from sunreeview.store import eventlog as el

HYP = settings(derandomize=True, database=None, max_examples=150, deadline=None)

SMALL = ev.Limits(part_bytes=1000)


def fill(writer: el.EventLogWriter, count: int) -> list[el.AppendResult]:
    """Append ``count`` small events with consecutive ``seq`` and increasing ``ts``."""
    return [writer.append_new(cfg) for _ in range(count)]


# --- layout (9.1) ---------------------------------------------------------


def test_layout_paths_follow_section_9_1(tmp_path: Path) -> None:
    lay = el.LocalLayout.for_user(tmp_path, "1234567")
    root = tmp_path / "sunreeview" / "1234567"
    assert lay.data_dir == root
    assert lay.records_dir == root / "records"
    assert lay.events_dir(DEV) == root / "records" / "events" / DEV
    assert lay.lock_path == root / "lock"
    assert lay.sync_state_path == root / "sync-state.json"
    assert lay.cache_path == root / "cache.sqlite"


@pytest.mark.parametrize("bad", ["", "0", "012", "../x", "a/b", "1" * 17, "12 3"])
def test_layout_rejects_bad_github_id(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ev.EventError) as err:
        el.LocalLayout.for_user(tmp_path, bad)
    assert err.value.code == "E_PATH"


@pytest.mark.parametrize("bad", ["", "..", "d-ABCDEFGHIJKL", "d-aaaaaaaaaaa", "x-aaaaaaaaaaaa"])
def test_layout_rejects_bad_device_id(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ev.EventError) as err:
        layout_of(tmp_path).events_dir(bad)
    assert err.value.code == "E_PATH"


def test_writer_only_accepts_own_device_ids(tmp_path: Path) -> None:
    """Import devices (i-...) never get a live writer."""
    with pytest.raises(ev.EventError) as err:
        make_writer(tmp_path, device_id="i-ab2cd3ef4gh5")
    assert err.value.code == "E_PATH"


def test_writer_writes_only_below_its_own_device_folder(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        fill(writer, 3)
    lay = layout_of(tmp_path)
    assert sorted(p.name for p in lay.events_root.iterdir()) == [DEV]
    assert sorted(p.name for p in lay.events_dir(DEV).iterdir()) == ["2026-12.jsonl"]
    assert lay.lock_path.exists()


# --- basic append and recovery (6.2, 6.10 rule 4) -------------------------


def test_append_writes_canonical_lines_and_reports_offsets(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        first = writer.append_new(cfg)
        second = writer.append_new(rev)
    data = first.path.read_bytes()
    assert data == ev.serialize_line(cfg(1, T0), device_id=DEV) + ev.serialize_line(
        rev(2, T0 + 1), device_id=DEV
    )
    assert (first.offset, first.length) == (0, len(ev.serialize_line(cfg(1, T0))))
    assert second.offset == first.length
    assert second.offset + second.length == len(data)
    assert (first.seq, second.seq, second.ts) == (1, 2, T0 + 1)


def test_ts_follows_the_writing_rule_of_6_2(tmp_path: Path) -> None:
    now = [T0]
    with make_writer(tmp_path, clock=lambda: now[0]) as writer:
        assert writer.append_new(cfg).ts == T0
        assert writer.append_new(cfg).ts == T0 + 1  # same clock: last ts + 1
        now[0] = T0 - 5 * DAY_MS  # the clock goes back (F4)
        assert writer.append_new(cfg).ts == T0 + 2
        # a cache that has seen a later foreign event pushes ts above it
        assert writer.append_new(cfg, max_cached_ts=T0 + 5000).ts == T0 + 5001
        now[0] = T0 + 10_000
        assert writer.append_new(cfg, max_cached_ts=T0 + 5000).ts == T0 + 10_000


def test_recovery_restores_last_seq_and_ts(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        fill(writer, 4)
        last = writer.last_ts
    with make_writer(tmp_path) as again:
        assert (again.last_seq, again.last_ts, again.next_seq) == (4, last, 5)
        result = again.append_new(cfg)
    assert result.seq == 5 and result.ts > (last or 0)
    log = el.read_device_log(layout_of(tmp_path).events_dir(DEV), DEV)
    assert [e.seq for e in log.events] == [1, 2, 3, 4, 5]


def test_new_device_starts_at_seq_one(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        assert (writer.last_seq, writer.last_ts, writer.next_seq) == (0, None, 1)
        with pytest.raises(ev.EventError) as err:
            writer.append(cfg(2, T0))
    assert err.value.code == "E_SEQ"
    assert not layout_of(tmp_path).events_dir(DEV).exists()


def test_append_rejects_seq_holes_repeats_and_ts_not_increasing(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        for seq, ts, code in [
            (3, T0 + 1, "E_SEQ"),  # hole
            (1, T0 + 1, "E_SEQ"),  # repeat
            (2, T0, "E_TS"),  # equal ts
            (2, T0 - 1, "E_TS"),  # smaller ts
            (2, 1_699_999_999_999, "E_TS"),  # below the lower bound
        ]:
            with pytest.raises(ev.EventError) as err:
                writer.append(cfg(seq, ts))
            assert err.value.code == code, (seq, ts)
        assert writer.last_seq == 1
        assert writer.append(cfg(2, T0 + 1)).seq == 2
    assert len(all_lines(layout_of(tmp_path).events_dir(DEV))) == 2


def test_failed_append_leaves_the_file_unchanged(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        before = snapshot(writer.events_dir)
        bad = ev.Cfg(seq=2, ts=T0 + 1, key="app", scope="all", val="not a version")
        with pytest.raises(ev.EventError):
            writer.append(bad)
        assert snapshot(writer.events_dir) == before


def test_writer_needs_to_be_open(tmp_path: Path) -> None:
    writer = make_writer(tmp_path)
    with pytest.raises(el.WriterLockError):
        writer.append(cfg(1, T0))
    writer.open()
    writer.close()
    with pytest.raises(el.WriterLockError):
        writer.append(cfg(1, T0))


def test_line_longer_than_4096_bytes_is_refused(tmp_path: Path) -> None:
    tiny = ev.Limits(line_bytes=100)
    with make_writer(tmp_path, limits=tiny) as writer:
        with pytest.raises(ev.EventError) as err:
            writer.append(rev(1, T0))
        assert err.value.code == "E_SIZE"
        assert writer.last_seq == 0


# --- append-only (6.1 rule 5) ---------------------------------------------


def test_existing_bytes_never_change_between_appends(tmp_path: Path) -> None:
    rng = random.Random(20261217)
    seen: dict[str, bytes] = {}
    with make_writer(tmp_path, limits=SMALL, durable=False) as writer:
        for _ in range(120):
            make = rng.choice([cfg, rev])
            ts = writer.next_ts() + rng.choice([0, 0, 1, 50, 3 * DAY_MS])
            writer.append(make(writer.next_seq, ts))
            now = snapshot(writer.events_dir)
            for name, old in seen.items():
                assert now[name].startswith(old), name
            seen = now
    assert len(seen) > 3  # the run used several parts and months


def test_writer_never_opens_a_file_in_truncating_mode(tmp_path: Path) -> None:
    """Only append mode and the tail cut are used: no seek-and-overwrite."""
    flags: list[int] = []
    real_open = os.open

    def spy(path: str | os.PathLike[str], flag: int, *args: int) -> int:
        if str(path).endswith(".jsonl"):
            flags.append(flag)
        return real_open(path, flag, *args)

    with make_writer(tmp_path) as writer:
        fill(writer, 2)
    mp = pytest.MonkeyPatch()
    mp.setattr(os, "open", spy)
    try:
        with make_writer(tmp_path) as writer:
            fill(writer, 3)
    finally:
        mp.undo()
    assert flags
    assert all(f & os.O_APPEND and not f & os.O_TRUNC for f in flags if f & os.O_WRONLY)


# --- T11 truncated last line (6.1 rule 6, 6.10 rule 2) --------------------


def test_T11_reader_ignores_truncated_last_line(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        fill(writer, 3)
        path = writer.events_dir / "2026-12.jsonl"
    complete = path.read_bytes()
    tail = b'{"v":1,"seq":4,"ts":17974'
    path.write_bytes(complete + tail)
    log = el.read_device_log(path.parent, DEV)
    assert [e.seq for e in log.events] == [1, 2, 3]
    (part,) = log.parts
    assert part.size == len(complete) + len(tail) and part.complete_size == len(complete)


def test_T11_writer_cuts_the_truncated_line_before_appending(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        fill(writer, 3)
        path = writer.events_dir / "2026-12.jsonl"
    complete = path.read_bytes()
    path.write_bytes(complete + b'{"v":1,"seq":4,"ts":17974')
    with make_writer(tmp_path) as writer:
        assert writer.last_seq == 3
        assert path.read_bytes() == complete  # cut at open, before any append
        result = writer.append_new(cfg)
    data = path.read_bytes()
    assert data.startswith(complete) and data.endswith(b"\n")
    assert result.offset == len(complete) and result.seq == 4
    assert [e.seq for e in el.read_device_log(path.parent, DEV).events] == [1, 2, 3, 4]


def test_T11_truncated_line_that_is_valid_json_without_lf_is_cut(tmp_path: Path) -> None:
    """A complete-looking last line without its LF is a truncated line too (6.1 rule 6)."""
    with make_writer(tmp_path) as writer:
        fill(writer, 2)
        path = writer.events_dir / "2026-12.jsonl"
    complete = path.read_bytes()
    path.write_bytes(complete + ev.serialize_line(cfg(3, T0 + 100)).rstrip(b"\n"))
    with make_writer(tmp_path) as writer:
        assert writer.last_seq == 2
        assert writer.append_new(cfg).seq == 3
    assert path.read_bytes().startswith(complete)
    assert [e.seq for e in el.read_device_log(path.parent, DEV).events] == [1, 2, 3]


def test_T11_file_with_only_a_truncated_line_becomes_empty_and_recovers(tmp_path: Path) -> None:
    path = layout_of(tmp_path).events_dir(DEV) / "2026-12.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"v":1,"seq":1,"ts":1797')
    with make_writer(tmp_path) as writer:
        assert (writer.last_seq, writer.last_ts) == (0, None)
        assert path.read_bytes() == b""
        assert writer.append_new(cfg).offset == 0
    assert [e.seq for e in el.read_device_log(path.parent, DEV).events] == [1]


def test_T11_truncated_line_is_cut_before_a_rollover_to_the_next_part(tmp_path: Path) -> None:
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 5)
        path = writer.events_dir / "2026-12.jsonl"
    complete = path.read_bytes()
    path.write_bytes(complete + b'{"v":1,"se')
    with make_writer(tmp_path, limits=SMALL) as writer:
        results = fill(writer, 30)
    assert path.read_bytes().startswith(complete)
    assert b'{"v":1,"se{' not in path.read_bytes() and path.read_bytes().endswith(b"\n")
    assert results[-1].part.part > 1


@given(st.binary(min_size=1, max_size=300).filter(lambda b: b"\n" not in b))
@HYP
def test_T11_any_tail_without_lf_is_cut_and_never_breaks_seq(tail: bytes) -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with make_writer(root) as writer:
            fill(writer, 2)
            path = writer.events_dir / "2026-12.jsonl"
        complete = path.read_bytes()
        path.write_bytes(complete + tail)
        with make_writer(root) as writer:
            assert writer.last_seq == 2
            writer.append_new(cfg)
        data = path.read_bytes()
        assert data.startswith(complete) and data[len(complete) :].startswith(b'{"v":1,"seq":3')
        assert [e.seq for e in el.read_device_log(path.parent, DEV).events] == [1, 2, 3]


def test_T11_garbage_in_a_complete_last_line_stops_the_writer(tmp_path: Path) -> None:
    """A bad complete line is corruption, not a torn write. The writer refuses to continue."""
    with make_writer(tmp_path) as writer:
        fill(writer, 2)
        path = writer.events_dir / "2026-12.jsonl"
    before = path.read_bytes() + b"not json\n"
    path.write_bytes(before)
    with pytest.raises(ev.EventError) as err:
        make_writer(tmp_path).open()
    assert "2026-12.jsonl" in str(err.value) and err.value.line_no == 3
    assert path.read_bytes() == before
    # the failed open did not leave the lock behind
    path.write_bytes(before[: -len(b"not json\n")])
    make_writer(tmp_path).open().close()


# --- T12 rollover (6.9) ---------------------------------------------------


def test_T12_roll_over_before_the_file_reaches_the_limit(tmp_path: Path) -> None:
    limits = ev.Limits(part_bytes=1000)
    with make_writer(tmp_path, limits=limits, durable=False) as writer:
        results = fill(writer, 40)
    sizes: dict[str, int] = {}
    for name, data in snapshot(writer.events_dir).items():
        sizes[name] = len(data)
        assert len(data) < 1000, name  # "before it reaches" the limit
    assert list(sizes) == [
        "2026-12.jsonl",
        "2026-12.p2.jsonl",
        "2026-12.p3.jsonl",
        "2026-12.p4.jsonl",
    ]
    # each part is as full as it can be: one more line would have reached the limit
    for name in list(sizes)[:-1]:
        assert sizes[name] + 85 >= 1000
    assert [r.part.part for r in results] == sorted(r.part.part for r in results)


def test_T12_default_limit_is_512_kib_and_parts_stay_below_it(tmp_path: Path) -> None:
    assert ev.PART_MAX_BYTES == 524_288 == el.DEFAULT_LIMITS.part_bytes
    with make_writer(tmp_path, durable=False) as writer:
        for _ in range(1500):  # about 370 bytes per rev: roughly 555 KB
            writer.append(rev(writer.next_seq, writer.next_ts()))
    files = snapshot(writer.events_dir)
    assert sorted(files) == ["2026-12.jsonl", "2026-12.p2.jsonl"]
    assert all(len(data) < 524_288 for data in files.values())
    assert len(files["2026-12.jsonl"]) + 400 > 524_288 - 100  # filled to the brim


def test_T12_exact_boundary_a_line_that_would_reach_the_limit_opens_the_next_part(
    tmp_path: Path,
) -> None:
    line = len(ev.serialize_line(cfg(1, T0)))
    limits = ev.Limits(part_bytes=3 * line)
    with make_writer(tmp_path, limits=limits) as writer:
        fill(writer, 5)
    sizes = {n: len(d) for n, d in snapshot(writer.events_dir).items()}
    # 2 lines fit (2 * line < 3 * line); the third would reach exactly 3 * line
    assert sizes == {
        "2026-12.jsonl": 2 * line,
        "2026-12.p2.jsonl": 2 * line,
        "2026-12.p3.jsonl": line,
    }


def test_T12_seq_continues_across_parts_and_the_reader_gives_the_same_events(
    tmp_path: Path,
) -> None:
    root_a, root_b = tmp_path / "a", tmp_path / "b"
    root_a.mkdir()
    root_b.mkdir()
    with make_writer(root_a, limits=SMALL, durable=False) as parted:
        with make_writer(root_b, durable=False) as single:
            for _ in range(60):
                parted.append(rev(parted.next_seq, parted.next_ts()))
                single.append(rev(single.next_seq, single.next_ts()))
    log_a = el.read_device_log(parted.events_dir, DEV)
    log_b = el.read_device_log(single.events_dir, DEV)
    assert len(log_a.parts) > 3 and len(log_b.parts) == 1
    assert log_a.events == log_b.events  # the fold input does not depend on the split
    assert [e.seq for e in log_a.events] == list(range(1, 61))
    assert log_a.last_seq == 60


def test_T12_part_numbers_stop_at_99(tmp_path: Path) -> None:
    line = len(ev.serialize_line(cfg(1, T0)))
    limits = ev.Limits(part_bytes=line + 1)  # one line per part
    with make_writer(tmp_path, limits=limits, durable=False) as writer:
        fill(writer, 99)
        assert writer.events_dir.joinpath("2026-12.p99.jsonl").exists()
        with pytest.raises(ev.EventError) as err:
            fill(writer, 1)
        assert err.value.code == "E_SIZE"
        assert writer.last_seq == 99
    assert len(snapshot(writer.events_dir)) == 99


def test_T12_new_month_opens_a_new_part_one_and_seq_continues(tmp_path: Path) -> None:
    jan = month_start_ms(2027, 1)
    with make_writer(tmp_path, limits=SMALL, durable=False) as writer:
        fill(writer, 15)
        r_dec = writer.append(cfg(writer.next_seq, jan - 1))  # last ms of December (UTC)
        r_jan = writer.append(cfg(writer.next_seq, jan))  # first ms of January
        r_next = writer.append(cfg(writer.next_seq, jan + 5))
    assert r_dec.path.name.startswith("2026-12")
    assert r_jan.path.name == "2027-01.jsonl" and r_next.path.name == "2027-01.jsonl"
    assert (r_jan.seq, r_jan.offset) == (r_dec.seq + 1, 0)
    log = el.read_device_log(writer.events_dir, DEV)
    assert [e.seq for e in log.events] == list(range(1, 19))
    with make_writer(tmp_path, limits=SMALL) as again:
        assert again.last_seq == 18 and again.append_new(cfg).path.name == "2027-01.jsonl"


def test_T12_clock_going_back_never_writes_an_older_month_file(tmp_path: Path) -> None:
    jan = month_start_ms(2027, 1)
    with make_writer(tmp_path, clock=lambda: T0) as writer:
        writer.append(cfg(1, jan + 10))
        # now() is December again, but ts must stay above the last ts: January file
        result = writer.append_new(cfg)
    assert result.ts == jan + 11 and result.path.name == "2027-01.jsonl"


def test_T12_recovery_through_an_empty_newest_part(tmp_path: Path) -> None:
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 20)
        last_seq, last_ts = writer.last_seq, writer.last_ts
    newest = max(writer.events_dir.iterdir(), key=lambda p: el.parse_part_file_name(p.name))
    newest.write_bytes(b"")
    state = el.recover_state(writer.events_dir, DEV)
    assert state.last_seq < last_seq and state.latest is not None
    # restore a state where the newest part is empty but a later one is expected
    with make_writer(tmp_path, limits=SMALL) as again:
        assert again.last_seq == state.last_seq
        r = again.append_new(cfg)
        assert r.seq == state.last_seq + 1 and r.path == newest
    assert last_ts is not None


def test_T12_part_gap_is_an_error(tmp_path: Path) -> None:
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 30)
    (writer.events_dir / "2026-12.p2.jsonl").unlink()
    with pytest.raises(ev.EventError) as err:
        el.list_parts(writer.events_dir)
    assert err.value.code == "E_PATH"
    with pytest.raises(ev.EventError):
        make_writer(tmp_path, limits=SMALL).open()


def test_T12_stray_files_are_ignored(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer:
        fill(writer, 2)
    for name in [
        ".DS_Store",
        "notes.txt",
        "2026-13.jsonl",
        "2026-12.p1.jsonl",
        "2026-12.jsonl.bak",
    ]:
        (writer.events_dir / name).write_bytes(b"junk")
    assert [str(p) for p in el.list_parts(writer.events_dir)] == ["2026-12.jsonl"]


def test_seq_hole_between_parts_is_found(tmp_path: Path) -> None:
    with make_writer(tmp_path, limits=SMALL, durable=False) as writer:
        fill(writer, 30)
    p3 = writer.events_dir / "2026-12.p3.jsonl"
    original = p3.read_bytes()
    p3.write_bytes(original.split(b"\n", 1)[1])  # drop the first line of the newest part
    with pytest.raises(ev.EventError) as err:
        el.read_device_log(writer.events_dir, DEV)
    assert err.value.code == "E_SEQ"
    with pytest.raises(ev.EventError) as err2:
        make_writer(tmp_path, limits=SMALL).open()  # the newest two parts are checked at start
    assert err2.value.code == "E_SEQ"
    # the failed open did not leave the lock behind
    p3.write_bytes(original)
    make_writer(tmp_path, limits=SMALL).open().close()


def test_first_line_of_a_device_must_have_seq_one(tmp_path: Path) -> None:
    path = layout_of(tmp_path).events_dir(DEV) / "2026-12.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(ev.serialize_line(cfg(2, T0), device_id=DEV))
    with pytest.raises(ev.EventError) as err:
        make_writer(tmp_path).open()
    assert err.value.code == "E_SEQ"


def test_reader_checks_files_of_foreign_devices_too(tmp_path: Path) -> None:
    with make_writer(tmp_path, device_id=OTHER_DEV) as writer:
        fill(writer, 3)
    log = el.read_device_log(writer.events_dir, OTHER_DEV)
    assert log.device_id == OTHER_DEV and log.last_seq == 3
    assert el.list_devices(layout_of(tmp_path).events_root) == [OTHER_DEV]


def test_list_devices_sorted_and_ignores_other_entries(tmp_path: Path) -> None:
    root = layout_of(tmp_path).events_root
    for name in ["d-bbbbbbbbbbbb", "d-aaaaaaaaaaaa", "i-ab2cd3ef4gh5"]:
        (root / name).mkdir(parents=True)
    (root / "stray").mkdir()
    (root / "file.txt").write_bytes(b"x")
    assert el.list_devices(root) == ["d-aaaaaaaaaaaa", "d-bbbbbbbbbbbb", "i-ab2cd3ef4gh5"]
    assert el.list_devices(root / "missing") == []


# --- fsync (6.10 rule 3) --------------------------------------------------


def test_each_append_is_flushed_and_a_new_file_flushes_its_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(el, "full_fsync", lambda fd: calls.append("file"))
    monkeypatch.setattr(el, "fsync_dir", lambda p: calls.append(f"dir:{p.name}"))
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        assert calls == ["file", f"dir:{DEV}", "dir:events"]
        calls.clear()
        writer.append(cfg(2, T0 + 1))  # same file: no directory flush
        assert calls == ["file"]


def test_a_new_part_flushes_its_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 5)
        monkeypatch.setattr(el, "full_fsync", lambda fd: calls.append("file"))
        monkeypatch.setattr(el, "fsync_dir", lambda p: calls.append("dir"))
        fill(writer, 30)
    assert calls.count("dir") == len(snapshot(writer.events_dir)) - 1
    assert calls.count("file") >= 30


def test_full_fsync_uses_F_FULLFSYNC_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    seen: list[tuple[int, int]] = []
    fsynced: list[int] = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(el.fcntl, "fcntl", lambda fd, code: seen.append((fd, code)) or 0)
    monkeypatch.setattr(os, "fsync", fsynced.append)
    el.full_fsync(7)
    assert seen == [(7, 51)] and fsynced == []  # F_FULLFSYNC is 51 on macOS


def test_full_fsync_falls_back_to_fsync(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    fsynced: list[int] = []

    def refuse(fd: int, code: int) -> int:
        raise OSError("not supported")

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(el.fcntl, "fcntl", refuse)
    monkeypatch.setattr(os, "fsync", fsynced.append)
    el.full_fsync(9)
    assert fsynced == [9]
    fsynced.clear()
    monkeypatch.setattr(sys, "platform", "linux")
    el.full_fsync(3)
    assert fsynced == [3]


def test_fsync_dir_flushes_a_real_directory(tmp_path: Path) -> None:
    el.fsync_dir(tmp_path)  # must not raise


def test_failed_write_is_rolled_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        before = snapshot(writer.events_dir)
        real_write = os.write

        def half_write(fd: int, data: bytes | memoryview) -> int:
            real_write(fd, bytes(data)[:20])
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(os, "write", half_write)
        with pytest.raises(OSError):
            writer.append(cfg(2, T0 + 1))
        monkeypatch.undo()
        assert snapshot(writer.events_dir) == before
        assert writer.last_seq == 1
        assert writer.append(cfg(2, T0 + 1)).seq == 2


def test_partial_os_writes_are_completed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_write = os.write

    def short_write(fd: int, data: bytes | memoryview) -> int:
        return real_write(fd, bytes(data)[:7])

    monkeypatch.setattr(os, "write", short_write)
    with make_writer(tmp_path) as writer:
        writer.append(rev(1, T0))
    monkeypatch.undo()
    assert (writer.events_dir / "2026-12.jsonl").read_bytes() == ev.serialize_line(
        rev(1, T0), device_id=DEV
    )


# --- T13 device fork (9.6), pure functions --------------------------------

L1, L2, L3, L4 = (ev.serialize_line(cfg(i, T0 + i), device_id=DEV) for i in range(1, 5))


def test_T13_same_bytes_is_in_sync() -> None:
    local = L1 + L2
    cmp = el.compare_with_server(local, local)
    assert cmp.status is el.ForkStatus.IN_SYNC and cmp.tail_offset is None
    assert el.unsent_lines(local, local) == []


def test_T13_server_prefix_means_local_ahead_and_gives_the_tail_offset() -> None:
    cmp = el.compare_with_server(L1 + L2 + L3, L1)
    assert cmp.status is el.ForkStatus.LOCAL_AHEAD
    assert cmp.tail_offset == len(L1) and (L1 + L2 + L3)[cmp.tail_offset :] == L2 + L3
    assert el.unsent_lines(L1 + L2 + L3, L1) == [L2, L3]


def test_T13_empty_server_file_is_a_prefix_of_everything() -> None:
    assert el.compare_with_server(L1, b"").status is el.ForkStatus.LOCAL_AHEAD
    assert el.compare_with_server(b"", b"").status is el.ForkStatus.IN_SYNC


def test_T13_other_install_wrote_a_different_line_is_a_fork() -> None:
    foreign = ev.serialize_line(cfg(2, T0 + 99), device_id=DEV)  # same seq, other content
    cmp = el.compare_with_server(L1 + L2 + L3, L1 + foreign)
    assert cmp.status is el.ForkStatus.DIVERGED
    assert (cmp.common_lines, cmp.common_bytes) == (1, len(L1))
    assert cmp.server_ahead  # the server has a line after the common prefix that we lack
    assert el.unsent_lines(L1 + L2 + L3, L1 + foreign) == [L2, L3]


def test_T13_restored_backup_where_the_server_is_ahead_is_a_fork() -> None:
    cmp = el.compare_with_server(L1 + L2, L1 + L2 + L3)
    assert cmp.status is el.ForkStatus.DIVERGED and cmp.server_ahead
    assert (cmp.common_lines, cmp.tail_offset) == (2, None)
    assert el.unsent_lines(L1 + L2, L1 + L2 + L3) == []


def test_T13_a_server_file_that_does_not_end_with_lf_is_not_a_base() -> None:
    cmp = el.compare_with_server(L1 + L2, (L1 + L2)[:-5])
    assert cmp.status is el.ForkStatus.DIVERGED


def test_T13_truncated_local_tail_is_not_compared() -> None:
    cmp = el.compare_with_server(L1 + L2 + b'{"v":1,"se', L1 + L2)
    assert cmp.status is el.ForkStatus.IN_SYNC and cmp.local_size == len(L1 + L2)
    assert el.unsent_lines(L1 + L2 + b'{"v":1', L1) == [L2]


def test_T13_digest_comparison_matches_the_byte_comparison() -> None:
    local = L1 + L2 + L3
    size, sha = el.file_digest(L1)
    assert el.compare_with_server_digest(local, size, sha) is el.ForkStatus.LOCAL_AHEAD
    size, sha = el.file_digest(local)
    assert el.compare_with_server_digest(local, size, sha) is el.ForkStatus.IN_SYNC
    assert el.compare_with_server_digest(local, 0, hashlib.sha256(b"").hexdigest()) is (
        el.ForkStatus.LOCAL_AHEAD
    )
    size, sha = el.file_digest(L1 + L4)  # different second line
    assert el.compare_with_server_digest(local, size, sha) is el.ForkStatus.DIVERGED
    size, sha = el.file_digest(local + L4)  # server is longer
    assert el.compare_with_server_digest(local, size, sha) is el.ForkStatus.DIVERGED
    size, sha = el.file_digest(local[: len(L1) + 5])  # prefix, but not on a line end
    assert el.compare_with_server_digest(local, size, sha) is el.ForkStatus.DIVERGED
    assert el.compare_with_server_digest(local, -1, sha) is el.ForkStatus.DIVERGED


def test_T13_digest_of_known_bytes() -> None:
    assert el.file_digest(b"") == (0, hashlib.sha256(b"").hexdigest())
    assert el.file_digest(b"abc")[0] == 3


def test_T13_two_installs_with_one_device_id_are_detected_on_real_files(tmp_path: Path) -> None:
    """Copy a data dir, let both copies write, then compare one copy with the other as 'server'."""
    import shutil

    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    with make_writer(a) as writer:
        fill(writer, 3)
    shutil.copytree(a, b)
    with make_writer(a) as writer_a:
        writer_a.append(cfg(4, T0 + 1000))
    with make_writer(b) as writer_b:
        writer_b.append(cfg(4, T0 + 2000))  # same (device, seq), different content
    file_a = (writer_a.events_dir / "2026-12.jsonl").read_bytes()
    file_b = (writer_b.events_dir / "2026-12.jsonl").read_bytes()
    server = file_a  # the first install uploaded first
    cmp = el.compare_with_server(file_b, server)
    assert cmp.status is el.ForkStatus.DIVERGED and cmp.common_lines == 3
    (unsent,) = el.unsent_lines(file_b, server)
    assert ev.parse_line(unsent, device_id=DEV).seq == 4
    # the first install is simply ahead of its own earlier upload
    assert el.compare_with_server(file_a, file_b[: cmp.common_bytes]).status is (
        el.ForkStatus.LOCAL_AHEAD
    )


@given(
    st.lists(st.integers(1, 30), min_size=0, max_size=8),
    st.lists(st.integers(1, 30), min_size=0, max_size=8),
    st.lists(st.integers(1, 30), min_size=0, max_size=8),
)
@HYP
def test_T13_property_prefix_classification(
    common: list[int], mine: list[int], theirs: list[int]
) -> None:
    def blob(sizes: list[int], tag: bytes) -> bytes:
        return b"".join(tag * n + b"\n" for n in sizes)

    shared = blob(common, b"c")
    local = shared + blob(mine, b"m")
    server = shared + blob(theirs, b"s")
    cmp = el.compare_with_server(local, server)
    if not mine and not theirs:
        expected = el.ForkStatus.IN_SYNC
    elif not theirs:
        expected = el.ForkStatus.LOCAL_AHEAD
    else:
        expected = el.ForkStatus.DIVERGED
    assert cmp.status is expected
    assert cmp.common_lines >= len(common)
    assert local.startswith(local[: cmp.common_bytes]) and server.startswith(
        local[: cmp.common_bytes]
    )
    if cmp.status is el.ForkStatus.LOCAL_AHEAD:
        assert local[: cmp.tail_offset or 0] == server
    assert b"".join(el.unsent_lines(local, server)) == local[cmp.common_bytes :]
    size, sha = el.file_digest(server)
    assert el.compare_with_server_digest(local, size, sha) is cmp.status


def test_T13_fixed_seed_random_fork_cases() -> None:
    rng = random.Random(1217)
    lines = [ev.serialize_line(cfg(i, T0 + i), device_id=DEV) for i in range(1, 40)]
    for _ in range(200):
        n = rng.randrange(0, 20)
        local = b"".join(lines[:n])
        k = rng.randrange(0, 20)
        server = b"".join(lines[:k])
        cmp = el.compare_with_server(local, server)
        want = (
            el.ForkStatus.IN_SYNC
            if k == n
            else el.ForkStatus.LOCAL_AHEAD
            if k < n
            else el.ForkStatus.DIVERGED
        )
        assert cmp.status is want


# --- a failed append never leaves the writer unusable (6.10 rule 3) --------------


def _fail_once(monkeypatch: pytest.MonkeyPatch, fail_on: int = 1) -> list[int]:
    """Make ``_write_all`` raise ENOSPC on its ``fail_on``-th call; return the call counter."""
    import errno

    real = el._write_all
    calls = [0]

    def flaky(fd: int, data: bytes) -> None:
        calls[0] += 1
        if calls[0] == fail_on:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(fd, data)

    monkeypatch.setattr(el, "_write_all", flaky)
    return calls


def test_a_failed_first_write_of_a_new_device_file_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_once(monkeypatch)
    with make_writer(tmp_path) as writer:
        with pytest.raises(el.AppendError) as info:
            writer.append(cfg(1, T0))
        assert isinstance(info.value, OSError)
        assert not list(writer.events_dir.glob("*.jsonl"))  # no empty leftover
        assert writer.last_seq == 0
        writer.append(cfg(1, T0))  # the same event goes in now
        assert writer.last_seq == 1
    assert all_lines(layout_of(tmp_path).events_dir(DEV))[0]["seq"] == 1


def test_a_failed_first_write_of_a_new_month_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    january = month_start_ms(2027, 1) + 5
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        _fail_once(monkeypatch)
        with pytest.raises(el.AppendError):
            writer.append(cfg(2, january))
        assert sorted(snapshot(writer.events_dir)) == ["2026-12.jsonl"]
        writer.append(cfg(2, january))
        writer.append(cfg(3, january + 1))
        assert sorted(snapshot(writer.events_dir)) == ["2026-12.jsonl", "2027-01.jsonl"]
    with make_writer(tmp_path) as again:  # a restart finds a consistent log
        assert again.last_seq == 3


def test_a_failed_first_write_of_a_new_part_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 5)
        parts = len(snapshot(writer.events_dir))
        # Fail the first write that has to create a file, whichever append that is.
        import errno

        real = el._write_all
        state = {"armed": True}

        def flaky(fd: int, data: bytes) -> None:
            if state["armed"] and os.fstat(fd).st_size == 0:
                state["armed"] = False
                raise OSError(errno.EIO, "I/O error")
            real(fd, data)

        monkeypatch.setattr(el, "_write_all", flaky)
        failed = False
        for _ in range(40):
            try:
                writer.append_new(cfg)
            except el.AppendError:
                failed = True
                assert len(snapshot(writer.events_dir)) == parts  # no empty file was left
                writer.append_new(cfg)  # and the retry works
                break
            parts = len(snapshot(writer.events_dir))
        assert failed
        fill(writer, 3)
    log = el.read_device_log(layout_of(tmp_path).events_dir(DEV), DEV)
    assert [e.seq for e in log.events] == list(range(1, len(log.events) + 1))


def test_a_failed_directory_flush_keeps_the_written_line_and_its_seq(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line is on disk when only the folder flush fails: the next seq must not repeat."""

    def refuse(path: Path) -> None:
        raise OSError(5, "I/O error")

    monkeypatch.setattr(el, "fsync_dir", refuse)
    with make_writer(tmp_path) as writer:
        with pytest.raises(el.AppendError):
            writer.append(cfg(1, T0))
        assert writer.last_seq == 1  # the line is in the file
        monkeypatch.undo()
        writer.append_new(cfg)  # seq 2, not a second seq 1
    seqs = [row["seq"] for row in all_lines(layout_of(tmp_path).events_dir(DEV))]
    assert seqs == [1, 2]


# --- durability steps of the writer (6.10 rules 2 and 3) -------------------------


def test_cutting_a_truncated_last_line_is_flushed_before_the_writer_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with make_writer(tmp_path) as writer:
        fill(writer, 2)
    path = layout_of(tmp_path).events_dir(DEV) / "2026-12.jsonl"
    whole = path.read_bytes()
    path.write_bytes(whole + b'{"v":1,"seq":3')  # a crash in the middle of a line
    steps: list[str] = []
    real_truncate = os.ftruncate
    monkeypatch.setattr(os, "ftruncate", lambda fd, n: (steps.append("cut"), real_truncate(fd, n)))
    monkeypatch.setattr(el, "full_fsync", lambda fd: steps.append("flush"))
    with make_writer(tmp_path) as writer:
        assert steps == ["cut", "flush"]  # the cut is flushed at open, before any append
        assert path.read_bytes() == whole
        steps.clear()
        # The same repair happens before an append when the tail was cut while the writer ran.
        path.write_bytes(whole + b'{"v":1,"seq":3')
        writer.append_new(cfg)
        assert steps[:2] == ["cut", "flush"]


def test_a_new_file_is_created_exclusively(tmp_path: Path) -> None:
    """If the next part appeared by a race, the writer refuses to append to it."""
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 1)
        foreign = writer.events_dir / "2026-12.p2.jsonl"
        foreign.write_bytes(b"not ours\n")
        with pytest.raises(FileExistsError):
            fill(writer, 30)  # the first append that needs part 2
        assert foreign.read_bytes() == b"not ours\n"
        assert writer.last_seq < 30


# --- T13: resolving a device fork (9.6 steps 3 to 6) ----------------------------

NEW_DEV = "d-newdevice222"


def _rev(seq: int, ts: int, **kw: object) -> ev.Event:
    import dataclasses

    base = rev(seq, ts)
    assert isinstance(base, ev.Rev)
    return dataclasses.replace(base, **kw)  # type: ignore[arg-type]


def _write_local(tmp_path: Path, events: list[ev.Event], **writer_kw: object) -> Path:
    with make_writer(tmp_path, **writer_kw) as writer:
        for e in events:
            writer.append(e)
    return layout_of(tmp_path).events_dir(DEV)


def _lines(events: list[ev.Event], dev: str = DEV) -> bytes:
    return b"".join(ev.serialize_line(e, device_id=dev) for e in events)


def _device_pairs(folder: Path, dev: str) -> list[tuple[str, ev.Event]]:
    out: list[tuple[str, ev.Event]] = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.jsonl")):
            for raw in path.read_bytes().split(b"\n")[:-1]:
                parsed = ev.parse_line(raw, device_id=dev)
                assert not isinstance(parsed, ev.UnknownEvent)
                out.append((dev, parsed))
    return out


def test_T13_the_unsent_lines_move_to_a_new_device_and_the_old_files_return_to_the_server(
    tmp_path: Path,
) -> None:
    january = month_start_ms(2027, 1)
    local_events = [
        _rev(1, T0),
        _rev(2, T0 + 1),
        _rev(3, T0 + 2),
        _rev(4, T0 + 3),
        _rev(5, january + 1),
        _rev(6, january + 2),
    ]
    old_dir = _write_local(tmp_path, local_events)
    assert sorted(snapshot(old_dir)) == ["2026-12.jsonl", "2027-01.jsonl"]
    # The other install wrote different lines 3 and 4 on the same device id.
    server = {
        "2026-12.jsonl": _lines(
            [*local_events[:2], _rev(3, T0 + 2, ms=7777), _rev(4, T0 + 9, ms=7777)]
        )
    }
    lay = layout_of(tmp_path)
    result = el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    assert result.forked and result.new_device_id == NEW_DEV
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (4, 0, 0)
    assert result.seq_map == {3: 1, 4: 2, 5: 3, 6: 4}
    # The new device holds the unsent lines: seq from 1, ts kept, files chosen by ts.
    new_dir = lay.events_dir(NEW_DEV)
    assert sorted(snapshot(new_dir)) == ["2026-12.jsonl", "2027-01.jsonl"]
    assert [(e.seq, e.ts) for _, e in _device_pairs(new_dir, NEW_DEV)] == [
        (1, T0 + 2),
        (2, T0 + 3),
        (3, january + 1),
        (4, january + 2),
    ]
    # The old device is what the server has; its extra month file is gone.
    assert snapshot(old_dir) == server
    assert result.restored_files == ("2026-12.jsonl",) and result.removed_files == (
        "2027-01.jsonl",
    )
    # The log of the new device is a valid log, and writing goes on under the new id.
    assert el.read_device_log(new_dir, NEW_DEV).last_seq == 4
    with el.EventLogWriter(lay, NEW_DEV, clock=lambda: january + 10) as writer:
        assert writer.next_seq == 5
        writer.append_new(cfg)
    assert el.read_device_log(new_dir, NEW_DEV).last_seq == 5


def test_T13_undo_and_pe_follow_the_new_seq_and_an_undo_of_a_sent_line_points_back_with_td(
    tmp_path: Path,
) -> None:
    """CI-18 choice C: no copy of a sent line; the undo names the old device line by ``td``."""
    local_events: list[ev.Event] = [
        _rev(1, T0),
        _rev(2, T0 + 1),  # sent
        _rev(3, T0 + 2),
        ev.Undo(seq=4, ts=T0 + 3, tgt=3),  # an unsent undo of an unsent line
        ev.Undo(seq=5, ts=T0 + 4, tgt=2),  # an unsent undo of a SENT line
        _rev(6, T0 + 5, pe=f"{DEV}:3"),  # parent is an unsent line
        _rev(7, T0 + 6, pe=f"{DEV}:1"),  # parent is a sent line
    ]
    old_dir = _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([*local_events[:2], _rev(3, T0 + 2, ms=7777)])}
    result = el.resolve_device_fork(layout_of(tmp_path), DEV, server, new_device_id_=NEW_DEV)
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (5, 1, 0)
    assert result.seq_map == {3: 1, 4: 2, 5: 3, 6: 4, 7: 5}
    moved = [e for _, e in _device_pairs(layout_of(tmp_path).events_dir(NEW_DEV), NEW_DEV)]
    assert [e.seq for e in moved] == [1, 2, 3, 4, 5]
    assert [e.ts for e in moved] == [T0 + 2, T0 + 3, T0 + 4, T0 + 5, T0 + 6]  # ts kept, no copy
    undo_of_moved, undo_of_sent = moved[1], moved[2]
    assert isinstance(undo_of_moved, ev.Undo) and (undo_of_moved.tgt, undo_of_moved.td) == (1, None)
    # The sent line stays where it is, and the undo names it: seq 2 of the old device.
    assert isinstance(undo_of_sent, ev.Undo)
    assert (undo_of_sent.td, undo_of_sent.tgt, undo_of_sent.to) == (DEV, 2, None)
    assert isinstance(moved[3], ev.Rev) and moved[3].pe == f"{NEW_DEV}:1"  # remapped
    assert isinstance(moved[4], ev.Rev) and moved[4].pe == f"{DEV}:1"  # sent: unchanged
    assert snapshot(old_dir) == server
    # The new device is a valid stream, and the stored bytes parse back to the same lines.
    assert el.read_device_log(layout_of(tmp_path).events_dir(NEW_DEV), NEW_DEV).last_seq == 5


def test_T13_an_unsent_undo_is_dropped_when_the_server_already_undoes_that_line(
    tmp_path: Path,
) -> None:
    """CI-18: the target is already undone on the server, so the fork drops the moved undo."""
    local_events: list[ev.Event] = [
        _rev(1, T0),
        _rev(2, T0 + 1),
        ev.Undo(seq=3, ts=T0 + 3, tgt=2),  # unsent undo of the sent line 2
        _rev(4, T0 + 4),
    ]
    _write_local(tmp_path, local_events)
    lay = layout_of(tmp_path)
    # The other install already wrote its own undo of line 2 (its line 3), then a rev.
    other = [*local_events[:2], ev.Undo(seq=3, ts=T0 + 2, tgt=2), _rev(4, T0 + 5, ms=7777)]
    server = {"2026-12.jsonl": _lines(other)}
    result = el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (1, 0, 1)
    moved = [e for _, e in _device_pairs(lay.events_dir(NEW_DEV), NEW_DEV)]
    assert len(moved) == 1 and isinstance(moved[0], ev.Rev)


def test_T13_a_server_line_of_an_unknown_kind_or_a_corrupt_server_line_does_not_stop_the_fork(
    tmp_path: Path,
) -> None:
    """The other install may be a newer app (14.2): the undo scan skips lines it cannot read."""
    local_events: list[ev.Event] = [
        _rev(1, T0),
        _rev(2, T0 + 1),
        ev.Undo(seq=3, ts=T0 + 2, tgt=2),  # unsent undo of the sent line 2
        ev.Undo(seq=4, ts=T0 + 3, tgt=1),  # unsent undo of the sent line 1
    ]
    _write_local(tmp_path, local_events)
    unknown = b'{"v":1,"seq":3,"ts":%d,"k":"zzz","x":1}\n' % (T0 + 2)
    server_undo = _lines([ev.Undo(seq=4, ts=T0 + 4, tgt=1)])
    garbage = b"not json at all\n"
    server = {"2026-12.jsonl": _lines(local_events[:2]) + unknown + server_undo + garbage}
    result = el.resolve_device_fork(layout_of(tmp_path), DEV, server, new_device_id_=NEW_DEV)
    assert result.forked
    # Line 1 is undone on the server (a known undo after the unknown line): that unsent undo
    # is dropped. Line 2 is not, so its undo moves on.
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (1, 1, 1)


def test_T13_an_undo_range_of_another_device_on_the_server_also_drops_the_undo(
    tmp_path: Path,
) -> None:
    local_events: list[ev.Event] = [
        _rev(1, T0),
        _rev(2, T0 + 1),
        ev.Undo(seq=3, ts=T0 + 2, tgt=1),  # unsent undo of sent line 1
        ev.Undo(seq=4, ts=T0 + 3, tgt=2),  # unsent undo of sent line 2
    ]
    _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([*local_events[:2], _rev(3, T0 + 2, ms=7777)])}
    result = el.resolve_device_fork(
        layout_of(tmp_path),
        DEV,
        server,
        new_device_id_=NEW_DEV,
        other_undo_ranges=[(2, 2), (40, 50)],  # another device undid DEV:2 by td
    )
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (1, 1, 1)
    moved = [e for _, e in _device_pairs(layout_of(tmp_path).events_dir(NEW_DEV), NEW_DEV)]
    assert [(e.td, e.tgt) for e in moved if isinstance(e, ev.Undo)] == [(DEV, 1)]


def test_T13_a_td_undo_of_an_import_device_is_kept_unchanged(tmp_path: Path) -> None:
    imported = ev.Undo(seq=3, ts=T0 + 2, tgt=4, td="i-ab2cd3ef4gh5", to=9)
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1), imported]
    _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([local_events[0], _rev(2, T0 + 1, ms=7777)])}
    result = el.resolve_device_fork(layout_of(tmp_path), DEV, server, new_device_id_=NEW_DEV)
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (2, 0, 0)
    moved = [e for _, e in _device_pairs(layout_of(tmp_path).events_dir(NEW_DEV), NEW_DEV)]
    assert moved[1] == dataclasses.replace(imported, seq=2)


def test_T13_a_td_range_of_the_old_device_follows_its_sent_or_moved_targets(
    tmp_path: Path,
) -> None:
    """A td of the old device itself (no writer makes it; the parser allows it, CI-18)."""
    local_events: list[ev.Event] = [
        _rev(1, T0),
        _rev(2, T0 + 1),
        _rev(3, T0 + 2),
        ev.Undo(seq=4, ts=T0 + 3, tgt=3, td=DEV),  # single, a moved target: the plain form
        _rev(5, T0 + 4),
        ev.Undo(seq=6, ts=T0 + 5, tgt=1, td=DEV, to=2),  # a range of sent lines: kept
        ev.Undo(seq=7, ts=T0 + 6, tgt=4, td=DEV, to=5),  # a range that reaches moved lines
    ]
    _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([*local_events[:2], _rev(3, T0 + 2, ms=7777)])}
    result = el.resolve_device_fork(layout_of(tmp_path), DEV, server, new_device_id_=NEW_DEV)
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (4, 0, 1)
    moved = [e for _, e in _device_pairs(layout_of(tmp_path).events_dir(NEW_DEV), NEW_DEV)]
    undos = [e for e in moved if isinstance(e, ev.Undo)]
    assert [(u.td, u.tgt, u.to) for u in undos] == [(None, 1, None), (DEV, 1, 2)]


def test_T13_an_unsent_undo_of_a_line_that_cannot_be_undone_is_dropped(tmp_path: Path) -> None:
    local_events: list[ev.Event] = [
        cfg(1, T0),  # sent, and no rev or ovr line
        _rev(2, T0 + 1),
        ev.Undo(seq=3, ts=T0 + 2, tgt=1),  # unsent, target is a cfg: no effect (6.6)
        ev.Undo(seq=4, ts=T0 + 3, tgt=2),  # unsent, target is a sent rev
    ]
    _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([*local_events[:2], _rev(3, T0 + 2, ms=7777)])}
    result = el.resolve_device_fork(layout_of(tmp_path), DEV, server, new_device_id_=NEW_DEV)
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (1, 1, 1)


def test_T13_an_unsent_undo_of_a_moved_line_that_cannot_be_undone_is_dropped(
    tmp_path: Path,
) -> None:
    local_events: list[ev.Event] = [
        _rev(1, T0),
        cfg(2, T0 + 1),  # unsent cfg
        ev.Undo(seq=3, ts=T0 + 2, tgt=2),  # unsent undo of an unsent cfg: no effect
    ]
    _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([_rev(1, T0, ms=7777)])}
    result = el.resolve_device_fork(layout_of(tmp_path), DEV, server, new_device_id_=NEW_DEV)
    assert (result.moved_lines, result.dropped_lines) == (2, 1)


def test_CI17_a_server_file_without_a_final_lf_is_a_fork_for_the_resolver_too(
    tmp_path: Path,
) -> None:
    """Detection (``compare_with_server``) and handling (``resolve_device_fork``) agree."""
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1), _rev(3, T0 + 2)]
    local_bytes = _lines(local_events)
    complete = _lines(local_events[:2])
    cases = (complete + b'{"v":1,"seq":3', complete[:-5], b"{")
    for i, server_bytes in enumerate(cases):
        assert el.compare_with_server(local_bytes, server_bytes).status is el.ForkStatus.DIVERGED, i
        work = tmp_path / f"case{i}"
        old_dir = _write_local(work, local_events)
        lay = layout_of(work)
        result = el.resolve_device_fork(
            lay, DEV, {"2026-12.jsonl": server_bytes}, new_device_id_=NEW_DEV
        )
        assert result.forked and result.new_device_id == NEW_DEV, i
        # The old file now holds the server's complete lines (a cut fragment is not kept).
        kept = el.truncate_to_last_lf(server_bytes)
        assert snapshot(old_dir) == {"2026-12.jsonl": kept}, i
        # Every local line the server's complete lines do not hold moved to the new device.
        unsent = el.unsent_lines(local_bytes, kept)
        assert result.moved_lines == len(unsent) and len(unsent) >= 1, i
        log = el.read_device_log(lay.events_dir(NEW_DEV), NEW_DEV)
        assert [e.ts for e in log.events] == [T0 + 3 - len(unsent) + k for k in range(len(unsent))]


def test_CI17_a_fragment_after_the_sent_lines_still_forks_and_moves_the_rest(
    tmp_path: Path,
) -> None:
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1), _rev(3, T0 + 2)]
    old_dir = _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines(local_events[:2]) + b'{"v":1,"seq":3,"ts"'}
    lay = layout_of(tmp_path)
    result = el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    assert result.forked and result.moved_lines == 1 and result.seq_map == {3: 1}
    assert snapshot(old_dir) == {"2026-12.jsonl": _lines(local_events[:2])}
    assert el.read_device_log(lay.events_dir(NEW_DEV), NEW_DEV).last_seq == 1


def test_CI17_a_server_that_is_ahead_is_a_fork_and_nothing_moves(tmp_path: Path) -> None:
    """A restored backup: the server has line 3 that this device lacks (its seq would clash)."""
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1)]
    old_dir = _write_local(tmp_path, local_events)
    server = {"2026-12.jsonl": _lines([*local_events, _rev(3, T0 + 2, ms=7777)])}
    lay = layout_of(tmp_path)
    result = el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    assert result.forked and result.new_device_id == NEW_DEV
    assert result.moved_lines == 0 and result.restored_files == ("2026-12.jsonl",)
    assert snapshot(old_dir) == server


def test_CI17_a_clean_server_file_is_still_no_fork(tmp_path: Path) -> None:
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1)]
    old_dir = _write_local(tmp_path, local_events)
    before = snapshot(old_dir)
    for server_bytes in (_lines(local_events), _lines(local_events[:1]), b""):
        result = el.resolve_device_fork(
            layout_of(tmp_path), DEV, {"2026-12.jsonl": server_bytes}, new_device_id_=NEW_DEV
        )
        assert not result.forked
    assert snapshot(old_dir) == before


def _undoable(events: list[ev.Event]) -> list[int]:
    """Seqs of rev and ovr lines that no undo points at yet (a target has one undo, 6.6)."""
    undone = {e.tgt for e in events if isinstance(e, ev.Undo)}
    return [e.seq for e in events if isinstance(e, ev.Rev | ev.Ovr) and e.seq not in undone]


def test_T13_a_resolved_fork_folds_like_the_server_plus_the_original_unsent_lines(
    tmp_path: Path,
) -> None:
    """The check of 9.6: no effect is lost or doubled by moving lines to a new device.

    The reference puts the original unsent lines under the new device id (their old ``seq``
    stay, so ``undo.tgt`` of a moved line needs no change) next to the server's copy. An unsent
    undo of a sent line points at the old device by ``td`` (CI-18 choice C); in the reference
    it is the same line with ``td`` set, so no undo can silently lose its target.
    """
    from sunreeview.store import fold as fo

    rng = random.Random(1306)
    cards = [
        "e4ajq7ngxz5k2mrw-t9f3a1c07",
        "e4ajq7ngxz5k2mrw-t5d0e77b2",
        "f4ajq7ngxz5k2mrw-t9f3a1c07",
    ]
    for trial in range(25):
        work = tmp_path / f"t{trial}"
        count = rng.randint(4, 14)
        local_events: list[ev.Event] = []
        for seq in range(1, count + 1):
            ts = T0 + seq * 7
            roll = rng.random()
            if roll < 0.55 or seq == 1:
                pe = f"{DEV}:{rng.randint(1, seq - 1)}" if seq > 1 and rng.random() < 0.5 else None
                local_events.append(
                    _rev(
                        seq,
                        ts,
                        card=rng.choice(cards),
                        rating=rng.randint(1, 4),
                        pe=pe,
                        ms=rng.randint(0, 900),
                    )
                )
            elif roll < 0.8 and (open_targets := _undoable(local_events)):
                local_events.append(ev.Undo(seq=seq, ts=ts, tgt=rng.choice(open_targets)))
            elif roll < 0.9:
                local_events.append(
                    ev.Ovr(seq=seq, ts=ts, op="susp", tgt=rng.choice(cards), val=rng.random() < 0.5)
                )
            else:
                local_events.append(cfg(seq, ts))
        sent = rng.randint(0, count)
        old_dir = _write_local(work, local_events, limits=ev.Limits(part_bytes=1500))
        alt = [
            _rev(sent + i, T0 + (sent + i) * 7 + 3, ms=7777 + i)
            for i in range(1, rng.randint(1, 3) + 1)
        ]
        # The server holds, per local file, its sent lines; the other install's lines follow.
        server: dict[str, bytes] = {}
        placed = False
        for path in sorted(old_dir.glob("*.jsonl")):
            rows = [ev.parse_line(r, device_id=DEV) for r in path.read_bytes().split(b"\n")[:-1]]
            keep = [e for e in rows if e.seq <= sent]
            if keep:
                server[path.name] = _lines(keep)  # type: ignore[arg-type]
            if (
                keep
                and not any(e.seq > sent for e in rows)
                and path != sorted(old_dir.glob("*.jsonl"))[-1]
            ):
                continue
        # Put the other install's lines after the sent prefix, in the file of the last sent line.
        files = sorted(server) or ["2026-12.jsonl"]
        target = files[-1]
        server[target] = server.get(target, b"") + _lines(alt)
        placed = True
        assert placed
        before = _device_pairs(old_dir, DEV)
        unsent = [e for _, e in before if e.seq > sent]
        server_pairs = [
            (DEV, ev.parse_line(r, device_id=DEV))
            for data in server.values()
            for r in data.split(b"\n")[:-1]
        ]
        sent_undos = [e for e in unsent if isinstance(e, ev.Undo) and e.tgt <= sent]
        reference = [
            dataclasses.replace(e, td=DEV) if e in sent_undos else e  # type: ignore[type-var]
            for e in unsent
        ]
        want = fo.digest(fo.fold([*server_pairs, *((NEW_DEV, e) for e in reference)]))  # type: ignore[misc]
        lay = layout_of(work)
        result = el.resolve_device_fork(
            lay, DEV, server, new_device_id_=NEW_DEV, limits=ev.Limits(part_bytes=1500)
        )
        got_pairs = _device_pairs(old_dir, DEV) + _device_pairs(lay.events_dir(NEW_DEV), NEW_DEV)
        assert snapshot(old_dir) == server, trial
        assert fo.digest(fo.fold(got_pairs)) == want, trial  # type: ignore[arg-type]
        log = el.read_device_log(lay.events_dir(NEW_DEV), NEW_DEV) if result.moved_lines else None
        if log is not None:
            assert [e.seq for e in log.events] == list(range(1, len(log.events) + 1))
            # The undo of every sent line is still there, now naming the old device line.
            kept = [(e.td, e.tgt) for e in log.events if isinstance(e, ev.Undo) and e.td]
            assert kept == [(DEV, e.tgt) for e in sent_undos], trial
            assert result.retargeted_undos == len(sent_undos), trial
        else:
            assert not sent_undos, trial


def test_T13_a_retry_with_the_same_new_id_does_not_duplicate_lines(tmp_path: Path) -> None:
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1), _rev(3, T0 + 2)]
    old_dir = _write_local(tmp_path, local_events)
    original = snapshot(old_dir)
    server = {"2026-12.jsonl": _lines([local_events[0], _rev(2, T0 + 1, ms=7777)])}
    lay = layout_of(tmp_path)
    el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    new_bytes = snapshot(lay.events_dir(NEW_DEV))
    # A crash before the old files were restored: they are back to the diverged state.
    for name, data in original.items():
        (old_dir / name).write_bytes(data)
    again = el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    assert again.forked and snapshot(lay.events_dir(NEW_DEV)) == new_bytes
    assert snapshot(old_dir) == server
    # Another device that already holds other lines under that id is refused.
    other = tmp_path / "other"
    _write_local(other, [_rev(1, T0)])
    for name, data in original.items():
        (layout_of(other).events_dir(DEV) / name).write_bytes(data)
    with make_writer(other, device_id=NEW_DEV) as clash:
        clash.append(cfg(1, T0))
    with pytest.raises(ev.EventError):
        el.resolve_device_fork(layout_of(other), DEV, server, new_device_id_=NEW_DEV)
    assert snapshot(layout_of(other).events_dir(DEV)) == original  # nothing was touched


def test_T13_without_a_fork_nothing_changes(tmp_path: Path) -> None:
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1)]
    old_dir = _write_local(tmp_path, local_events)
    before = snapshot(old_dir)
    for server in (
        {},
        {"2026-12.jsonl": _lines(local_events)},
        {"2026-12.jsonl": _lines(local_events[:1])},
    ):
        result = el.resolve_device_fork(layout_of(tmp_path), DEV, server)
        assert not result.forked and result.new_device_id is None
        assert snapshot(old_dir) == before
    assert not layout_of(tmp_path).events_root.joinpath(NEW_DEV).exists()


def test_T13_a_server_only_file_is_created_and_an_open_writer_blocks_the_move(
    tmp_path: Path,
) -> None:
    local_events: list[ev.Event] = [_rev(1, T0), _rev(2, T0 + 1)]
    old_dir = _write_local(tmp_path, local_events)
    before = snapshot(old_dir)
    server = {
        "2026-12.jsonl": _lines(local_events[:1]),
        "2027-02.jsonl": _lines([_rev(2, month_start_ms(2027, 2))]),
    }
    lay = layout_of(tmp_path)
    with make_writer(tmp_path) as writer:  # the app still writes: the lock is taken
        with pytest.raises(el.WriterLockError):
            el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
        assert writer.last_seq == 2
    assert snapshot(old_dir) == before and not lay.events_dir(NEW_DEV).exists()
    result = el.resolve_device_fork(lay, DEV, server, new_device_id_=NEW_DEV)
    assert result.forked and result.moved_lines == 1  # line 2 was unsent
    assert snapshot(old_dir) == server
    assert result.restored_files == ("2026-12.jsonl", "2027-02.jsonl")


def test_T13_a_random_new_device_id_is_made_when_none_is_given(tmp_path: Path) -> None:
    old_dir = _write_local(tmp_path, [_rev(1, T0)])
    result = el.resolve_device_fork(
        layout_of(tmp_path), DEV, {"2026-12.jsonl": _lines([_rev(1, T0, ms=7777)])}
    )
    assert result.new_device_id is not None and result.new_device_id != DEV
    assert result.new_device_id.startswith("d-")
    assert (layout_of(tmp_path).events_dir(result.new_device_id) / "2026-12.jsonl").is_file()
    assert snapshot(old_dir)["2026-12.jsonl"] == _lines([_rev(1, T0, ms=7777)])
