"""Spec tests for the local event log (contract 6.9, 6.10, 9.1, 9.2, 9.6).

Test names carry the contract's T numbers (section 17): T11 (truncated line), T12 (part
rollover), T13 (device fork). The remaining tests check the writer rules without a T number.
"""

from __future__ import annotations

import dataclasses
import hashlib
import random
from pathlib import Path

import pytest
from _eventlog_helpers import (
    DEV,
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


@pytest.mark.parametrize("bad", ["a/b"])
def test_layout_rejects_bad_github_id(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ev.EventError) as err:
        el.LocalLayout.for_user(tmp_path, bad)
    assert err.value.code == "E_PATH"


@pytest.mark.parametrize("bad", ["x-aaaaaaaaaaaa"])
def test_layout_rejects_bad_device_id(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ev.EventError) as err:
        layout_of(tmp_path).events_dir(bad)
    assert err.value.code == "E_PATH"


def test_writer_only_accepts_own_device_ids(tmp_path: Path) -> None:
    """Import devices (i-...) never get a live writer."""
    with pytest.raises(ev.EventError) as err:
        make_writer(tmp_path, device_id="i-ab2cd3ef4gh5")
    assert err.value.code == "E_PATH"


# --- basic append and recovery (6.2, 6.10 rule 4) -------------------------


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


# --- append-only (6.1 rule 5) ---------------------------------------------


# --- T11 truncated last line (6.1 rule 6, 6.10 rule 2) --------------------


def test_T11_file_with_only_a_truncated_line_becomes_empty_and_recovers(tmp_path: Path) -> None:
    path = layout_of(tmp_path).events_dir(DEV) / "2026-12.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"v":1,"seq":1,"ts":1797')
    with make_writer(tmp_path) as writer:
        assert (writer.last_seq, writer.last_ts) == (0, None)
        assert path.read_bytes() == b""
        assert writer.append_new(cfg).offset == 0
    assert [e.seq for e in el.read_device_log(path.parent, DEV).events] == [1]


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


def test_T12_part_gap_is_an_error(tmp_path: Path) -> None:
    with make_writer(tmp_path, limits=SMALL) as writer:
        fill(writer, 30)
    (writer.events_dir / "2026-12.p2.jsonl").unlink()
    with pytest.raises(ev.EventError) as err:
        el.list_parts(writer.events_dir)
    assert err.value.code == "E_PATH"
    with pytest.raises(ev.EventError):
        make_writer(tmp_path, limits=SMALL).open()


# --- fsync (6.10 rule 3) --------------------------------------------------


# --- T13 device fork (9.6), pure functions --------------------------------

L1, L2, L3, L4 = (ev.serialize_line(cfg(i, T0 + i), device_id=DEV) for i in range(1, 5))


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


# --- a failed append never leaves the writer unusable (6.10 rule 3) --------------


# --- durability steps of the writer (6.10 rules 2 and 3) -------------------------


# --- T13: resolving a device fork (9.6 steps 3 to 6) ----------------------------

NEW_DEV = "d-newdevice222"


def _rev(seq: int, ts: int, **kw: object) -> ev.Event:
    import dataclasses

    base = rev(seq, ts)
    assert isinstance(base, ev.Rev)
    return dataclasses.replace(base, **kw)  # type: ignore[arg-type]  # kwargs are test field overrides, not checked by the type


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
                server[path.name] = _lines(keep)  # type: ignore[arg-type]  # parsed events may be typed as UnknownEvent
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
            dataclasses.replace(e, td=DEV) if e in sent_undos else e  # type: ignore[type-var]  # narrowed by the sent_undos membership test
            for e in unsent
        ]
        want = fo.digest(fo.fold([*server_pairs, *((NEW_DEV, e) for e in reference)]))  # type: ignore[misc]  # reference mixes Event and UnknownEvent
        lay = layout_of(work)
        result = el.resolve_device_fork(
            lay, DEV, server, new_device_id_=NEW_DEV, limits=ev.Limits(part_bytes=1500)
        )
        got_pairs = _device_pairs(old_dir, DEV) + _device_pairs(lay.events_dir(NEW_DEV), NEW_DEV)
        assert snapshot(old_dir) == server, trial
        assert fo.digest(fo.fold(got_pairs)) == want, trial  # type: ignore[arg-type]  # pairs may hold UnknownEvent
        log = el.read_device_log(lay.events_dir(NEW_DEV), NEW_DEV) if result.moved_lines else None
        if log is not None:
            assert [e.seq for e in log.events] == list(range(1, len(log.events) + 1))
            # The undo of every sent line is still there, now naming the old device line.
            kept = [(e.td, e.tgt) for e in log.events if isinstance(e, ev.Undo) and e.td]
            assert kept == [(DEV, e.tgt) for e in sent_undos], trial
            assert result.retargeted_undos == len(sent_undos), trial
        else:
            assert not sent_undos, trial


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
