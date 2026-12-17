"""Spec tests for the event schema of the data contract (section 6, limits of 11.3).

The example lines are those of contract 6.8. One deviation: the contract's example
device id ``d-k3q7x2m9a4tb`` contains the digit 9, which is outside the base32
alphabet ``[a-z2-7]`` of its own regular expression (4.2), so the fixture uses
``d-k3q7x2m6a4tb``. Test names carry the contract's T numbers (section 17).
"""

from __future__ import annotations

import copy
import json
import random
from datetime import date
from typing import Any

import _schema_lite as schema_lite
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sunreeview import events as ev
from sunreeview.ids import event_id

HYP = settings(derandomize=True, database=None, max_examples=150, deadline=None)

DEV = "d-k3q7x2m6a4tb"
OTHER_DEV = "d-aaaaaaaaaaaa"
IMPORT_DEV = "i-ab2cd3ef4gh5"

EXAMPLE = """\
{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"rollover","scope":"all","val":4}
{"v":1,"seq":2,"ts":1797471000001,"k":"cfg","key":"app","scope":"all","val":"0.1.0"}
{"v":1,"seq":3,"ts":1797471123456,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07","rating":3,"rk":0,"fq":"new","did":"m5xk2r7tq3ab","ms":8421,"ivl":-600,"lastivl":0,"fac":224,"day":"2026-12-17","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","bs":["t5d0e77b2"],"pe":null,"after":{"ty":1,"qu":1,"due":1797471723,"ivl":0,"fac":0,"left":1,"s":2.3065,"d":2.1175,"lrt":1797471123}}
{"v":1,"seq":4,"ts":1797471730000,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07","rating":3,"rk":0,"fq":"learn","did":"m5xk2r7tq3ab","ms":5100,"ivl":1,"lastivl":-600,"fac":224,"day":"2026-12-17","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","pe":"d-k3q7x2m6a4tb:3","after":{"ty":2,"qu":2,"due":"2026-12-18","ivl":1,"fac":2500,"left":0,"s":2.3065,"d":2.1175,"lrt":1797471730}}
{"v":1,"seq":5,"ts":1797471800000,"k":"ovr","op":"tag","tgt":"e4ajq7ngxz5k2mrw","val":{"n":"marked","on":true}}
{"v":1,"seq":6,"ts":1797471860000,"k":"undo","tgt":5}
{"v":1,"seq":7,"ts":1797471900000,"k":"ovr","op":"bury","tgt":"e4ajq7ngxz5k2mrw-t5d0e77b2","val":true,"day":"2026-12-17","off":540}
{"v":1,"seq":8,"ts":1797472000000,"k":"ovr","op":"extend","tgt":"m5xk2r7tq3ab","val":{"new":5,"rev":0},"day":"2026-12-17","off":540}
{"v":1,"seq":9,"ts":1797558000000,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07","rating":1,"rk":1,"fq":"review","did":"m5xk2r7tq3ab","ms":12090,"ivl":-600,"lastivl":1,"fac":444,"rr":0.84,"day":"2026-12-18","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","lk":1,"pe":"d-k3q7x2m6a4tb:4","after":{"ty":3,"qu":1,"due":1797558600,"ivl":1,"fac":2300,"left":1,"s":0.9,"d":4.1,"lrt":1797558000}}
{"v":1,"seq":10,"ts":1797558100000,"k":"ovr","op":"sched","tgt":"e4ajq7ngxz5k2mrw-t9f3a1c07","val":{"why":"forget","rc":true},"pe":"d-k3q7x2m6a4tb:9","after":{"ty":0,"qu":0,"due":1024,"ivl":0,"fac":0,"left":0,"s":null,"d":null}}
{"v":1,"seq":11,"ts":1797558200000,"k":"ovr","op":"susp","tgt":"e4ajq7ngxz5k2mrw-t5d0e77b2","val":true}
"""
EXAMPLE_LINES = EXAMPLE.encode("utf-8").split(b"\n")[:-1]
RECEIVED_MS = 1797600000000

CARD = "e4ajq7ngxz5k2mrw-t9f3a1c07"
NOTE = "e4ajq7ngxz5k2mrw"
DECK = "m5xk2r7tq3ab"


def example_events() -> list[Any]:
    return [ev.parse_line(line, device_id=DEV) for line in EXAMPLE_LINES]


def obj(seq: int) -> dict[str, Any]:
    """The decoded example line with this seq (a fresh copy)."""
    return json.loads(EXAMPLE_LINES[seq - 1])


def dump(o: dict[str, Any]) -> bytes:
    return json.dumps(o, separators=(",", ":")).encode("utf-8")


def code_of(line: bytes | str, **kwargs: Any) -> str:
    with pytest.raises(ev.EventError) as info:
        ev.parse_line(line, device_id=kwargs.pop("device_id", DEV), **kwargs)
    return info.value.code


# ---------------------------------------------------------------------------
# Contract 6.8 examples
# ---------------------------------------------------------------------------


def test_example_lines_parse_to_the_documented_kinds() -> None:
    parsed = example_events()
    assert [type(e).__name__ for e in parsed] == [
        "Cfg",
        "Cfg",
        "Rev",
        "Rev",
        "Ovr",
        "Undo",
        "Ovr",
        "Ovr",
        "Rev",
        "Ovr",
        "Ovr",
    ]
    assert [e.seq for e in parsed] == list(range(1, 12))
    rev3 = parsed[2]
    assert isinstance(rev3, ev.Rev)
    assert rev3.card == CARD and rev3.bs == ("t5d0e77b2",) and rev3.pe is None
    assert "pe" in rev3.nulls and rev3.after is not None and rev3.after.s == 2.3065
    assert rev3.after.due == 1797471723 and rev3.after.dr is None
    rev4 = parsed[3]
    assert isinstance(rev4, ev.Rev) and rev4.after is not None
    assert rev4.after.due == "2026-12-18" and rev4.pe == "d-k3q7x2m6a4tb:3"
    ovr10 = parsed[9]
    assert isinstance(ovr10, ev.Ovr) and ovr10.val == ev.SchedVal(why="forget", rc=True)
    assert ovr10.after is not None and ovr10.after.s is None and ovr10.after.due == 1024
    undo = parsed[5]
    assert isinstance(undo, ev.Undo) and undo.tgt == 5 and undo.td is None
    tag = parsed[4]
    assert isinstance(tag, ev.Ovr) and tag.val == ev.TagVal(n="marked", on=True)
    assert parsed[7].val == ev.ExtendVal(new=5, rev=0)  # type: ignore[union-attr]


def test_example_lines_round_trip_byte_for_byte() -> None:
    for line in EXAMPLE_LINES:
        parsed = ev.parse_line(line, device_id=DEV)
        assert ev.serialize_line(parsed, device_id=DEV) == line + b"\n"
        assert ev.parse_line(line + b"\n", device_id=DEV) == parsed
        assert ev.parse_line(line.decode("utf-8"), device_id=DEV) == parsed


def test_example_file_parses_as_a_stream_and_passes_device_rules() -> None:
    result = ev.parse_jsonl(EXAMPLE.encode(), device_id=DEV)
    assert result.truncated_tail == b"" and len(result.events) == 11
    ev.validate_device_stream(result.events, DEV, received_ms=RECEIVED_MS)


def test_example_lines_validate_against_the_json_schema_files() -> None:
    event_schema = schema_lite.load("event.schema.json")
    for line in EXAMPLE_LINES:
        assert schema_lite.valid(json.loads(line), event_schema), line


def test_example_lines_have_no_cr_and_fit_the_line_limit() -> None:
    for line in EXAMPLE_LINES:
        assert b"\r" not in line and len(line) + 1 <= ev.LINE_MAX_BYTES


# ---------------------------------------------------------------------------
# T08, T09: order and the ts rule
# ---------------------------------------------------------------------------


def test_T08_ts_tie_is_broken_by_device_id_then_seq() -> None:
    a = ev.Cfg(seq=7, ts=1000, key="fsrs", scope="all", val=True)
    b = ev.Cfg(seq=2, ts=1000, key="fsrs", scope="all", val=False)
    items = [(b, "d-zzzzzzzzzzzz"), (a, "d-aaaaaaaaaaaa"), (b, "d-aaaaaaaaaaaa")]
    ordered = sorted(items, key=lambda it: ev.sort_key(it[0], it[1]))
    assert [(e.seq, d) for e, d in ordered] == [
        (2, "d-aaaaaaaaaaaa"),
        (7, "d-aaaaaaaaaaaa"),
        (2, "d-zzzzzzzzzzzz"),
    ]


def test_T08_ts_wins_over_device_and_seq() -> None:
    early = ev.Cfg(seq=99, ts=5, key="fsrs", scope="all", val=True)
    late = ev.Cfg(seq=1, ts=6, key="fsrs", scope="all", val=True)
    assert ev.sort_key(early, "d-zzzzzzzzzzzz") < ev.sort_key(late, "d-aaaaaaaaaaaa")


def test_T08_device_ids_compare_as_ascii_bytes() -> None:
    e = ev.Cfg(seq=1, ts=1, key="fsrs", scope="all", val=True)
    keys = [ev.sort_key(e, d) for d in ("i-aaaaaaaaaaaa", "d-zzzzzzzzzzzz", "d-222222222222")]
    assert sorted(keys) == [keys[2], keys[1], keys[0]]  # '2' < 'z', 'd' < 'i'
    assert ev.sort_key(e, "d-aaaaaaaaaaaa") == (1, b"d-aaaaaaaaaaaa", 1)
    assert ev.make_event_id(DEV, e) == event_id(DEV, 1)


def test_T09_next_ts_follows_the_contract_rule() -> None:
    assert ev.next_ts(now_ms=100) == 100
    assert ev.next_ts(now_ms=100, prev_ts=100) == 101
    assert ev.next_ts(now_ms=100, prev_ts=50, max_cached_ts=5000) == 5001
    assert ev.next_ts(now_ms=9000, prev_ts=50, max_cached_ts=5000) == 9000
    assert ev.next_ts(now_ms=100, prev_ts=7000, max_cached_ts=5000) == 7001  # clock went back
    assert isinstance(ev.next_ts(), int)


@given(
    st.integers(0, 2 * 10**12),
    st.one_of(st.none(), st.integers(0, 2 * 10**12)),
    st.one_of(st.none(), st.integers(0, 2 * 10**12)),
)
@HYP
def test_T09_property_next_ts_is_strictly_after_everything_known(
    now: int, prev: int | None, cached: int | None
) -> None:
    ts = ev.next_ts(now, prev, cached)
    assert ts >= now
    assert prev is None or ts > prev
    assert cached is None or ts > cached


def test_T09_slow_clock_after_receiving_a_later_event_still_sorts_later() -> None:
    fast = ev.Cfg(seq=1, ts=ev.next_ts(now_ms=1_800_000_000_000), key="fsrs", scope="all", val=True)
    slow_ts = ev.next_ts(now_ms=1_700_000_000_000, max_cached_ts=fast.ts)
    slow = ev.Cfg(seq=1, ts=slow_ts, key="fsrs", scope="all", val=False)
    assert ev.sort_key(slow, "d-aaaaaaaaaaaa") > ev.sort_key(fast, "d-zzzzzzzzzzzz")


# ---------------------------------------------------------------------------
# T15: ts bounds and the device stream rules (V07, V08)
# ---------------------------------------------------------------------------


def cfg_event(seq: int, ts: int) -> ev.Cfg:
    return ev.Cfg(seq=seq, ts=ts, key="fsrs", scope="all", val=True)


def test_T15_future_ts_is_rejected_with_E_TS() -> None:
    now = 1_797_000_000_000
    ev.check_ts_bounds(now + 600_000, now)  # exactly 10 minutes ahead is still fine
    with pytest.raises(ev.EventError) as info:
        ev.check_ts_bounds(now + 11 * 60_000, now)
    assert info.value.code == "E_TS"
    with pytest.raises(ev.EventError) as info2:
        ev.validate_device_stream([cfg_event(1, now + 11 * 60_000)], DEV, received_ms=now)
    assert info2.value.code == "E_TS"
    ev.validate_device_stream([cfg_event(1, now + 10 * 60_000)], DEV, received_ms=now)


def test_T15_lower_bound_and_custom_limit() -> None:
    with pytest.raises(ev.EventError) as info:
        ev.check_ts_bounds(1_699_999_999_999)
    assert info.value.code == "E_TS"
    ev.check_ts_bounds(1_700_000_000_000)
    limits = ev.Limits(ts_future_ms=1000)
    with pytest.raises(ev.EventError):
        ev.check_ts_bounds(5000, 1000, ev.Limits(ts_min=1, ts_future_ms=1000))
    assert limits.ts_future_ms == 1000 and ev.DEFAULT_LIMITS.ts_future_ms == 600_000


def test_V08_ts_must_strictly_increase_per_device() -> None:
    base = 1_797_000_000_000
    for second in (base, base - 1):
        with pytest.raises(ev.EventError) as info:
            ev.validate_device_stream([cfg_event(1, base), cfg_event(2, second)], DEV)
        assert info.value.code == "E_TS"
    ev.validate_device_stream([cfg_event(1, base), cfg_event(2, base + 1)], DEV)
    with pytest.raises(ev.EventError):
        ev.validate_device_stream([cfg_event(2, base)], DEV, prev_ts=base, start_seq=2)


def test_V07_seq_must_be_contiguous_from_one_without_holes() -> None:
    base = 1_797_000_000_000
    for seqs in ([1, 3], [2], [1, 1], [2, 1]):
        events = [cfg_event(s, base + i) for i, s in enumerate(seqs)]
        with pytest.raises(ev.EventError) as info:
            ev.validate_device_stream(events, DEV)
        assert info.value.code == "E_SEQ"
    ev.validate_device_stream([cfg_event(5, base)], DEV, start_seq=5)
    with pytest.raises(ev.EventError) as bad_dev:
        ev.validate_device_stream([], "x-aaaaaaaaaaaa")
    assert bad_dev.value.code == "E_PATH"


def test_T12_seq_continues_across_part_files() -> None:
    base = 1_797_000_000_000
    part1 = [cfg_event(i, base + i) for i in range(1, 4)]
    part2 = [cfg_event(i, base + i) for i in range(4, 7)]
    ev.validate_device_stream(part1 + part2, DEV)
    with pytest.raises(ev.EventError) as info:
        ev.validate_device_stream(part1 + [cfg_event(5, base + 5)], DEV)
    assert info.value.code == "E_SEQ"


def test_T12_part_file_names_and_rollover() -> None:
    assert ev.part_file_name(2026, 12) == "2026-12.jsonl"
    assert ev.part_file_name(2026, 12, 2) == "2026-12.p2.jsonl"
    assert ev.part_file_name(2026, 1, 99) == "2026-01.p99.jsonl"
    assert ev.parse_part_file_name("2026-12.p10.jsonl") == ev.PartName(2026, 12, 10)
    assert ev.parse_part_file_name("2026-12.jsonl") == ev.PartName(2026, 12, 1)
    assert str(ev.PartName(2026, 12, 3)) == "2026-12.p3.jsonl"
    for bad in [
        "2026-13.jsonl",
        "2026-00.jsonl",
        "2026-12.p1.jsonl",
        "2026-12.p100.jsonl",
        "2026-12.p02.jsonl",
        "2026-12.json",
        "2026-12.jsonl.tmp",
        "2026-12.P2.jsonl",
        "26-12.jsonl",
    ]:
        with pytest.raises(ev.EventError) as info:
            ev.parse_part_file_name(bad)
        assert info.value.code == "E_PATH"
    for args in [(2026, 0, 1), (2026, 13, 1), (2026, 1, 0), (2026, 1, 100)]:
        with pytest.raises(ev.EventError):
            ev.part_file_name(*args)
    names = [
        ev.parse_part_file_name(n)
        for n in ("2026-12.p2.jsonl", "2026-12.jsonl", "2026-11.p3.jsonl")
    ]
    assert [str(n) for n in sorted(names)] == [
        "2026-11.p3.jsonl",
        "2026-12.jsonl",
        "2026-12.p2.jsonl",
    ]
    assert ev.month_of_ts(1797471000000) == (2026, 12)
    assert ev.month_of_ts(1798761599999) == (2026, 12)
    assert ev.month_of_ts(1798761600000) == (2027, 1)
    assert not ev.should_roll_over(0, 4096)
    assert not ev.should_roll_over(524_288 - 400, 399)
    assert ev.should_roll_over(524_288 - 400, 400)
    assert ev.should_roll_over(524_288, 1)


def test_event_paths_follow_the_V01_expression() -> None:
    path = f"learners/1234567/events/{DEV}/2026-12.p2.jsonl"
    parsed = ev.parse_event_path(path)
    assert (parsed.github_id, parsed.device_id) == ("1234567", DEV)
    assert parsed.name == ev.PartName(2026, 12, 2)
    assert (
        ev.parse_event_path(f"learners/1/events/{IMPORT_DEV}/2026-01.jsonl").device_id == IMPORT_DEV
    )
    for bad in [
        f"learners/0123/events/{DEV}/2026-12.jsonl",
        f"learners/1234567/events/{DEV}/../2026-12.jsonl",
        f"learners/1234567/events/{DEV.upper()}/2026-12.jsonl",
        f"learners/1234567/events/{DEV}/2026-12.jsonl/x",
        f"learners/1234567/events/{DEV}/2026-12.jsonl\n",
        "learners/1234567/profile.json",
        f"/learners/1234567/events/{DEV}/2026-12.jsonl",
        f"learners/{'1' * 17}/events/{DEV}/2026-12.jsonl",
    ]:
        with pytest.raises(ev.EventError) as info:
            ev.parse_event_path(bad)
        assert info.value.code == "E_PATH"
    assert ev.PROFILE_PATH_RE.fullmatch("learners/12/profile.json")


# ---------------------------------------------------------------------------
# T11: truncated lines
# ---------------------------------------------------------------------------


def test_T11_truncated_tail_is_ignored_by_the_reader() -> None:
    data = EXAMPLE.encode()
    cut = data[:-17]  # cut in the middle of the last line
    result = ev.parse_jsonl(cut, device_id=DEV)
    assert len(result.events) == 10
    assert result.truncated_tail == EXAMPLE_LINES[-1][: len(EXAMPLE_LINES[-1]) - 16]
    assert ev.split_lines(cut)[1] == result.truncated_tail
    assert ev.split_lines(b"") == ([], b"")
    assert ev.split_lines(b"abc") == ([], b"abc")
    assert ev.split_lines(b"a\nb\n") == ([b"a", b"b"], b"")


def test_T11_writer_helper_cuts_after_the_last_lf() -> None:
    data = EXAMPLE.encode()
    assert ev.truncate_to_last_lf(data) == data
    assert ev.truncate_to_last_lf(data[:-17]) == b"\n".join(EXAMPLE_LINES[:10]) + b"\n"
    assert ev.truncate_to_last_lf(b"partial") == b""
    assert ev.truncate_to_last_lf(b"") == b""


def test_T11_every_cut_point_gives_a_valid_prefix() -> None:
    data = EXAMPLE.encode()
    for cut in range(0, len(data), 7):
        result = ev.parse_jsonl(data[:cut], device_id=DEV)
        kept = data[:cut].count(b"\n")
        assert len(result.events) == kept
        assert result.truncated_tail == data[:cut].rsplit(b"\n", 1)[-1]


def test_a_bad_line_in_a_file_reports_its_line_number() -> None:
    data = EXAMPLE_LINES[0] + b"\n" + b'{"v":1}\n'
    with pytest.raises(ev.EventError) as info:
        ev.parse_jsonl(data, device_id=DEV)
    assert info.value.line_no == 2 and info.value.code == "E_SCHEMA"
    assert str(info.value).startswith("line 2: E_SCHEMA")
    with pytest.raises(ev.EventError) as blank:
        ev.parse_jsonl(EXAMPLE_LINES[0] + b"\n\n", device_id=DEV)
    assert blank.value.line_no == 2


# ---------------------------------------------------------------------------
# T14: duplicates and canonical form
# ---------------------------------------------------------------------------


def test_T14_reordered_keys_have_the_same_canonical_form() -> None:
    rng = random.Random(20261217)
    for line in EXAMPLE_LINES:
        original = ev.parse_line(line, device_id=DEV)
        for _ in range(5):
            o = json.loads(line)
            items = list(o.items())
            rng.shuffle(items)
            shuffled = dict(items)
            if "after" in shuffled:
                inner = list(shuffled["after"].items())
                rng.shuffle(inner)
                shuffled["after"] = dict(inner)
            other = ev.parse_line(json.dumps(shuffled), device_id=DEV)
            assert other == original
            assert ev.canonical_key(other) == ev.canonical_key(original)
            assert ev.serialize_line(other, device_id=DEV) == line + b"\n"


def test_T14_different_content_has_a_different_canonical_form() -> None:
    a = ev.parse_line(EXAMPLE_LINES[3], device_id=DEV)
    changed = obj(4)
    changed["rating"] = 4
    b = ev.parse_line(dump(changed), device_id=DEV)
    assert (a.seq, a.ts) == (b.seq, b.ts)
    assert ev.canonical_key(a) != ev.canonical_key(b)
    null_vs_absent = obj(4)
    null_vs_absent["odid"] = None
    c = ev.parse_line(dump(null_vs_absent), device_id=DEV)
    assert ev.canonical_key(a) != ev.canonical_key(c)  # the bytes differ, so flag it


def test_T14_an_import_line_with_a_star_field_absent_differs_from_the_same_field_null() -> None:
    """6.3: an import device may omit a (*) field or write null. The two lines are bytes that
    differ, so the same ``(device, seq)`` with one form and then the other is an integrity
    error. ``canonical_key`` must not fill the absent field with null (``fill_required``)."""
    imp = "i-aaaaaaaaaaaa"
    base = obj(4)
    for key in ("fq", "did", "day", "off", "cv", "after"):
        base.pop(key, None)
    absent = ev.parse_line(dump(base), device_id=imp)
    written_null = dict(base)
    written_null["fq"] = None
    null = ev.parse_line(dump(written_null), device_id=imp)
    assert absent.fq is None and null.fq is None  # the same value
    assert ev.canonical_key(absent) != ev.canonical_key(null)
    # Each form on its own is stable and equal to itself.
    assert ev.canonical_key(absent) == ev.canonical_key(ev.parse_line(dump(base), device_id=imp))
    assert ev.canonical_key(null) == ev.canonical_key(
        ev.parse_line(dump(written_null), device_id=imp)
    )


def test_canonical_key_is_sorted_json() -> None:
    key = ev.canonical_key(ev.parse_line(EXAMPLE_LINES[0], device_id=DEV))
    assert (
        key
        == b'{"k":"cfg","key":"rollover","scope":"all","seq":1,"ts":1797471000000,"v":1,"val":4}'
    )


# ---------------------------------------------------------------------------
# Line format (6.1) and limits
# ---------------------------------------------------------------------------


def test_line_size_limit_counts_the_lf() -> None:
    base = EXAMPLE_LINES[0]
    padded_ok = base + b" " * (ev.LINE_MAX_BYTES - 1 - len(base))
    assert len(padded_ok) + 1 == 4096
    assert ev.parse_line(padded_ok) == ev.parse_line(base)
    assert ev.parse_line(padded_ok + b"\n") == ev.parse_line(base)
    assert code_of(padded_ok + b" ") == "E_SIZE"
    assert code_of(padded_ok + b" \n") == "E_SIZE"
    assert code_of(b"x" * 100_000) == "E_SIZE"
    assert ev.parse_line(padded_ok + b" ", limits=ev.Limits(line_bytes=5000))


def test_serialization_refuses_oversized_lines() -> None:
    e = example_events()[0]
    assert len(ev.serialize_line(e, device_id=DEV)) < 100
    with pytest.raises(ev.EventError) as info:
        ev.serialize_line(e, device_id=DEV, limits=ev.Limits(line_bytes=50))
    assert info.value.code == "E_SIZE"


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\n",
        b"   ",
        b"[]",
        b'"x"',
        b"null",
        b"123",
        b"{",
        b'{"v":1,}',
        b'\xef\xbb\xbf{"v":1}',
        b'{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"fsrs","scope":"all","val":true}\r\n',
        b'{"v":1,\r"seq":1}',
        b'{"v":1,\n"seq":1}',
        b'{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"fsrs","scope":"all","val":true}\xff',
        b'{"v":NaN}',
        b'{"v":Infinity}',
        b'{"v":-Infinity}',
        b'{"v":1,"v":1}',
        b'{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"fsrs","key":"fsrs","scope":"all","val":true}',
    ],
)
def test_malformed_lines_are_rejected_with_E_SCHEMA(raw: bytes) -> None:
    assert code_of(raw) == "E_SCHEMA"
    assert code_of(raw, strict=False) == "E_SCHEMA"


def test_nan_and_infinity_values_are_rejected_inside_fields() -> None:
    for token in ("NaN", "Infinity", "-Infinity", "1e999"):
        line = (
            '{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"dr","scope":"all","val":'
            + token
            + "}"
        )
        assert code_of(line) == "E_SCHEMA"


def test_duplicate_keys_in_nested_objects_are_rejected() -> None:
    line = EXAMPLE_LINES[3].replace(b'"ty":2,', b'"ty":2,"ty":2,')
    assert line != EXAMPLE_LINES[3]
    assert code_of(line) == "E_SCHEMA"


def test_nesting_deeper_than_four_is_rejected_even_when_unknown_keys_are_dropped() -> None:
    def line(extra: str) -> bytes:
        return (
            '{"v":1,"seq":1,"ts":1797471000000,"k":"cfg","key":"fsrs","scope":"all",'
            '"val":true,"x":' + extra + "}"
        ).encode()

    assert ev.parse_line(line("[[[1]]]"), strict=False)  # depth 4: allowed
    assert ev.parse_line(line('{"a":{"b":{"c":1}}}'), strict=False)
    with pytest.raises(ev.EventError) as info:
        ev.parse_line(line("[[[[1]]]]"), strict=False)  # depth 5
    assert "nesting" in str(info.value)
    assert code_of(line("[" * 5000 + "]" * 5000), strict=False) in {"E_SCHEMA", "E_SIZE"}
    assert code_of(line("[" * 900 + "]" * 900), strict=False) == "E_SCHEMA"


def test_integers_must_be_json_integers_in_the_safe_range() -> None:
    for bad in (1.0, 1.5, "1", True, None, 2**53, -(2**53)):
        o = obj(4)
        o["ms"] = bad
        assert code_of(dump(o)) == "E_SCHEMA", bad
    o = obj(4)
    o["ms"] = 5100
    assert ev.parse_line(dump(o), device_id=DEV)


def test_huge_floats_are_rejected_so_an_accepted_line_can_always_be_written_back() -> None:
    """A value like 1e300 has a 301-digit canonical form: it must not pass the parser."""
    o = obj(4)
    o["after"]["s"] = 1e300
    assert code_of(dump(o)) == "E_SCHEMA"
    for key in ("s", "d", "dec"):
        o = obj(4)
        o["after"][key] = 1.0000001e9
        assert code_of(dump(o)) == "E_SCHEMA", key
        o["after"][key] = -1.0000001e9
        assert code_of(dump(o)) == "E_SCHEMA", key
    big_params = {"k": "cfg", "v": 1, "seq": 9, "ts": 1797471000000, "key": "fsrs_params"}
    big_params |= {"scope": "all", "val": [1e300] * 17}
    assert code_of(dump(big_params)) == "E_SCHEMA"
    # The largest accepted values still fit the line limit after canonical re-serialization.
    top = dict(big_params, val=[-999999999.999999] * 21)
    line = ev.parse_line(dump(top), device_id=DEV)
    assert len(ev.serialize_line(line, device_id=DEV)) <= ev.LINE_MAX_BYTES
    o = obj(4)
    for key in ("s", "d", "dec"):
        o["after"][key] = -999999999.999999
    parsed = ev.parse_line(dump(o), device_id=DEV)
    assert len(ev.serialize_line(parsed, device_id=DEV)) <= ev.LINE_MAX_BYTES


def test_floats_are_rounded_to_six_decimals_and_serialized_without_exponent() -> None:
    assert ev.format_float(2.3065) == "2.3065"
    assert ev.format_float(1.0) == "1.0"
    assert ev.format_float(0.1 + 0.2) == "0.3"
    assert ev.format_float(1.2345674) == "1.234567"
    assert ev.format_float(1.2345676) == "1.234568"
    assert ev.format_float(-0.0) == "0.0"
    assert ev.format_float(-0.0000004) == "0.0"
    assert ev.format_float(0.000001) == "0.000001"
    assert ev.format_float(1e-7) == "0.0"
    assert ev.format_float(1e16) == "10000000000000000.0"
    assert ev.format_float(-12345.5) == "-12345.5"
    with pytest.raises(ev.EventError):
        ev.format_float(float("nan"))
    with pytest.raises(ev.EventError):
        ev.format_float(float("inf"))
    o = obj(4)
    o["after"]["s"] = 2.30654321
    o["after"]["d"] = 3
    parsed = ev.parse_line(dump(o), device_id=DEV)
    assert isinstance(parsed, ev.Rev) and parsed.after is not None
    assert parsed.after.s == 2.306543 and parsed.after.d == 3.0
    text = ev.serialize_line(parsed, device_id=DEV).decode()
    assert '"s":2.306543,"d":3.0,' in text


def test_serialization_is_compact_utf8_lf_only() -> None:
    for e in example_events():
        line = ev.serialize_line(e, device_id=DEV)
        text = line.decode("utf-8")
        assert text.endswith("}\n") and "\r" not in text and text.count("\n") == 1
        assert ", " not in text and ": " not in text
        assert line == ev.serialize_line(e, device_id=DEV)
        assert ev.canonical_json(e, device_id=DEV) + "\n" == text


def test_serialization_validates_before_writing() -> None:
    bad = ev.Rev(
        seq=1, ts=1, card="nope", rating=3, rk=0, ms=1, ivl=0, lastivl=0, fac=0, sched="sm2"
    )
    with pytest.raises(ev.EventError):
        ev.serialize_line(bad, device_id=DEV)
    ok_but_missing_star = ev.Rev(
        seq=1, ts=1, card=CARD, rating=3, rk=0, ms=1, ivl=0, lastivl=0, fac=0, sched="sm2"
    )
    with pytest.raises(ev.EventError):  # fq, did, ... are required on a normal device
        ev.serialize_line(ok_but_missing_star, device_id=DEV)
    line = ev.serialize_line(ok_but_missing_star, device_id=IMPORT_DEV)
    assert b'"fq"' not in line and b'"after"' not in line


# ---------------------------------------------------------------------------
# Common fields (6.2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("v", 2, "E_FORMAT"),
        ("v", 99, "E_FORMAT"),
        ("v", 0, "E_SCHEMA"),
        ("v", "1", "E_SCHEMA"),
        ("v", True, "E_SCHEMA"),
        ("v", 1.0, "E_SCHEMA"),
        ("seq", 0, "E_SCHEMA"),
        ("seq", -1, "E_SCHEMA"),
        ("seq", "3", "E_SCHEMA"),
        ("ts", 0, "E_SCHEMA"),
        ("ts", "17", "E_SCHEMA"),
        ("ts", None, "E_SCHEMA"),
        ("k", "REV", "E_SCHEMA"),
        ("k", "note", "E_SCHEMA"),
        ("k", 3, "E_SCHEMA"),
    ],
)
def test_common_field_violations(field: str, value: Any, code: str) -> None:
    o = obj(6)
    o[field] = value
    assert code_of(dump(o)) == code
    assert code_of(dump(o), strict=False) == code


@pytest.mark.parametrize("field", ["v", "seq", "ts", "k"])
def test_missing_common_field(field: str) -> None:
    o = obj(6)
    del o[field]
    assert code_of(dump(o)) == "E_SCHEMA"


def test_a_newer_v_is_E_FORMAT_even_when_reading_leniently() -> None:
    o = obj(1)
    o["v"] = 2
    o["brand_new"] = 1
    assert code_of(dump(o), strict=False) == "E_FORMAT"


# ---------------------------------------------------------------------------
# rev (6.3) and after (6.4)
# ---------------------------------------------------------------------------


def mutate_rev(path: str, value: Any) -> bytes:
    o = obj(9)
    target = o
    *parents, leaf = path.split(".")
    for part in parents:
        target = target[part]
    if value is KeyError:
        del target[leaf]
    else:
        target[leaf] = value
    return dump(o)


REV_BAD = [
    ("card", "e4ajq7ngxz5k2mrw"),
    ("card", "E4ajq7ngxz5k2mrw-t9f3a1c07"),
    ("card", f"{NOTE}-c0"),
    ("card", f"{NOTE}-c1000"),
    ("card", None),
    ("rating", 0),
    ("rating", 5),
    ("rating", "3"),
    ("rk", 4),
    ("rk", -1),
    ("fq", "other"),
    ("fq", None),
    ("fq", 1),
    ("did", "m5xk2r7tq3a1"),
    ("did", None),
    ("odid", "short"),
    ("ms", -1),
    ("ms", 3_600_001),
    ("ivl", "1"),
    ("lastivl", 1.5),
    ("fac", 10_001),
    ("fac", -1),
    ("rr", 1.01),
    ("rr", -0.01),
    ("rr", "0.5"),
    ("day", "2026-02-30"),
    ("day", "2026-12-1"),
    ("day", "20261218"),
    ("day", None),
    ("off", 841),
    ("off", -841),
    ("off", None),
    ("sched", "sm3"),
    ("sched", None),
    ("cv", "A1B2C3D4E5F6"),
    ("cv", "a1b2c3d4e5f"),
    ("bs", "t5d0e77b2"),
    ("bs", ["x"]),
    ("bs", [f"{NOTE}-c1"]),
    ("bs", ["c1"] * 21),
    ("lk", 0),
    ("lk", 3),
    ("lk", True),
    ("pe", "d-k3q7x2m6a4tb"),
    ("pe", "d-k3q7x2m6a4tb:0"),
    ("pe", 4),
    ("after", []),
    ("after.ty", 4),
    ("after.qu", -1),
    ("after.due", "2026-12-18"),
    ("after.ivl", -1),
    ("after.fac", 20_000),
    ("after.left", -1),
    ("after.left", "0"),
    ("after.s", "2"),
    ("after.s", [1]),
    ("after.dr", 1.5),
    ("after.lrt", 1.5),
    ("after.pos", -1),
    ("after.extra", 1),
    ("extra", 1),
]


@pytest.mark.parametrize(("path", "value"), REV_BAD, ids=[f"{p}={v!r}"[:60] for p, v in REV_BAD])
def test_rev_field_violations_are_E_SCHEMA(path: str, value: Any) -> None:
    assert code_of(mutate_rev(path, value)) == "E_SCHEMA"


@pytest.mark.parametrize(
    "path",
    ["card", "rating", "rk", "ms", "ivl", "lastivl", "fac", "sched", "after.ty", "after.qu",
     "after.due", "after.ivl", "after.fac", "after.left", "after.s", "after.d"],
)  # fmt: skip
def test_rev_required_fields_even_on_import_devices(path: str) -> None:
    line = mutate_rev(path, KeyError)
    assert code_of(line) == "E_SCHEMA"
    assert code_of(line, device_id=IMPORT_DEV) == "E_SCHEMA"


@pytest.mark.parametrize("path", ["fq", "did", "day", "off", "cv", "after"])
def test_rev_star_fields_are_required_on_normal_devices_only(path: str) -> None:
    line = mutate_rev(path, KeyError)
    assert code_of(line) == "E_SCHEMA"
    assert code_of(line, device_id=None) == "E_SCHEMA"
    parsed = ev.parse_line(line, device_id=IMPORT_DEV)
    assert isinstance(parsed, ev.Rev) and getattr(parsed, path) is None
    assert path not in parsed.nulls
    assert path.encode() not in ev.serialize_line(parsed, device_id=IMPORT_DEV)
    null_line = mutate_rev(path, None)
    if path in ("cv", "after"):  # nullable even on normal devices
        assert ev.parse_line(null_line, device_id=DEV).nulls >= {path}  # type: ignore[union-attr]
    parsed_null = ev.parse_line(null_line, device_id=IMPORT_DEV)
    assert path in parsed_null.nulls  # type: ignore[union-attr]
    out = ev.serialize_line(parsed_null, device_id=IMPORT_DEV)
    assert f'"{path}":null'.encode() in out


def test_rev_import_line_without_any_star_field() -> None:
    line = dump(
        {
            "v": 1,
            "seq": 1,
            "ts": 1700000000001,
            "k": "rev",
            "card": CARD,
            "rating": 3,
            "rk": 1,
            "ms": 0,
            "ivl": 10,
            "lastivl": 5,
            "fac": 2500,
            "sched": "import",
        }
    )
    parsed = ev.parse_line(line, device_id=IMPORT_DEV)
    assert isinstance(parsed, ev.Rev)
    assert parsed.fq is None and parsed.after is None and parsed.nulls == frozenset()
    assert ev.serialize_line(parsed, device_id=IMPORT_DEV) == (
        b'{"v":1,"seq":1,"ts":1700000000001,"k":"rev","card":"%s","rating":3,"rk":1,'
        b'"ms":0,"ivl":10,"lastivl":5,"fac":2500,"sched":"import"}\n' % CARD.encode()
    )
    assert code_of(line, device_id=DEV) == "E_SCHEMA"


def test_rev_optional_fields_accept_their_documented_values() -> None:
    o = obj(9)
    o.update({"odid": "q5xk2r7tq3ab", "rr": 0, "lk": 2, "bs": [], "pe": None})
    o["after"].update({"dr": 0.9, "dec": 0.5, "lrt": None, "pos": 7, "odue": 0})
    parsed = ev.parse_line(dump(o), device_id=DEV)
    assert isinstance(parsed, ev.Rev) and parsed.after is not None
    assert parsed.rr == 0.0 and parsed.bs == () and parsed.lk == 2
    assert parsed.nulls == {"pe"} and parsed.after.nulls == {"lrt"}
    out = ev.serialize_line(parsed, device_id=DEV)
    assert ev.parse_line(out, device_id=DEV) == parsed
    assert b'"rr":0.0' in out and b'"bs":[]' in out and b'"lrt":null' in out
    assert out.index(b'"odid"') < out.index(b'"ms"')


def test_rev_bs_allows_twenty_items() -> None:
    o = obj(9)
    o["bs"] = [f"c{i}" for i in range(1, 21)]
    assert len(ev.parse_line(dump(o), device_id=DEV).bs) == 20  # type: ignore[union-attr]


def test_after_due_depends_on_queue() -> None:
    for qu, due, ok in [
        (0, 1024, True),
        (0, "2026-12-18", False),
        (1, 1797471723, True),
        (1, "2026-12-18", False),
        (2, "2026-12-18", True),
        (2, 17, False),
        (3, "2026-12-18", True),
        (3, 17, False),
        (2, None, True),
    ]:
        o = obj(4)
        o["after"]["qu"] = qu
        o["after"]["due"] = due
        if ok:
            assert ev.parse_line(dump(o), device_id=DEV)
        else:
            assert code_of(dump(o)) == "E_SCHEMA", (qu, due)


def test_after_rejects_reps_and_lapses() -> None:
    for key in ("reps", "lapses"):
        o = obj(4)
        o["after"][key] = 1
        assert code_of(dump(o)) == "E_SCHEMA"
        lenient = ev.parse_line(dump(o), device_id=DEV, strict=False)
        assert isinstance(lenient, ev.Rev) and lenient.after is not None
        assert not hasattr(lenient.after, key)


# ---------------------------------------------------------------------------
# ovr (6.5)
# ---------------------------------------------------------------------------


def ovr_obj(op: str, tgt: str, val: Any, **extra: Any) -> dict[str, Any]:
    return {
        "v": 1,
        "seq": 5,
        "ts": 1797471800000,
        "k": "ovr",
        "op": op,
        "tgt": tgt,
        "val": val,
        **extra,
    }


DAY = {"day": "2026-12-17", "off": 540}
AFTER = obj(10)["after"]

OVR_GOOD = [
    ovr_obj("susp", CARD, True),
    ovr_obj("susp", CARD, False),
    ovr_obj("bury", CARD, True, **DAY),
    ovr_obj("bury", CARD, False, **DAY),
    ovr_obj("flag", CARD, 0),
    ovr_obj("flag", CARD, 7),
    ovr_obj("tag", NOTE, {"n": "marked", "on": False}),
    ovr_obj("tag", NOTE, {"n": "leech", "on": True}),
    ovr_obj("sched", CARD, {"why": "setdue", "rc": False}, after=AFTER),
    ovr_obj("sched", CARD, {"why": "import", "rc": True}, pe="d-k3q7x2m6a4tb:3", after=AFTER),
    ovr_obj("sched", CARD, {"why": "repos", "rc": False}, pe=None, after=AFTER),
    ovr_obj("extend", DECK, {"new": 0, "rev": 12}, **DAY),
]


@pytest.mark.parametrize("o", OVR_GOOD, ids=lambda o: f"{o['op']}-{json.dumps(o['val'])[:20]}")
def test_ovr_good_lines_round_trip_and_match_the_schema(o: dict[str, Any]) -> None:
    parsed = ev.parse_line(dump(o), device_id=DEV)
    assert isinstance(parsed, ev.Ovr) and parsed.op == o["op"]
    out = ev.serialize_line(parsed, device_id=DEV)
    assert ev.parse_line(out, device_id=DEV) == parsed
    assert ev.serialize_line(ev.parse_line(out, device_id=DEV), device_id=DEV) == out
    assert schema_lite.valid(json.loads(out), schema_lite.load("event.schema.json"))


OVR_BAD = [
    ovr_obj("nope", CARD, True),
    ovr_obj("susp", NOTE, True),
    ovr_obj("susp", DECK, True),
    ovr_obj("susp", CARD, 1),
    ovr_obj("susp", CARD, None),
    ovr_obj("susp", CARD, True, day="2026-12-17", off=0),
    ovr_obj("susp", CARD, True, after=AFTER),
    ovr_obj("bury", CARD, True),
    ovr_obj("bury", CARD, True, day="2026-12-17"),
    ovr_obj("bury", CARD, "yes", **DAY),
    ovr_obj("bury", CARD, True, pe=None, **DAY),
    ovr_obj("flag", CARD, 8),
    ovr_obj("flag", CARD, -1),
    ovr_obj("flag", CARD, True),
    ovr_obj("flag", CARD, 1.0),
    ovr_obj("tag", CARD, {"n": "marked", "on": True}),
    ovr_obj("tag", NOTE, {"n": "free text", "on": True}),
    ovr_obj("tag", NOTE, {"n": "marked"}),
    ovr_obj("tag", NOTE, {"n": "marked", "on": 1}),
    ovr_obj("tag", NOTE, {"n": "marked", "on": True, "extra": 1}),
    ovr_obj("tag", NOTE, True),
    ovr_obj("sched", CARD, {"why": "forget", "rc": True}),
    ovr_obj("sched", CARD, {"why": "other", "rc": True}, after=AFTER),
    ovr_obj("sched", CARD, {"why": "forget"}, after=AFTER),
    ovr_obj("sched", CARD, {"why": "forget", "rc": 1}, after=AFTER),
    ovr_obj("sched", NOTE, {"why": "forget", "rc": True}, after=AFTER),
    ovr_obj("sched", CARD, {"why": "forget", "rc": True}, after=None),
    ovr_obj("sched", CARD, {"why": "forget", "rc": True}, after=AFTER, **DAY),
    ovr_obj("sched", CARD, {"why": "forget", "rc": True}, after=AFTER, pe="bad"),
    ovr_obj("extend", DECK, {"new": 1, "rev": 2}),
    ovr_obj("extend", CARD, {"new": 1, "rev": 2}, **DAY),
    ovr_obj("extend", DECK, {"new": -1, "rev": 2}, **DAY),
    ovr_obj("extend", DECK, {"new": 1}, **DAY),
    ovr_obj("extend", DECK, {"new": 1, "rev": 2, "x": 3}, **DAY),
    ovr_obj("extend", DECK, 5, **DAY),
    ovr_obj("bury", CARD, True, day="2026-13-01", off=0),
    ovr_obj("bury", CARD, True, day="2026-12-17", off=900),
]


@pytest.mark.parametrize("o", OVR_BAD, ids=lambda o: f"{o['op']}-{json.dumps(o['val'])[:20]}")
def test_ovr_bad_lines_are_rejected(o: dict[str, Any]) -> None:
    assert code_of(dump(o)) == "E_SCHEMA"
    if o.get("day") == "2026-13-01":
        return  # a JSON schema does not check calendar dates
    assert not schema_lite.valid(json.loads(dump(o)), schema_lite.load("event.schema.json"))


def test_ovr_sched_pe_is_optional_and_null_is_preserved() -> None:
    no_pe = ovr_obj("sched", CARD, {"why": "resched", "rc": False}, after=AFTER)
    null_pe = ovr_obj("sched", CARD, {"why": "resched", "rc": False}, pe=None, after=AFTER)
    a = ev.parse_line(dump(no_pe), device_id=DEV)
    b = ev.parse_line(dump(null_pe), device_id=DEV)
    assert isinstance(a, ev.Ovr) and isinstance(b, ev.Ovr)
    assert a.pe is None and b.pe is None and a.nulls == frozenset() and b.nulls == {"pe"}
    assert b'"pe"' not in ev.serialize_line(a, device_id=DEV)
    assert b'"pe":null,"after"' in ev.serialize_line(b, device_id=DEV)


# ---------------------------------------------------------------------------
# undo (6.6)
# ---------------------------------------------------------------------------


def undo_obj(seq: int, tgt: Any, **extra: Any) -> dict[str, Any]:
    return {"v": 1, "seq": seq, "ts": 1797471860000, "k": "undo", "tgt": tgt, **extra}


def test_undo_forms() -> None:
    plain = ev.parse_line(dump(undo_obj(6, 5)), device_id=DEV)
    assert plain == ev.Undo(seq=6, ts=1797471860000, tgt=5)
    ranged = ev.parse_line(dump(undo_obj(1, 3, td=IMPORT_DEV, to=9)), device_id=DEV)
    assert isinstance(ranged, ev.Undo) and (ranged.td, ranged.tgt, ranged.to) == (IMPORT_DEV, 3, 9)
    single = ev.parse_line(dump(undo_obj(1, 3, td=IMPORT_DEV)), device_id=DEV)
    assert isinstance(single, ev.Undo) and single.to is None
    for u in (plain, ranged, single):
        out = ev.serialize_line(u, device_id=DEV)
        assert ev.parse_line(out, device_id=DEV) == u
    assert ev.serialize_line(ranged, device_id=DEV).endswith(
        b'"tgt":3,"td":"%s","to":9}\n' % IMPORT_DEV.encode()
    )


@pytest.mark.parametrize(
    "o",
    [
        undo_obj(6, 6),
        undo_obj(6, 7),
        undo_obj(6, 0),
        undo_obj(6, -1),
        undo_obj(6, "5"),
        undo_obj(6, 5, td="i-short"),
        undo_obj(6, 5, td="d-short"),
        undo_obj(6, 5, td="x-aaaaaaaaaaaa"),
        undo_obj(6, 5, td=DEV.upper()),
        undo_obj(6, 5, td=None),
        undo_obj(1, 5, td=OTHER_DEV, to=4),
        undo_obj(6, 5, to=9),
        undo_obj(1, 5, td=IMPORT_DEV, to=4),
        undo_obj(1, 5, td=IMPORT_DEV, to="9"),
        undo_obj(6, 5, extra=1),
        undo_obj(6, None),
    ],
)
def test_undo_violations(o: dict[str, Any]) -> None:
    assert code_of(dump(o)) == "E_SCHEMA"


def test_CI18_td_may_name_any_device_of_the_learner() -> None:
    """6.6 with CI-18 choice C: ``td`` is no longer limited to import devices."""
    for td in (OTHER_DEV, DEV, IMPORT_DEV):
        line = undo_obj(1, 5, td=td)
        parsed = ev.parse_line(dump(line), device_id=DEV)
        assert isinstance(parsed, ev.Undo) and parsed.td == td and parsed.to is None
        ranged = ev.parse_line(dump(undo_obj(1, 5, td=td, to=9)), device_id=DEV)
        assert isinstance(ranged, ev.Undo) and (ranged.td, ranged.tgt, ranged.to) == (td, 5, 9)
        assert ev.parse_line(ev.serialize_line(ranged, device_id=DEV), device_id=DEV) == ranged
    # The same line is read by the lenient parser and from an import device's own folder.
    for strict in (True, False):
        parsed = ev.parse_line(
            dump(undo_obj(1, 5, td=OTHER_DEV)), device_id=IMPORT_DEV, strict=strict
        )
        assert isinstance(parsed, ev.Undo) and parsed.td == OTHER_DEV


def test_CI18_the_json_schema_accepts_td_of_a_normal_device() -> None:
    event_schema = schema_lite.load("event.schema.json")
    for td in (OTHER_DEV, IMPORT_DEV):
        assert schema_lite.valid(undo_obj(1, 5, td=td, to=9), event_schema)
        assert schema_lite.valid(undo_obj(1, 5, td=td), event_schema)
    for td in ("x-aaaaaaaaaaaa", "d-short", DEV.upper()):
        assert not schema_lite.valid(undo_obj(1, 5, td=td), event_schema)
    assert not schema_lite.valid(undo_obj(1, 5, to=9), event_schema)  # to needs td


def test_undo_without_tgt_is_rejected() -> None:
    o = undo_obj(6, 5)
    del o["tgt"]
    assert code_of(dump(o)) == "E_SCHEMA"


def stream(*lines: dict[str, Any]) -> list[Any]:
    base = 1_797_000_000_000
    out = []
    for i, line in enumerate(lines, start=1):
        o = copy.deepcopy(line)
        o["seq"], o["ts"] = i, base + i
        out.append(ev.parse_line(dump(o), device_id=DEV))
    return out


def tag_line() -> dict[str, Any]:
    return ovr_obj("tag", NOTE, {"n": "marked", "on": True})


def test_T10_structure_of_undo_chains() -> None:
    cfg = {"v": 1, "seq": 1, "ts": 1, "k": "cfg", "key": "fsrs", "scope": "all", "val": True}
    ev.validate_device_stream(stream(tag_line(), undo_obj(2, 1)), DEV)
    ev.validate_device_stream(stream(tag_line(), tag_line(), undo_obj(3, 2), undo_obj(4, 1)), DEV)
    # Two undos for one target: the second is rejected (V09).
    with pytest.raises(ev.EventError) as dup:
        ev.validate_device_stream(stream(tag_line(), undo_obj(2, 1), undo_obj(3, 1)), DEV)
    assert dup.value.code == "E_SCHEMA"
    # undo of an undo (redo) and undo of cfg do not exist.
    with pytest.raises(ev.EventError):
        ev.validate_device_stream(stream(tag_line(), undo_obj(2, 1), undo_obj(3, 2)), DEV)
    with pytest.raises(ev.EventError):
        ev.validate_device_stream(stream(cfg, undo_obj(2, 1)), DEV)
    # A later seq cannot be undone (also caught at parse time).
    with pytest.raises(ev.EventError):
        stream(tag_line(), undo_obj(2, 3), tag_line())
    # Targets below start_seq belong to the already stored part and are not checked here.
    later = stream(tag_line(), tag_line(), undo_obj(3, 1))[2:]
    ev.validate_device_stream(later, DEV, start_seq=3)


def test_T10_import_range_undos_may_not_overlap_in_one_stream() -> None:
    first = undo_obj(1, 3, td=IMPORT_DEV, to=9)
    ev.validate_device_stream(stream(first, undo_obj(2, 10, td=IMPORT_DEV, to=12)), DEV)
    ev.validate_device_stream(stream(first, undo_obj(2, 3, td="i-aaaaaaaaaaaa", to=9)), DEV)
    with pytest.raises(ev.EventError):
        ev.validate_device_stream(stream(first, undo_obj(2, 9, td=IMPORT_DEV)), DEV)


def _rejected(*lines: dict[str, Any], device: str = DEV, **kwargs: Any) -> ev.EventError:
    with pytest.raises(ev.EventError) as info:
        ev.validate_device_stream(stream(*lines), device, **kwargs)
    return info.value


def test_CI11_a_plain_undo_and_a_td_range_of_the_same_device_may_not_overlap() -> None:
    """V09: one undo per target in one device stream, whatever form the two undos have."""
    imported = [tag_line(), tag_line(), tag_line()]
    plain = undo_obj(4, 1)
    for first, second in (
        (plain, undo_obj(5, 1, td=DEV, to=2)),  # td range of this device covers the target
        (undo_obj(4, 1, td=DEV, to=2), undo_obj(5, 1)),  # the same, the other way round
        (plain, undo_obj(5, 1, td=DEV)),  # a single td of this device
        (undo_obj(4, 2, td=DEV, to=3), undo_obj(5, 3, td=DEV, to=3)),
    ):
        error = _rejected(*imported, first, second)
        assert error.code == "E_SCHEMA" and error.field == "tgt"
    # No overlap: both are fine.
    ev.validate_device_stream(stream(*imported, plain, undo_obj(5, 2, td=DEV, to=3)), DEV)
    ev.validate_device_stream(stream(*imported, undo_obj(4, 1, td=DEV), undo_obj(5, 2)), DEV)


def test_CI11_an_import_stream_rejects_a_plain_undo_inside_its_own_td_range() -> None:
    """The case CI-11 measured: tgt 1 and a td range 1..2 of the import device itself."""
    lines = [tag_line(), tag_line(), tag_line()]
    ev.validate_device_stream(stream(*lines, undo_obj(4, 1)), IMPORT_DEV)
    assert _rejected(*lines, undo_obj(4, 1), undo_obj(5, 1, td=IMPORT_DEV, to=2), device=IMPORT_DEV)
    assert _rejected(*lines, undo_obj(4, 1, td=IMPORT_DEV, to=2), undo_obj(5, 2), device=IMPORT_DEV)


def test_CI11_ranges_on_different_target_devices_never_clash() -> None:
    lines = [tag_line(), tag_line()]
    # The same numbers, three target devices (this one, a normal one, an import one).
    ev.validate_device_stream(
        stream(
            *lines,
            undo_obj(3, 1),
            undo_obj(4, 1, td=OTHER_DEV, to=2),
            undo_obj(5, 1, td=IMPORT_DEV, to=2),
            undo_obj(6, 2),
        ),
        DEV,
    )
    # Two devices of one learner each undo the same other-device range: each stream passes
    # on its own (the server does not compare across devices, 6.6 rule 4 and 6).
    for device in (DEV, OTHER_DEV):
        ev.validate_device_stream(stream(undo_obj(1, 3, td=IMPORT_DEV, to=9)), device)
        ev.validate_device_stream(stream(undo_obj(1, 3, td="d-bbbbbbbbbbbb", to=9)), device)
    # Inside one stream a repeat on the other-device range is still rejected.
    assert _rejected(undo_obj(1, 3, td=OTHER_DEV, to=9), undo_obj(2, 9, td=OTHER_DEV))
    ev.validate_device_stream(
        stream(undo_obj(1, 3, td=OTHER_DEV, to=9), undo_obj(2, 10, td=OTHER_DEV)), DEV
    )


def test_CI11_the_line_stream_runs_across_parts_and_chunks() -> None:
    lines = [tag_line(), tag_line(), tag_line(), undo_obj(4, 1)]
    whole = stream(*lines, undo_obj(5, 1, td=DEV))
    with pytest.raises(ev.EventError):
        ev.validate_device_stream(whole, DEV)  # parts joined: one stream
    # A chunk that starts later cannot see the earlier undo (recover_state checks chunks).
    ev.validate_device_stream(whole[4:], DEV, start_seq=5)


def test_CI11_a_range_that_ends_before_it_starts_is_rejected() -> None:
    bad = ev.Undo(seq=2, ts=1_797_000_000_002, tgt=5, td=OTHER_DEV, to=4)
    first = stream(tag_line())
    with pytest.raises(ev.EventError) as info:
        ev.validate_device_stream([*first, bad], DEV)
    assert info.value.code == "E_SCHEMA"


def test_CI11_many_undos_are_checked_without_a_quadratic_scan() -> None:
    count = 20_000
    base = 1_797_000_000_000
    lines: list[Any] = [
        ev.Ovr(seq=i, ts=base + i, op="susp", tgt=CARD, val=True) for i in range(1, count + 1)
    ]
    lines += [
        ev.Undo(seq=count + i, ts=base + count + i, tgt=count + 1 - i) for i in range(1, count + 1)
    ]
    ev.validate_device_stream(lines, DEV)
    lines.append(ev.Undo(seq=2 * count + 1, ts=base + 2 * count + 1, tgt=777, td=DEV, to=778))
    with pytest.raises(ev.EventError):
        ev.validate_device_stream(lines, DEV)


# ---------------------------------------------------------------------------
# cfg (6.7) and T19
# ---------------------------------------------------------------------------


def cfg_obj(key: str, scope: str, val: Any) -> dict[str, Any]:
    return {
        "v": 1,
        "seq": 1,
        "ts": 1797471000000,
        "k": "cfg",
        "key": key,
        "scope": scope,
        "val": val,
    }


P17 = [0.5] * 17
CFG_GOOD = [
    cfg_obj("rollover", "all", 0),
    cfg_obj("rollover", "all", 23),
    cfg_obj("rollover", "all", None),
    cfg_obj("fsrs", "all", True),
    cfg_obj("fsrs", "all", None),
    cfg_obj("new_limit", f"d:{DECK}", 0),
    cfg_obj("new_limit", "p:aaaaaaaaaaaa", 9999),
    cfg_obj("review_limit", f"d:{DECK}", 200),
    cfg_obj("review_limit", "p:aaaaaaaaaaaa", None),
    cfg_obj("dr", "all", 0.7),
    cfg_obj("dr", f"d:{DECK}", 0.99),
    cfg_obj("dr", "p:aaaaaaaaaaaa", 0.9),
    cfg_obj("fsrs_params", "all", P17),
    cfg_obj("fsrs_params", "p:aaaaaaaaaaaa", [1.25] * 19),
    cfg_obj("fsrs_params", "all", [3] * 21),
    cfg_obj("app", "all", "0.1.0"),
    cfg_obj("app", "all", "12.0.103-rc.1"),
    cfg_obj("app", "all", "1.2.3+build.7"),
    cfg_obj("app", "all", None),
]


@pytest.mark.parametrize(
    "o", CFG_GOOD, ids=lambda o: f"{o['key']}-{o['scope'][:2]}-{str(o['val'])[:12]}"
)
def test_cfg_good_lines(o: dict[str, Any]) -> None:
    parsed = ev.parse_line(dump(o), device_id=DEV)
    assert isinstance(parsed, ev.Cfg)
    out = ev.serialize_line(parsed, device_id=DEV)
    assert ev.parse_line(out, device_id=DEV) == parsed
    assert schema_lite.valid(json.loads(out), schema_lite.load("event.schema.json"))
    assert (parsed.val is None) == (o["val"] is None)


CFG_BAD = [
    cfg_obj("rollover", "all", 24),
    cfg_obj("rollover", "all", -1),
    cfg_obj("rollover", "all", True),
    cfg_obj("rollover", "all", 4.0),
    cfg_obj("rollover", f"d:{DECK}", 4),
    cfg_obj("fsrs", "all", 1),
    cfg_obj("fsrs", "all", "true"),
    cfg_obj("fsrs", f"p:{DECK}", True),
    cfg_obj("new_limit", "all", 20),
    cfg_obj("new_limit", f"d:{DECK}", 10_000),
    cfg_obj("new_limit", f"d:{DECK}", -1),
    cfg_obj("review_limit", "all", 20),
    cfg_obj("dr", "all", 0.69),
    cfg_obj("dr", "all", 0.991),
    cfg_obj("dr", "all", 1),
    cfg_obj("dr", "all", "0.9"),
    cfg_obj("fsrs_params", f"d:{DECK}", P17),
    cfg_obj("fsrs_params", "all", [0.5] * 18),
    cfg_obj("fsrs_params", "all", [0.5] * 20),
    cfg_obj("fsrs_params", "all", []),
    cfg_obj("fsrs_params", "all", [0.5] * 16 + ["x"]),
    cfg_obj("fsrs_params", "all", 0.5),
    cfg_obj("app", f"d:{DECK}", "0.1.0"),
    cfg_obj("app", "all", "0.1"),
    cfg_obj("app", "all", "v0.1.0"),
    cfg_obj("app", "all", "0.1.0\n"),
    cfg_obj("app", "all", "0.1.0-" + "x" * 21),
    cfg_obj("app", "all", "0.1.0-"),
    cfg_obj("app", "all", 1),
    cfg_obj("rollover", "ALL", 4),
    cfg_obj("rollover", "all ", 4),
    cfg_obj("new_limit", "d:short", 4),
    cfg_obj("new_limit", "x:aaaaaaaaaaaa", 4),
    cfg_obj("new_limit", "", 4),
]


@pytest.mark.parametrize(
    "o", CFG_BAD, ids=lambda o: f"{o['key']}-{o['scope'][:5]}-{str(o['val'])[:12]}"
)
def test_cfg_bad_lines_are_rejected(o: dict[str, Any]) -> None:
    assert code_of(dump(o)) == "E_SCHEMA"
    assert code_of(dump(o), strict=False) == "E_SCHEMA"


@pytest.mark.parametrize("missing", ["key", "scope", "val"])
def test_cfg_missing_fields(missing: str) -> None:
    o = cfg_obj("fsrs", "all", True)
    del o[missing]
    assert code_of(dump(o)) == "E_SCHEMA"


def test_T19_unknown_cfg_key_is_E_SCHEMA() -> None:
    for key in ("theme", "timezone", "ROLLOVER", "learn_ahead", ""):
        assert code_of(dump(cfg_obj(key, "all", 1))) == "E_SCHEMA"


def test_T19_unknown_keys_are_E_SCHEMA_in_every_kind() -> None:
    for seq in (1, 3, 4, 5, 6, 7, 8, 10, 11):
        o = obj(seq)
        o["comment"] = "free text"
        assert code_of(dump(o)) == "E_SCHEMA", seq
    for seq in (3, 10):
        o = obj(seq)
        o["after"]["note"] = "x"
        assert code_of(dump(o)) == "E_SCHEMA"
    o = obj(5)
    o["val"]["extra"] = 1
    assert code_of(dump(o)) == "E_SCHEMA"


def test_T19_unknown_keys_do_not_validate_against_the_schema_either() -> None:
    event_schema = schema_lite.load("event.schema.json")
    for seq in (1, 3, 5, 6, 10):
        o = obj(seq)
        o["comment"] = "free text"
        assert not schema_lite.valid(o, event_schema)


def test_T19_strings_are_never_free_text() -> None:
    # Every string value in a valid event matches a pattern or an enum.
    for e in example_events():
        d = ev.event_to_dict(e, device_id=DEV)
        flat = list(_strings(d))
        assert all(len(s) <= 40 for s in flat)


def _strings(value: Any) -> Any:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def test_lenient_reader_skips_unknown_ops_and_cfg_keys_and_drops_unknown_fields() -> None:
    new_op = dump(ovr_obj("pin", CARD, True))
    assert code_of(new_op) == "E_SCHEMA"
    skipped = ev.parse_line(new_op, device_id=DEV, strict=False)
    assert isinstance(skipped, ev.UnknownEvent) and skipped.k == "ovr" and skipped.seq == 5
    new_key = dump(cfg_obj("theme", "all", "dark"))
    skipped_cfg = ev.parse_line(new_key, device_id=DEV, strict=False)
    assert isinstance(skipped_cfg, ev.UnknownEvent) and skipped_cfg.k == "cfg"
    assert ev.sort_key(skipped_cfg, DEV) == (skipped_cfg.ts, DEV.encode(), 1)
    o = obj(4)
    o["future_field"] = {"a": 1}
    o["after"]["future"] = 2
    lenient = ev.parse_line(dump(o), device_id=DEV, strict=False)
    assert lenient == ev.parse_line(EXAMPLE_LINES[3], device_id=DEV)
    # A new kind needs a new v (14.2), so an unknown k is rejected even leniently.
    unknown_kind = dump({"v": 1, "seq": 1, "ts": 1, "k": "xyz"})
    assert code_of(unknown_kind, strict=False) == "E_SCHEMA"


def test_unknown_ovr_op_must_still_have_valid_common_fields() -> None:
    o = ovr_obj("pin", CARD, True)
    o["seq"] = 0
    assert code_of(dump(o), strict=False) == "E_SCHEMA"


def test_event_from_dict_rejects_bad_input_types() -> None:
    with pytest.raises(ev.EventError):
        ev.event_from_dict([])  # type: ignore[arg-type]
    with pytest.raises(ev.EventError) as info:
        ev.event_from_dict(obj(1), device_id="not-a-device")
    assert info.value.code == "E_PATH"
    assert ev.event_from_dict(obj(1)) == ev.event_from_dict(obj(1), device_id=DEV)


# ---------------------------------------------------------------------------
# Schema files agree with the parser
# ---------------------------------------------------------------------------


def test_schema_files_exist_and_are_loadable_json() -> None:
    assert len(ev.SCHEMA_FILES) == 7
    for name in ev.SCHEMA_FILES:
        path = ev.schema_path(name)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert data["$id"] == name
        assert path.read_text(encoding="utf-8").endswith("\n")
    with pytest.raises(KeyError):
        ev.schema_path("other.json")
    assert {p.name for p in ev.SCHEMA_DIR.glob("*.json")} == set(ev.SCHEMA_FILES)


def test_schema_properties_equal_the_parser_allow_lists() -> None:
    def props(name: str) -> set[str]:
        return set(schema_lite.load(name)["properties"])

    assert props("rev.schema.json") == set(ev.COMMON_KEYS + ev.REV_KEYS)
    assert props("after.schema.json") == set(ev.AFTER_KEYS)
    assert props("ovr.schema.json") == set(ev.COMMON_KEYS + ev.OVR_KEYS)
    assert props("undo.schema.json") == set(ev.COMMON_KEYS + ev.UNDO_KEYS)
    assert props("cfg.schema.json") == set(ev.COMMON_KEYS + ev.CFG_KEYS)
    assert set(schema_lite.load("after.schema.json")["required"]) == set(ev.AFTER_REQUIRED)
    rev = schema_lite.load("rev.schema.json")
    assert set(rev["required"]) == set(ev.COMMON_KEYS + ev.REV_REQUIRED)
    assert set(rev["x-required-on-non-import-devices"]) == set(ev.REV_REQUIRED_NON_IMPORT)


def test_schema_enums_equal_the_parser_enums() -> None:
    rev = schema_lite.load("rev.schema.json")["properties"]
    assert set(rev["fq"]["enum"]) - {None} == set(ev.FQ_VALUES)
    assert set(rev["sched"]["enum"]) == set(ev.SCHED_VALUES)
    ovr = schema_lite.load("ovr.schema.json")["properties"]
    assert set(ovr["op"]["enum"]) == set(ev.OVR_OPS)
    assert set(schema_lite.load("cfg.schema.json")["properties"]["key"]["enum"]) == set(
        ev.CFG_KEY_NAMES
    )
    kinds = {
        c["if"]["properties"]["k"]["const"] for c in schema_lite.load("event.schema.json")["allOf"]
    }
    assert kinds == set(ev.EVENT_KINDS)


def test_schema_agrees_with_the_parser_on_the_bad_tables() -> None:
    event_schema = schema_lite.load("event.schema.json")
    for path, value in REV_BAD:
        if path == "after.due" or (path == "bs" and value == [f"{NOTE}-c1"]):
            continue  # qu/due pairing is a cross-field rule the parser alone checks
        line = json.loads(mutate_rev(path, value))
        if path in {"fq", "did", "day", "off"} and value is None:
            continue  # null is legal for import devices, which a schema cannot see
        if value == "2026-02-30":
            continue  # a JSON schema does not check calendar dates
        assert not schema_lite.valid(line, event_schema), (path, value)
    for o in CFG_BAD:
        if o["key"] == "app" and o["val"] == "0.1.0\n":
            continue  # '$' in the schema's regular expression tolerates a trailing LF
        assert not schema_lite.valid(o, event_schema), o


# ---------------------------------------------------------------------------
# Property tests: generated events round trip, fuzzed bytes never crash
# ---------------------------------------------------------------------------

B32 = "abcdefghijklmnopqrstuvwxyz234567"
HEX = "0123456789abcdef"
floats6 = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False).map(
    lambda x: round(x, 6) + 0.0
)
unit6 = st.floats(min_value=0, max_value=1, allow_nan=False).map(lambda x: round(x, 6) + 0.0)
days = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31)).map(date.isoformat)
note_ids = st.text(B32, min_size=16, max_size=16)
deck_ids = st.text(B32, min_size=12, max_size=12)
card_keys = st.builds(
    lambda n, s: f"{n}-{s}",
    note_ids,
    st.one_of(
        st.text(HEX, min_size=8, max_size=8).map(lambda t: "t" + t),
        st.integers(1, 500).map(lambda n: f"c{n}"),
    ),
)
event_refs = st.builds(
    lambda p, d, n: f"{p}-{d}:{n}",
    st.sampled_from("di"),
    st.text(B32, min_size=12, max_size=12),
    st.integers(1, 10**6),
)
seqs = st.integers(2, 10**6)
tss = st.integers(1, 2 * 10**12)


@st.composite
def maybe(draw: Any, strategy: Any, key: str, nulls: set[str]) -> Any:
    """Draw an optional nullable field: absent, explicit null, or a value."""
    choice = draw(st.sampled_from(["absent", "null", "value"]))
    if choice == "value":
        return draw(strategy)
    if choice == "null":
        nulls.add(key)
    return None


@st.composite
def afters(draw: Any) -> ev.After:
    qu = draw(st.integers(0, 3))
    due = draw(
        st.one_of(
            st.none(),
            st.integers(0, 10**10) if qu in (0, 1) else days,  # type: ignore[arg-type]
        )
    )
    nulls: set[str] = set()
    return ev.After(
        ty=draw(st.integers(0, 3)),
        qu=qu,
        due=due,
        ivl=draw(st.integers(0, 36500)),
        fac=draw(st.integers(0, 10000)),
        left=draw(st.integers(0, 10**6)),
        s=draw(st.one_of(st.none(), floats6)),
        d=draw(st.one_of(st.none(), floats6)),
        dr=draw(maybe(unit6, "dr", nulls)),
        dec=draw(maybe(floats6, "dec", nulls)),
        lrt=draw(maybe(st.integers(0, 2 * 10**9), "lrt", nulls)),
        pos=draw(maybe(st.integers(0, 10**6), "pos", nulls)),
        odue=draw(maybe(st.integers(0, 10**6), "odue", nulls)),
        nulls=frozenset(nulls),
    )


@st.composite
def revs(draw: Any, import_device: bool = False) -> ev.Rev:
    nulls: set[str] = set()

    def star(strategy: Any, key: str, nullable: bool = False) -> Any:
        if import_device:
            return draw(maybe(strategy, key, nulls))
        if nullable and draw(st.booleans()):
            nulls.add(key)
            return None
        return draw(strategy)

    bs = draw(st.one_of(st.none(), st.lists(st.sampled_from(["c1", "t5d0e77b2"]), max_size=20)))
    return ev.Rev(
        seq=draw(seqs),
        ts=draw(tss),
        card=draw(card_keys),
        rating=draw(st.integers(1, 4)),
        rk=draw(st.integers(0, 3)),
        ms=draw(st.integers(0, 3_600_000)),
        ivl=draw(st.integers(-86400, 36500)),
        lastivl=draw(st.integers(-86400, 36500)),
        fac=draw(st.integers(0, 10000)),
        sched=draw(st.sampled_from(ev.SCHED_VALUES)),
        fq=star(st.sampled_from(ev.FQ_VALUES), "fq"),
        did=star(deck_ids, "did"),
        odid=draw(maybe(deck_ids, "odid", nulls)),
        rr=draw(maybe(unit6, "rr", nulls)),
        day=star(days, "day"),
        off=star(st.integers(-840, 840), "off"),
        cv=star(st.text(HEX, min_size=12, max_size=12), "cv", nullable=True),
        bs=None if bs is None else tuple(bs),
        lk=draw(st.one_of(st.none(), st.sampled_from([1, 2]))),
        pe=draw(maybe(event_refs, "pe", nulls)),
        after=star(afters(), "after", nullable=True),
        nulls=frozenset(nulls),
    )


@st.composite
def ovrs(draw: Any) -> ev.Ovr:
    op = draw(st.sampled_from(ev.OVR_OPS))
    nulls: set[str] = set()
    after = pe = day = off = None
    if op in ("susp", "bury"):
        tgt, val = draw(card_keys), draw(st.booleans())
    elif op == "flag":
        tgt, val = draw(card_keys), draw(st.integers(0, 7))
    elif op == "tag":
        tgt = draw(note_ids)
        val = ev.TagVal(n=draw(st.sampled_from(ev.TAG_NAMES)), on=draw(st.booleans()))
    elif op == "sched":
        tgt = draw(card_keys)
        val = ev.SchedVal(why=draw(st.sampled_from(ev.SCHED_WHY)), rc=draw(st.booleans()))
        after = draw(afters())
        pe = draw(maybe(event_refs, "pe", nulls))
    else:
        tgt = draw(deck_ids)
        val = ev.ExtendVal(new=draw(st.integers(0, 9999)), rev=draw(st.integers(0, 9999)))
    if op in ("bury", "extend"):
        day, off = draw(days), draw(st.integers(-840, 840))
    return ev.Ovr(
        seq=draw(seqs),
        ts=draw(tss),
        op=op,
        tgt=tgt,
        val=val,
        pe=pe,
        after=after,
        day=day,
        off=off,
        nulls=frozenset(nulls),
    )


@st.composite
def undos(draw: Any) -> ev.Undo:
    if draw(st.booleans()):
        seq = draw(seqs)
        return ev.Undo(seq=seq, ts=draw(tss), tgt=draw(st.integers(1, seq - 1)))
    tgt = draw(st.integers(1, 10**6))
    to = draw(st.one_of(st.none(), st.integers(tgt, 10**6)))
    td = draw(st.sampled_from("di")) + "-" + draw(st.text(B32, min_size=12, max_size=12))
    return ev.Undo(seq=draw(st.integers(1, 10**6)), ts=draw(tss), tgt=tgt, td=td, to=to)


@st.composite
def cfgs(draw: Any) -> ev.Cfg:
    key = draw(st.sampled_from(ev.CFG_KEY_NAMES))
    deck = "d:" + draw(deck_ids)
    preset = "p:" + draw(deck_ids)
    scope: str
    val: Any
    if key == "rollover":
        scope, val = "all", draw(st.one_of(st.none(), st.integers(0, 23)))
    elif key == "fsrs":
        scope, val = "all", draw(st.one_of(st.none(), st.booleans()))
    elif key in ("new_limit", "review_limit"):
        scope = draw(st.sampled_from([deck, preset]))
        val = draw(st.one_of(st.none(), st.integers(0, 9999)))
    elif key == "dr":
        scope = draw(st.sampled_from(["all", deck, preset]))
        val = draw(
            st.one_of(
                st.none(),
                st.floats(0.7, 0.99, allow_nan=False).map(
                    lambda x: min(0.99, max(0.7, round(x, 6)))
                ),
            )
        )
    elif key == "fsrs_params":
        scope = draw(st.sampled_from(["all", preset]))
        n = draw(st.sampled_from([17, 19, 21]))
        val = draw(st.one_of(st.none(), st.lists(floats6, min_size=n, max_size=n).map(tuple)))
    else:
        scope = "all"
        val = draw(
            st.one_of(
                st.none(),
                st.builds(
                    lambda a, b, c, tail: f"{a}.{b}.{c}{tail}",
                    st.integers(0, 999),
                    st.integers(0, 999),
                    st.integers(0, 999),
                    st.sampled_from(["", "-rc.1", "+build5"]),
                ),
            )
        )
    return ev.Cfg(seq=draw(seqs), ts=draw(tss), key=key, scope=scope, val=val)


def assert_round_trip(e: Any, device_id: str) -> bytes:
    line = ev.serialize_line(e, device_id=device_id)
    assert line.endswith(b"\n") and line.count(b"\n") == 1 and b"\r" not in line
    assert len(line) <= ev.LINE_MAX_BYTES
    parsed = ev.parse_line(line, device_id=device_id)
    assert parsed == e
    assert ev.serialize_line(parsed, device_id=device_id) == line
    assert ev.canonical_key(parsed) == ev.canonical_key(e)
    assert schema_lite.valid(json.loads(line), schema_lite.load("event.schema.json"))
    return line


@given(revs())
@HYP
def test_property_rev_round_trip(e: ev.Rev) -> None:
    assert_round_trip(e, DEV)


@given(revs(import_device=True))
@HYP
def test_property_import_rev_round_trip(e: ev.Rev) -> None:
    assert_round_trip(e, IMPORT_DEV)


@given(ovrs())
@HYP
def test_property_ovr_round_trip(e: ev.Ovr) -> None:
    assert_round_trip(e, DEV)


@given(undos())
@HYP
def test_property_undo_round_trip(e: ev.Undo) -> None:
    assert_round_trip(e, DEV)


@given(cfgs())
@HYP
def test_property_cfg_round_trip(e: ev.Cfg) -> None:
    assert_round_trip(e, DEV)


@given(st.one_of(revs(), ovrs(), undos(), cfgs()), st.randoms(use_true_random=False))
@HYP
def test_property_key_order_does_not_change_the_parse(e: Any, rnd: random.Random) -> None:
    line = ev.serialize_line(e, device_id=DEV)
    o = json.loads(line)
    items = list(o.items())
    rnd.shuffle(items)
    again = ev.parse_line(json.dumps(dict(items), ensure_ascii=False), device_id=DEV)
    assert again == e and ev.serialize_line(again, device_id=DEV) == line


@given(st.binary(max_size=300))
@HYP
def test_property_random_bytes_only_raise_EventError(data: bytes) -> None:
    try:
        ev.parse_line(data, device_id=DEV)
    except ev.EventError:
        pass


def test_mutated_example_lines_are_rejected_or_stay_canonical() -> None:
    rng = random.Random(1217)
    accepted = rejected = 0
    for _ in range(4000):
        line = bytearray(rng.choice(EXAMPLE_LINES))
        for _ in range(rng.randint(1, 3)):
            pos = rng.randrange(len(line))
            action = rng.choice(["flip", "delete", "insert", "dup"])
            if action == "flip":
                line[pos] = rng.randrange(256)
            elif action == "delete":
                del line[pos]
            elif action == "insert":
                line.insert(pos, rng.choice(b'{}[]",:0123456789-.eE tf"\\\r\n'))
            else:
                line[pos:pos] = line[pos : pos + rng.randint(1, 8)]
        try:
            parsed = ev.parse_line(bytes(line), device_id=DEV)
        except ev.EventError as exc:
            assert exc.code in ev.ERROR_CODES
            rejected += 1
            continue
        accepted += 1
        out = ev.serialize_line(parsed, device_id=DEV)
        assert ev.parse_line(out, device_id=DEV) == parsed
        assert ev.serialize_line(ev.parse_line(out, device_id=DEV), device_id=DEV) == out
    assert rejected > 1000 and accepted >= 0


def test_limits_match_the_contract_table() -> None:
    d = ev.DEFAULT_LIMITS
    assert (d.line_bytes, d.part_bytes, d.profile_bytes) == (4096, 524_288, 4096)
    assert (d.devices_per_learner, d.submit_lines, d.submit_bytes) == (32, 10_000, 4 * 1024 * 1024)
    assert (d.learner_bytes, d.pending_branch_bytes) == (134_217_728, 262_144)
    assert (d.ts_future_ms, d.ts_min) == (600_000, 1_700_000_000_000)
    assert ev.MAX_JSON_DEPTH == 4 and ev.EVENT_SCHEMA_VERSION == 1
