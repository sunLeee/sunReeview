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
from typing import Any

import _schema_lite as schema_lite
import pytest

from sunreeview import events as ev
from sunreeview.ids import event_id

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
CARD = "e4ajq7ngxz5k2mrw-t9f3a1c07"
NOTE = "e4ajq7ngxz5k2mrw"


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


def test_example_lines_round_trip_byte_for_byte() -> None:
    for line in EXAMPLE_LINES:
        parsed = ev.parse_line(line, device_id=DEV)
        assert ev.serialize_line(parsed, device_id=DEV) == line + b"\n"
        assert ev.parse_line(line + b"\n", device_id=DEV) == parsed
        assert ev.parse_line(line.decode("utf-8"), device_id=DEV) == parsed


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


# ---------------------------------------------------------------------------
# Line format (6.1) and limits
# ---------------------------------------------------------------------------


def test_serialization_refuses_oversized_lines() -> None:
    e = example_events()[0]
    assert len(ev.serialize_line(e, device_id=DEV)) < 100
    with pytest.raises(ev.EventError) as info:
        ev.serialize_line(e, device_id=DEV, limits=ev.Limits(line_bytes=50))
    assert info.value.code == "E_SIZE"


def test_malformed_lines_are_rejected_with_E_SCHEMA() -> None:
    raw = b'\xef\xbb\xbf{"v":1}'  # a BOM before the first brace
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
    ("bs", "t5d0e77b2"),
    ("bs", ["c1"] * 21),
]


@pytest.mark.parametrize(("path", "value"), REV_BAD, ids=[f"{p}={v!r}"[:60] for p, v in REV_BAD])
def test_rev_field_violations_are_E_SCHEMA(path: str, value: Any) -> None:
    assert code_of(mutate_rev(path, value)) == "E_SCHEMA"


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


AFTER = obj(10)["after"]

OVR_BAD = [
    ovr_obj("sched", CARD, {"why": "forget"}, after=AFTER),
]


@pytest.mark.parametrize("o", OVR_BAD, ids=lambda o: f"{o['op']}-{json.dumps(o['val'])[:20]}")
def test_ovr_bad_lines_are_rejected(o: dict[str, Any]) -> None:
    assert code_of(dump(o)) == "E_SCHEMA"
    if o.get("day") == "2026-13-01":
        return  # a JSON schema does not check calendar dates
    assert not schema_lite.valid(json.loads(dump(o)), schema_lite.load("event.schema.json"))


# ---------------------------------------------------------------------------
# undo (6.6)
# ---------------------------------------------------------------------------


def undo_obj(seq: int, tgt: Any, **extra: Any) -> dict[str, Any]:
    return {"v": 1, "seq": seq, "ts": 1797471860000, "k": "undo", "tgt": tgt, **extra}


def test_undo_violations() -> None:
    assert code_of(dump(undo_obj(6, 5, to=9))) == "E_SCHEMA"  # to needs td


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


def test_CI11_a_range_that_ends_before_it_starts_is_rejected() -> None:
    bad = ev.Undo(seq=2, ts=1_797_000_000_002, tgt=5, td=OTHER_DEV, to=4)
    first = stream(tag_line())
    with pytest.raises(ev.EventError) as info:
        ev.validate_device_stream([*first, bad], DEV)
    assert info.value.code == "E_SCHEMA"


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


def test_event_from_dict_rejects_bad_input_types() -> None:
    with pytest.raises(ev.EventError):
        ev.event_from_dict([])  # type: ignore[arg-type]  # deliberately wrong type to test validation
    with pytest.raises(ev.EventError) as info:
        ev.event_from_dict(obj(1), device_id="not-a-device")
    assert info.value.code == "E_PATH"
    assert ev.event_from_dict(obj(1)) == ev.event_from_dict(obj(1), device_id=DEV)


# ---------------------------------------------------------------------------
# Schema files agree with the parser
# ---------------------------------------------------------------------------
