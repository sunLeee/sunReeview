"""Spec tests for the fold (contract 7, 8.5) with the test numbers of section 17.

The example of 6.8 is folded and checked line by line. The device id of the
contract example contains a 9, outside the id alphabet, so ``d-k3q7x2m6a4tb`` is used
(the same deviation as in test_events.py).
"""

from __future__ import annotations

import json
import random
from typing import Any

import pytest
from _fold_helpers import (
    CARD,
    CARD2,
    DAY1,
    DAY2,
    DECK,
    DECK2,
    DEV_A,
    DEV_B,
    DEV_C,
    DEV_I,
    NOTE,
    SIB,
    after,
    bury,
    cfg,
    event_sets,
    extend,
    flag,
    fold_pairs,
    ovr,
    pairs,
    rev,
    sched,
    shuffled,
    susp,
    tag,
    undo,
)
from _ref_fold import ref_fold
from hypothesis import given, settings
from hypothesis import strategies as hst

from sunreeview import events as ev
from sunreeview.ids import Aliases
from sunreeview.store import fold as fo
from sunreeview.store.lines import parse_stored_line

HYP = settings(derandomize=True, database=None, max_examples=200, deadline=None)

DEV = "d-k3q7x2m6a4tb"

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


def example_pairs(drop: tuple[int, ...] = ()) -> list[tuple[str, Any]]:
    out = []
    for line in EXAMPLE.encode("utf-8").split(b"\n")[:-1]:
        e = ev.parse_line(line, device_id=DEV)
        if e.seq not in drop:
            out.append((DEV, e))
    return out


def dump(state: fo.State) -> list[str]:
    return fo.dump_lines(state, with_forks=True)


def diag(state: fo.State) -> tuple[Any, ...]:
    return (
        state.integrity_errors,
        state.dangling_undos,
        state.double_undos,
        state.invalid_undos,
        state.unknown_skipped,
        state.effective,
        state.sched_writes,
    )


# ---------------------------------------------------------------------------
# Example of 6.8
# ---------------------------------------------------------------------------


def test_example_6_8_folds_as_documented() -> None:
    st = fold_pairs(example_pairs())
    # seq 5 (tag marked) is undone by seq 6.
    assert (NOTE, "marked") not in st.tag
    assert fo.is_cancelled(st, DEV, 5) and not fo.is_cancelled(st, DEV, 6)
    # seq 9 wrote the leech tag (lk 1).
    assert st.tag == {(NOTE, "leech"): True}
    # seq 10 forgot the card: new state, and rc=true restarts the counting.
    assert (st.sched[CARD].ty, st.sched[CARD].qu, st.sched[CARD].due) == (0, 0, 1024)
    assert fo.reps(st, CARD) == 0 and fo.lapses(st, CARD) == 0
    # seq 3 buried the sibling (sched), seq 7 overwrote it with a user bury, seq 11 suspends it.
    assert st.bury[SIB] == fo.Bury(day=DAY1, src="user")
    assert st.susp[SIB] is True
    assert fo.effective_queue(st, SIB, DAY1) == "suspended"
    assert fo.effective_queue(st, CARD, DAY1) == 0
    # Counters: seq 3 new, seq 4 learn (ms only in the new/review sums), seq 9 review on day 2.
    assert fo.new_studied(st, DECK, DAY1) == 1
    assert fo.review_studied(st, DECK, DAY1) == 0
    assert fo.review_studied(st, DECK, DAY2) == 1
    assert st.ms == {(DECK, DAY1): 8421 + 5100, (DECK, DAY2): 12090}
    assert fo.limit_extension(st, DECK, DAY1) == ev.ExtendVal(new=5, rev=0)
    assert fo.limit_extension(st, DECK, DAY2) == ev.ExtendVal(new=0, rev=0)
    assert st.cfg == {("rollover", "all"): 4}
    assert st.app == {DEV: "0.1.0"}
    # Every pe points at the previous sched writer of the same device: no fork.
    assert st.forks == [] and st.sched_writes == 4
    assert st.dangling_undos == [] and st.double_undos == [] and st.invalid_undos == []


def test_example_6_8_without_forget_counts_reps_and_lapses() -> None:
    st = fold_pairs(example_pairs(drop=(10,)))
    assert fo.reps(st, CARD) == 3
    assert fo.lapses(st, CARD) == 1  # seq 9: fq review and rating Again
    assert (st.sched[CARD].ty, st.sched[CARD].qu) == (3, 1)
    assert fo.effective_queue(st, CARD, DAY1) == 1


def test_example_6_8_without_undo_keeps_marked() -> None:
    st = fold_pairs(example_pairs(drop=(6,)))
    assert st.tag[(NOTE, "marked")] is True


# ---------------------------------------------------------------------------
# 7.4 example and arrival order (T07, T08, T09)
# ---------------------------------------------------------------------------

SA = after(due=DAY1, ivl=1, s=1.0)
SB = after(due=DAY2, ivl=2, s=2.0)


def seven_four(with_undo: bool) -> list[tuple[str, Any]]:
    items = [
        (DEV_A, rev(8, 1000, rating=3, after=SA)),
        (DEV_B, rev(3, 1000, rating=1, after=SB)),
    ]
    if with_undo:
        items.append((DEV_B, undo(4, 1400, 3)))
    return items


def test_T07_two_devices_same_card_without_undo() -> None:
    st = fold_pairs(seven_four(False))
    assert st.sched[CARD] == SB  # A8, B3: tie on ts, device id order, B is last
    assert fo.reps(st, CARD) == 2
    # B3 does not know A8: a fork is recorded, the state is not changed by it.
    assert [(f.card, f.event, f.prev) for f in st.forks] == [(CARD, f"{DEV_B}:3", f"{DEV_A}:8")]


def test_T07_two_devices_same_card_with_undo() -> None:
    st = fold_pairs(seven_four(True))
    assert st.sched[CARD] == SA
    assert fo.reps(st, CARD) == 1
    assert st.forks == []


def test_T07_arrival_order_does_not_change_digest_100_permutations() -> None:
    base = seven_four(True) + [
        (DEV_A, rev(9, 1500, card=CARD2, fq="new", after=SA, lk=2, bs=("t5d0e77b2",))),
        (DEV_B, bury(5, 1600, CARD2, True)),
        (DEV_B, extend(6, 1700, DECK, 3, 1)),
        (DEV_A, cfg(10, 1800, "rollover", "all", 4)),
        (DEV_B, cfg(7, 1801, "rollover", "all", 5)),
        (DEV_B, tag(8, 1900, NOTE, "marked", True)),
        (DEV_B, undo(9, 2000, 8)),
        (DEV_A, rev(11, 2100, after=SB, pe=f"{DEV_A}:8")),
        (DEV_B, sched(10, 2200, CARD, why="resched", rc=False, pe=f"{DEV_B}:3")),
    ]
    want = fo.digest(fold_pairs(base))
    want_dump = dump(fold_pairs(base))
    want_diag = diag(fold_pairs(base))
    seen = set()
    for seed in range(120):
        items = shuffled(base, seed)
        seen.add(tuple(map(id, (x[1] for x in items))))
        st = fold_pairs(items)
        assert fo.digest(st) == want
        assert dump(st) == want_dump
        assert diag(st) == want_diag
    assert len(seen) >= 100  # the permutations are really different


def test_T07_duplicate_lines_count_once() -> None:
    base = seven_four(True)
    twice = base + base
    st = fold_pairs(twice)
    assert fo.digest(st) == fo.digest(fold_pairs(base))
    assert fo.reps(st, CARD) == 1


def test_T07_input_may_be_split_over_part_files() -> None:
    # T12: part files are just another way to cut the same device stream.
    items = pairs(DEV_A, [rev(i, 1000 + i, after=after(ivl=i)) for i in range(1, 9)])
    parts = {DEV_A: [e for _, e in items[:3]]}
    first = fo.fold_streams(parts)
    both = fo.fold_streams({DEV_A: [e for _, e in items[3:]] + [e for _, e in items[:3]]})
    assert fo.digest(both) == fo.digest(fold_pairs(items))
    assert fo.reps(first, CARD) == 3 and fo.reps(both, CARD) == 8


def test_T08_ts_tie_is_broken_by_device_id_ascii_order() -> None:
    low, high = "d-222222222222", "d-aaaaaaaaaaaa"  # '2' (0x32) sorts before 'a' (0x61)
    a, b = after(ivl=11), after(ivl=22)
    order = [(low, rev(1, 5, after=a)), (high, rev(1, 5, after=b))]
    for items in (order, order[::-1]):
        assert fold_pairs(items).sched[CARD] == b
    # A larger seq on the same device with the same ts cannot happen; ts is strictly increasing.
    same = [(DEV_A, rev(1, 5, after=a)), (DEV_A, rev(2, 5, after=b))]
    assert fold_pairs(same).sched[CARD] == b


def test_T09_slow_clock_device_sequential_use_wins() -> None:
    hour = 3_600_000
    ts_a = 1_797_471_000_000
    ts_b = ev.next_ts(now_ms=ts_a - hour, prev_ts=None, max_cached_ts=ts_a)
    assert ts_b == ts_a + 1
    a, b = after(ivl=1), after(ivl=2)
    items = [(DEV_A, rev(1, ts_a, after=a)), (DEV_B, rev(1, ts_b, after=b))]
    for seed in range(10):
        assert fold_pairs(shuffled(items, seed)).sched[CARD] == b


# ---------------------------------------------------------------------------
# Integrity (T14), unknown events
# ---------------------------------------------------------------------------


def test_T14_same_key_different_content_excludes_both() -> None:
    one = (DEV_A, rev(3, 1000, rating=3))
    other = (DEV_A, rev(3, 1000, rating=1))
    keep = (DEV_A, rev(4, 1100, after=SB))
    base = [one, other, one, keep]
    want = None
    for seed in range(30):
        st = fold_pairs(shuffled(base, seed))
        assert st.integrity_errors == [f"{DEV_A}:3"]
        assert fo.reps(st, CARD) == 1 and st.sched[CARD] == SB
        got = fo.digest(st)
        assert want is None or got == want
        want = got


def test_T14_poisoned_undo_does_not_cancel() -> None:
    items = [
        (DEV_A, rev(1, 10)),
        (DEV_A, undo(2, 20, 1)),
        (DEV_A, undo(2, 21, 1)),  # same key, other ts: both undo lines are excluded
    ]
    st = fold_pairs(items)
    assert st.integrity_errors == [f"{DEV_A}:2"]
    assert fo.reps(st, CARD) == 1


def test_unknown_events_are_skipped_and_counted() -> None:
    unknown = ev.UnknownEvent(v=1, seq=2, ts=11, k="ovr", what="op:future")
    st = fold_pairs([(DEV_A, rev(1, 10)), (DEV_A, unknown), (DEV_A, unknown)])
    assert st.unknown_skipped == 1 and st.effective == 1
    # An undo of a line this version does not know is not dangling.
    st = fold_pairs([(DEV_A, rev(1, 10)), (DEV_A, unknown), (DEV_A, undo(3, 12, 2))])
    assert st.dangling_undos == [] and st.invalid_undos == []


def unknown_line(seq: int, ts: int, op: str = "future", val: Any = 1, k: str = "ovr") -> bytes:
    """The text of an unknown ``ovr`` op or ``cfg`` key line, as a newer writer would write it."""
    if k == "cfg":
        body = f'"k":"cfg","key":"{op}","scope":"all","val":{val}'
    else:
        body = f'"k":"ovr","op":"{op}","tgt":"{CARD}","val":{val}'
    return f'{{"v":1,"seq":{seq},"ts":{ts},{body}}}'.encode()


def parsed_unknown(raw: bytes, dev: str = DEV_A) -> ev.UnknownEvent:
    e = parse_stored_line(raw, dev)
    assert isinstance(e, ev.UnknownEvent)
    return e


def test_CI38_unknown_lines_with_the_same_key_and_other_val_are_an_integrity_error() -> None:
    # Same seq, ts and op name: only val differs, so the old repr-based compare missed it.
    for k in ("ovr", "cfg"):
        one = parsed_unknown(unknown_line(2, 11, val=1, k=k))
        other = parsed_unknown(unknown_line(2, 11, val=2, k=k))
        assert (one.v, one.seq, one.ts, one.k, one.what) == (
            other.v,
            other.seq,
            other.ts,
            other.k,
            other.what,
        )
        assert fo.canon(one) != fo.canon(other)
        for items in (
            [(DEV_A, rev(1, 10)), (DEV_A, one), (DEV_A, other)],
            [(DEV_A, other), (DEV_A, rev(1, 10)), (DEV_A, one)],
        ):
            st = fold_pairs(items)
            assert st.integrity_errors == [f"{DEV_A}:2"], k
            assert st.unknown_skipped == 0 and st.effective == 1
        # Equal lines are one line, not an error.
        same = parsed_unknown(unknown_line(2, 11, val=1, k=k))
        st = fold_pairs([(DEV_A, one), (DEV_A, same)])
        assert st.integrity_errors == [] and st.unknown_skipped == 1


def test_CI38_unknown_line_compare_ignores_key_order_and_float_noise() -> None:
    a = parsed_unknown(
        b'{"v":1,"seq":2,"ts":11,"k":"ovr","op":"future","tgt":"x","val":{"a":1,"b":[0.5]}}'
    )
    b = parsed_unknown(
        b'{"val":{"b":[0.5],"a":1},"tgt":"x","op":"future","k":"ovr","ts":11,"seq":2,"v":1}'
    )
    assert fo.canon(a) == fo.canon(b) and a.line == b.line
    st = fold_pairs([(DEV_A, a), (DEV_A, b)])
    assert st.integrity_errors == [] and st.unknown_skipped == 1


def test_CI38_unknown_kind_lines_carry_the_whole_line_too() -> None:
    one = parsed_unknown(b'{"v":1,"seq":2,"ts":11,"k":"future","x":1}')
    other = parsed_unknown(b'{"v":1,"seq":2,"ts":11,"k":"future","x":2}')
    assert one.line != b"" and fo.canon(one) != fo.canon(other)
    assert fold_pairs([(DEV_A, one), (DEV_A, other)]).integrity_errors == [f"{DEV_A}:2"]


def test_CI38_parse_line_lenient_fills_the_line_bytes() -> None:
    for k in ("ovr", "cfg"):
        raw = unknown_line(5, 99, val='{"z":[1,2],"a":null}', k=k)
        e = ev.parse_line(raw, device_id=DEV_A, strict=False)
        assert isinstance(e, ev.UnknownEvent)
        assert e.line == ev.canonical_object_key(json.loads(raw))
        assert e.line.startswith(b'{"k":"')  # keys are sorted
        assert parse_stored_line(raw, DEV_A) == e


def test_CI38_hand_built_unknown_event_without_line_falls_back_to_repr() -> None:
    a = ev.UnknownEvent(v=1, seq=2, ts=11, k="ovr", what="op:future")
    b = ev.UnknownEvent(v=1, seq=2, ts=11, k="ovr", what="op:other")
    assert a.line == b"" and fo.canon(a) != fo.canon(b)
    assert fold_pairs([(DEV_A, a), (DEV_A, b)]).integrity_errors == [f"{DEV_A}:2"]


def test_CI38_undo_of_an_unknown_ovr_is_not_dangling_but_of_cfg_or_kind_is_invalid() -> None:
    cases = {"ovr": [], "cfg": [f"{DEV_A}:3"]}
    for k, invalid in cases.items():
        unknown = parsed_unknown(unknown_line(2, 11, k=k))
        st = fold_pairs([(DEV_A, rev(1, 10)), (DEV_A, unknown), (DEV_A, undo(3, 12, 2))])
        assert st.dangling_undos == [] and st.invalid_undos == invalid, k
    kind = parsed_unknown(b'{"v":1,"seq":2,"ts":11,"k":"future"}')
    st = fold_pairs([(DEV_A, rev(1, 10)), (DEV_A, kind), (DEV_A, undo(3, 12, 2))])
    assert st.invalid_undos == [f"{DEV_A}:3"] and st.dangling_undos == []
    # An unknown line never changes the digest.
    base = fold_pairs([(DEV_A, rev(1, 10))])
    assert fo.digest(st) == fo.digest(base)


def test_invalid_device_id_is_rejected() -> None:
    with pytest.raises(ValueError):
        fold_pairs([("d-9", rev(1, 10))])


# ---------------------------------------------------------------------------
# Counters, derived values (T20, T21, T22)
# ---------------------------------------------------------------------------


def test_T20_daily_counters_use_buckets_and_deck_tree() -> None:
    child = "o5xk2r7tq3ab"
    items = pairs(
        DEV_A,
        [
            rev(1, 10, fq="new", did=DECK, ms=100),
            rev(2, 20, fq="learn", did=DECK, ms=200),
            rev(3, 30, fq="day", did=child, ms=300),
            rev(4, 40, fq="review", did=DECK, ms=400),
            rev(5, 50, fq="new", did=child, ms=500),
            rev(6, 60, fq="review", did=DECK2, ms=600),
            rev(7, 70, fq="review", did=DECK, ms=700, day=DAY2),
        ],
    )
    st = fold_pairs(items)
    tree = {DECK: [DECK, child], child: [child], DECK2: [DECK2]}
    assert fo.new_studied(st, DECK, DAY1) == 1
    assert fo.new_studied(st, DECK, DAY1, tree.__getitem__) == 2
    assert fo.review_studied(st, DECK, DAY1) == 1
    assert fo.review_studied(st, DECK, DAY1, tree.__getitem__) == 2  # day-learning counts as review
    assert fo.review_studied(st, DECK2, DAY1) == 1
    assert fo.review_studied(st, DECK, DAY2) == 1
    assert fo.new_studied(st, DECK, DAY2) == 0
    assert st.ms[(DECK, DAY1)] == 100 + 200 + 400
    assert st.ms[(child, DAY1)] == 300 + 500


def test_T20_import_device_lines_without_fields_are_counted_in_history_only() -> None:
    old = ev.Rev(
        seq=1, ts=1, card=CARD, rating=3, rk=1, ms=1, ivl=5, lastivl=3, fac=2500, sched="import"
    )
    st = fold_pairs([(DEV_I, old)])
    assert fo.reps(st, CARD) == 1 and st.cnt == {} and CARD not in st.sched


def test_cram_is_not_counted_in_reps_and_lapses() -> None:
    items = pairs(
        DEV_A,
        [
            rev(1, 10, rk=3, fac=0, fq="review", rating=1),  # cram
            rev(2, 20, rk=3, fac=2500, fq="review", rating=1),  # normal review with rk 3
            rev(3, 30, rk=1, fq="day", rating=1),  # day-learning Again: not a lapse
            rev(4, 40, rk=1, fq="review", rating=1),
        ],
    )
    st = fold_pairs(items)
    assert fo.reps(st, CARD) == 3 and fo.lapses(st, CARD) == 2


def test_T21_sibling_bury_expires_next_day_and_bury_false_clears_both() -> None:
    sibling = rev(1, 10, bs=("t5d0e77b2",), card=CARD, day=DAY1)
    st = fold_pairs(pairs(DEV_A, [sibling]))
    assert fo.effective_queue(st, SIB, DAY1) == "buried-sched"
    assert fo.effective_queue(st, SIB, DAY2) == 0  # no expiry event needed
    # The user buries on the same day: the register keeps the last writer.
    st = fold_pairs(pairs(DEV_A, [sibling, bury(2, 20, SIB, True)]))
    assert fo.effective_queue(st, SIB, DAY1) == "buried-user"
    # bury false clears the sibling bury as well.
    st = fold_pairs(pairs(DEV_A, [sibling, bury(2, 20, SIB, False)]))
    assert SIB not in st.bury and fo.effective_queue(st, SIB, DAY1) == 0
    # Suspend wins over bury.
    st = fold_pairs(pairs(DEV_A, [sibling, susp(2, 20, SIB, True)]))
    assert fo.effective_queue(st, SIB, DAY1) == "suspended"
    st = fold_pairs(pairs(DEV_A, [sibling, susp(2, 20, SIB, True), susp(3, 30, SIB, False)]))
    assert fo.effective_queue(st, SIB, DAY1) == "buried-sched"


def test_T21_lk2_suspends_and_tags_leech() -> None:
    st = fold_pairs(pairs(DEV_A, [rev(1, 10, lk=2)]))
    assert st.susp[CARD] is True and st.tag[(NOTE, "leech")] is True
    assert fo.effective_queue(st, CARD, DAY1) == "suspended"


def test_T22_time_zone_change_does_not_change_past_day_counts() -> None:
    items = pairs(
        DEV_A,
        [
            rev(1, 10, fq="new", day=DAY1, off=540),
            rev(2, 20, fq="new", day=DAY1, off=-300),  # the learner moved; day was written then
            rev(3, 30, fq="new", day=DAY2, off=-300),
        ],
    )
    st = fold_pairs(items)
    assert fo.new_studied(st, DECK, DAY1) == 2 and fo.new_studied(st, DECK, DAY2) == 1
    # The digest does not depend on "today"; only effective_queue takes it.
    assert fo.digest(st) == fo.digest(fold_pairs(items))


# ---------------------------------------------------------------------------
# Registers (7.2), cfg, FSRS parameters (7.7), aliases, orphans (7.8)
# ---------------------------------------------------------------------------


def test_registers_last_writer_wins_and_cfg_null_deletes() -> None:
    items = [
        (DEV_A, flag(1, 10, CARD, 3)),
        (DEV_B, flag(1, 20, CARD, 5)),
        (DEV_A, cfg(2, 30, "rollover", "all", 4)),
        (DEV_B, cfg(2, 40, "rollover", "all", None)),
        (DEV_A, cfg(3, 50, "new_limit", f"d:{DECK}", 20)),
        (DEV_A, cfg(4, 51, "app", "all", "0.1.0")),
        (DEV_B, cfg(3, 52, "app", "all", "0.2.0")),
        (DEV_A, extend(5, 60, DECK, 5, 0)),
        (DEV_B, extend(4, 70, DECK, 7, 2)),  # cumulative total: the last writer overwrites
    ]
    st = fold_pairs(items)
    assert st.flag[CARD] == 5
    assert st.cfg == {("new_limit", f"d:{DECK}"): 20}
    assert st.app == {DEV_A: "0.1.0", DEV_B: "0.2.0"}  # app is kept per device
    assert fo.limit_extension(st, DECK, DAY1) == ev.ExtendVal(new=7, rev=2)


def ref_state(items: list[tuple[str, Any]]) -> fo.State:
    """The 7.3 reference fold of ``tests/spec/_ref_fold.py`` (it shares no fold code)."""
    state, _poisoned = ref_fold(items, Aliases.empty())
    return state


def assert_same_as_reference(items: list[tuple[str, Any]]) -> fo.State:
    st = fold_pairs(items)
    ref = ref_state(items)
    assert dump(ref) == dump(st)
    assert fo.digest(ref) == fo.digest(st)
    return st


def test_CI33_cfg_app_null_deletes_only_the_entry_of_the_writing_device() -> None:
    base = [
        (DEV_A, cfg(1, 10, "app", "all", "0.1.0")),
        (DEV_B, cfg(1, 11, "app", "all", "0.2.0")),
    ]
    items = [*base, (DEV_A, cfg(2, 20, "app", "all", None))]
    st = assert_same_as_reference(items)
    assert st.app == {DEV_B: "0.2.0"}
    assert ref_state(items).app == {DEV_B: "0.2.0"}  # not {DEV_A: None, ...}
    # A null before the first value deletes nothing and is overwritten afterwards.
    items = [
        (DEV_A, cfg(1, 5, "app", "all", None)),
        (DEV_A, cfg(2, 10, "app", "all", "0.1.0")),
        base[1],
    ]
    assert assert_same_as_reference(items).app == {DEV_A: "0.1.0", DEV_B: "0.2.0"}
    # A value after the null brings the entry back.
    items = [*base, (DEV_A, cfg(2, 20, "app", "all", None)), (DEV_A, cfg(3, 30, "app", "all", "9"))]
    assert assert_same_as_reference(items).app == {DEV_A: "9", DEV_B: "0.2.0"}


def test_CI33_cfg_app_null_is_reflected_in_the_digest_of_8_4() -> None:
    value = [(DEV_A, cfg(1, 10, "app", "all", "0.1.0")), (DEV_B, cfg(1, 11, "app", "all", "0.2.0"))]
    deleted = [*value, (DEV_A, cfg(2, 20, "app", "all", None))]
    only_b = [value[1]]
    # The deleted entry leaves the app lines and the digest, as if it was never written.
    assert [x for x in dump(fold_pairs(deleted)) if x.startswith('["app"')] == [
        '["app","d-bbbbbbbbbbbb","0.2.0"]'
    ]
    assert fo.digest(fold_pairs(deleted)) == fo.digest(fold_pairs(only_b))
    assert fo.digest(fold_pairs(deleted)) != fo.digest(fold_pairs(value))
    # The reference ends in the same digest (it used to store None, so the digests differed).
    assert fo.digest(ref_state(deleted)) == fo.digest(fold_pairs(deleted))
    assert "null" not in "".join(x for x in dump(ref_state(deleted)) if x.startswith('["app"'))


def test_CI33_other_cfg_keys_with_null_are_deleted_in_the_reference_too() -> None:
    items = [
        (DEV_A, cfg(1, 10, "rollover", "all", 4)),
        (DEV_B, cfg(1, 20, "rollover", "all", None)),
    ]
    assert assert_same_as_reference(items).cfg == {}


def test_CI29_undo_of_a_cfg_line_by_td_on_an_import_device_is_invalid() -> None:
    items = [
        (DEV_I, cfg(1, 10, "rollover", "all", 4)),
        (DEV_I, rev(2, 11, after=SA)),
        (DEV_A, undo(1, 20, 1, td=DEV_I)),  # a single undo of an import cfg line
        (DEV_A, undo(2, 21, 2, td=DEV_I)),  # a single undo of an import rev: valid
    ]
    st = assert_same_as_reference(items)
    assert st.invalid_undos == [f"{DEV_A}:1"] and st.cancelled == {DEV_I: ((2, 2),)}
    assert st.cfg == {("rollover", "all"): 4} and fo.reps(st, CARD) == 0


def test_CI29_undo_with_to_below_tgt_is_invalid_and_does_not_cancel() -> None:
    items = [
        (DEV_I, rev(1, 10, after=SA)),
        (DEV_I, rev(2, 11, after=SB)),
        (DEV_I, rev(3, 12, after=SA)),
        (DEV_A, undo(1, 20, 3, td=DEV_I, to=1)),  # hand built: the parser would refuse it
    ]
    st = assert_same_as_reference(items)
    assert st.invalid_undos == [f"{DEV_A}:1"] and st.cancelled == {}
    assert fo.reps(st, CARD) == 3


def test_CI29_the_reference_ignores_invalid_undos_like_the_fold() -> None:
    # Same device: seq 1 points at seq 2, which is an ovr. The undo is invalid (6.6 rule 3).
    items = [(DEV_A, undo(1, 10, 2)), (DEV_A, susp(2, 20, CARD, True))]
    st = assert_same_as_reference(items)
    assert st.invalid_undos == [f"{DEV_A}:1"] and st.susp == {CARD: True}
    # An undo that points at a cfg line or at an undo line.
    items = [
        (DEV_A, cfg(1, 10, "rollover", "all", 4)),
        (DEV_A, undo(2, 20, 1)),
        (DEV_A, undo(3, 30, 2)),
        (DEV_A, rev(4, 40)),
    ]
    st = assert_same_as_reference(items)
    assert st.invalid_undos == [f"{DEV_A}:2", f"{DEV_A}:3"] and st.cancelled == {}
    # A range with a missing target is dangling, and a range with some lines is not.
    items = [(DEV_I, rev(5, 10)), (DEV_A, undo(1, 20, 1, td=DEV_I, to=4))]
    assert assert_same_as_reference(items).dangling_undos == [f"{DEV_A}:1"]
    items = [(DEV_I, rev(5, 10)), (DEV_A, undo(1, 20, 4, td=DEV_I, to=6))]
    st = assert_same_as_reference(items)
    assert st.dangling_undos == [] and fo.reps(st, CARD) == 0
    # A td may name a normal device of the same learner (CI-18 choice C).
    items = [(DEV_B, rev(1, 10)), (DEV_A, undo(1, 20, 1, td=DEV_B))]
    st = assert_same_as_reference(items)
    assert st.invalid_undos == [] and fo.reps(st, CARD) == 0
    # A td that is not a device id is invalid.
    items = [(DEV_B, rev(1, 10)), (DEV_A, undo(1, 20, 1, td="x-aaaaaaaaaaaa"))]
    st = assert_same_as_reference(items)
    assert st.invalid_undos == [f"{DEV_A}:1"] and fo.reps(st, CARD) == 1


@HYP
@given(event_sets())
def test_CI29_CI33_property_the_reference_and_the_fold_agree_on_the_digest(
    items: list[tuple[str, Any]],
) -> None:
    st = fold_pairs(items)
    ref = ref_state(items)
    assert dump(ref) == dump(st)
    assert fo.digest(ref) == fo.digest(st)


def test_cfg_is_not_cancelled_by_undo() -> None:
    items = [(DEV_A, cfg(1, 10, "rollover", "all", 4)), (DEV_A, undo(2, 20, 1))]
    st = fold_pairs(items)
    assert st.cfg == {("rollover", "all"): 4}
    assert st.invalid_undos == [f"{DEV_A}:2"]


def test_T10_fsrs_params_change_keeps_existing_after() -> None:
    items = [
        (DEV_A, rev(1, 10, after=SA)),
        (DEV_A, cfg(2, 20, "fsrs_params", "all", tuple(float(i) for i in range(21)))),
        (DEV_A, cfg(3, 30, "dr", f"d:{DECK}", 0.9)),
    ]
    st = fold_pairs(items)
    assert st.sched[CARD] == SA
    assert st.cfg[("dr", f"d:{DECK}")] == 0.9


def test_aliases_redirect_cards_notes_and_bury_siblings() -> None:
    old_card = NOTE + "-c2"
    old_note = "old5note5id5xxxx"
    aliases = Aliases(cards={old_card: CARD}, notes={old_note: NOTE})
    items = pairs(
        DEV_A,
        [
            rev(1, 10, card=old_card, bs=("t5d0e77b2",), lk=1),
            rev(2, 20, card=old_note + "-t9f3a1c07", after=SB),
            tag(3, 30, old_note, "marked", True),
        ],
    )
    st = fold_pairs(items, aliases)
    assert set(st.hist) == {CARD}
    assert st.sched[CARD] == SB and fo.reps(st, CARD) == 2
    assert fo.effective_queue(st, SIB, DAY1) == "buried-sched"
    assert st.tag == {(NOTE, "leech"): True, (NOTE, "marked"): True}


def test_T06_move_between_decks_keeps_history() -> None:
    # A note moved to another deck keeps its note_id; history is keyed by card_key only.
    items = pairs(DEV_A, [rev(1, 10, did=DECK), rev(2, 20, did=DECK2, day=DAY2)])
    st = fold_pairs(items)
    assert fo.reps(st, CARD) == 2
    assert st.cnt[(DECK, DAY1, "review")] == 1 and st.cnt[(DECK2, DAY2, "review")] == 1


def test_orphan_cards_keep_registers_and_are_reported() -> None:
    items = pairs(DEV_A, [rev(1, 10), rev(2, 20, card=CARD2), flag(3, 30, SIB, 2)])
    st = fold_pairs(items)
    assert fo.orphan_cards(st, {CARD}) == sorted([CARD2, SIB])
    assert fo.orphan_cards(st, {CARD, CARD2, SIB}) == []
    assert CARD2 in st.sched  # registers stay


# ---------------------------------------------------------------------------
# Concurrent answers (T27, 7.6)
# ---------------------------------------------------------------------------


def test_T27_concurrent_answers_record_forks_and_count_both() -> None:
    items = [
        (DEV_A, rev(1, 10, after=SA)),
        (DEV_A, rev(2, 30, after=after(ivl=3), pe=f"{DEV_A}:1")),
        (DEV_B, rev(1, 20, after=SB)),  # does not know DEV_A:1
    ]
    want = None
    for seed in range(20):
        st = fold_pairs(shuffled(items, seed))
        assert fo.reps(st, CARD) == 3
        assert [(f.card, f.event, f.prev) for f in st.forks] == [
            (CARD, f"{DEV_B}:1", f"{DEV_A}:1"),
            (CARD, f"{DEV_A}:2", f"{DEV_B}:1"),
        ]
        assert st.sched_writes == 3 and fo.fork_rate(st) == pytest.approx(2 / 3)
        assert st.sched[CARD] == after(ivl=3)  # the latest line decides the schedule
        got = dump(st)
        assert want is None or got == want
        want = got


def test_pe_pointing_at_an_undone_event_is_not_a_fork() -> None:
    items = [
        (DEV_A, rev(1, 10, after=SA)),
        (DEV_A, rev(2, 20, after=SB, pe=f"{DEV_A}:1")),
        (DEV_A, undo(3, 25, 2)),
        (DEV_A, rev(4, 30, after=SA, pe=f"{DEV_A}:2")),  # parent was undone: fine
    ]
    st = fold_pairs(items)
    assert st.forks == [] and st.sched_writes == 2
    assert fo.reps(st, CARD) == 2


def test_pe_never_changes_the_state() -> None:
    a = [(DEV_A, rev(1, 10, after=SA, pe=None)), (DEV_A, rev(2, 20, after=SB, pe=None))]
    b = [(DEV_A, rev(1, 10, after=SA, pe=None)), (DEV_A, rev(2, 20, after=SB, pe=f"{DEV_A}:1"))]
    assert len(fold_pairs(a).forks) == 1 and fold_pairs(b).forks == []
    assert fold_pairs(a).sched == fold_pairs(b).sched


def test_overrides_that_set_sched_start_new_count_only_with_rc() -> None:
    items = pairs(
        DEV_A,
        [
            rev(1, 10),
            rev(2, 20),
            sched(3, 30, CARD, why="setdue", rc=False, pe=f"{DEV_A}:2"),
            rev(4, 40, pe=f"{DEV_A}:3"),
        ],
    )
    assert fo.reps(fold_pairs(items), CARD) == 3
    items2 = items[:2] + pairs(DEV_A, [sched(3, 30, CARD, rc=True, pe=f"{DEV_A}:2"), rev(4, 40)])
    assert fo.reps(fold_pairs(items2), CARD) == 1


def test_ovr_other_ops_do_not_touch_sched() -> None:
    items = pairs(DEV_A, [rev(1, 10, after=SA), susp(2, 20, CARD, True), flag(3, 30, CARD, 4)])
    st = fold_pairs(items)
    assert st.sched[CARD] == SA and st.flag[CARD] == 4
    assert ovr(4, 40, "flag", CARD, 0).op == "flag"  # builder sanity


# ---------------------------------------------------------------------------
# Randomized order tests (seed fixed)
# ---------------------------------------------------------------------------


def test_T07_random_event_sets_100_shuffles_same_digest() -> None:
    rng = random.Random(20261217)
    items: list[tuple[str, Any]] = []
    cards = [CARD, SIB, CARD2]
    for dev in (DEV_A, DEV_B, DEV_C):
        ts = rng.randint(1, 5)
        for seq in range(1, 31):
            ts += rng.randint(1, 3)
            roll = rng.random()
            card = rng.choice(cards)
            if roll < 0.55:
                items.append((dev, rev(seq, ts, card=card, after=after(ivl=rng.randint(0, 9)))))
            elif roll < 0.65:
                items.append((dev, susp(seq, ts, card, rng.random() < 0.5)))
            elif roll < 0.75:
                items.append((dev, bury(seq, ts, card, rng.random() < 0.5)))
            elif roll < 0.85:
                items.append((dev, sched(seq, ts, card, rc=rng.random() < 0.5)))
            elif seq > 1:
                items.append((dev, undo(seq, ts, rng.randint(1, seq - 1))))
            else:
                items.append((dev, flag(seq, ts, card, 1)))
    want = fo.digest(fold_pairs(items))
    want_dump = dump(fold_pairs(items))
    for seed in range(150):
        st = fold_pairs(shuffled(items, seed))
        assert fo.digest(st) == want
        assert dump(st) == want_dump


# ---------------------------------------------------------------------------
# Property tests (hypothesis, derandomized)
# ---------------------------------------------------------------------------


@HYP
@given(event_sets(), hst.randoms())
def test_T07_property_any_arrival_order_gives_the_same_state(
    items: list[tuple[str, Any]], rnd: random.Random
) -> None:
    base = fold_pairs(items)
    perm = list(items)
    rnd.shuffle(perm)
    again = fold_pairs(perm)
    assert dump(again) == dump(base)
    assert fo.digest(again) == fo.digest(base)
    assert diag(again) == diag(base)
    assert again.cancelled == base.cancelled
    # Duplicated arrival changes nothing either.
    assert fo.digest(fold_pairs(perm + items)) == fo.digest(base)


@HYP
@given(
    event_sets(),
    hst.lists(hst.booleans(), min_size=0, max_size=60),
    hst.randoms(),
)
def test_T07_property_subsets_and_orders(
    items: list[tuple[str, Any]], mask: list[bool], rnd: random.Random
) -> None:
    subset = [x for i, x in enumerate(items) if i >= len(mask) or mask[i]]
    base = fold_pairs(subset)
    perm = list(subset)
    rnd.shuffle(perm)
    assert dump(fold_pairs(perm)) == dump(base)
    # Counters are counts of effective lines.
    effective = [
        (dev, e)
        for dev, e in subset
        if isinstance(e, ev.Rev) and not fo.is_cancelled(base, dev, e.seq)
    ]
    want_cnt: dict[tuple[str, str, str], int] = {}
    for _dev, e in effective:
        if e.fq is not None and e.did is not None and e.day is not None:
            key = (e.did, e.day, fo.bucket(e.fq))
            want_cnt[key] = want_cnt.get(key, 0) + 1
    if not base.integrity_errors:
        assert base.cnt == want_cnt


@HYP
@given(event_sets(with_undo=False))
def test_property_sched_register_is_the_last_effective_writer(
    items: list[tuple[str, Any]],
) -> None:
    st = fold_pairs(items)
    last: dict[str, Any] = {}
    ordered = sorted(items, key=lambda p: ev.sort_key(p[1], p[0]))
    for _dev, e in ordered:
        if isinstance(e, ev.Rev | ev.Ovr) and e.after is not None:
            card = e.card if isinstance(e, ev.Rev) else e.tgt
            last[card] = e.after
    assert st.sched == last


def test_packed_left_is_read_as_is_and_folds_to_another_state() -> None:
    """Contract 6.4 rule 3a: a left of 1000 or more is accepted but never reduced.

    The reader does not take the remainder of 1000, so 1001 and 1 are different states.
    """
    packed = fold_pairs(pairs(DEV, [rev(1, 1_700_000_000_000, after=after(left=1001))]))
    plain = fold_pairs(pairs(DEV, [rev(1, 1_700_000_000_000, after=after(left=1))]))
    assert packed.sched[CARD].left == 1001
    assert fo.digest(packed) != fo.digest(plain)


def test_CI38_an_unknown_line_with_an_infinite_float_is_skipped_not_rejected() -> None:
    """A value the serializer refuses (1e999 reads as infinity) must not stop the lenient reader."""
    for k in ("ovr", "cfg"):
        raw = unknown_line(5, 1_700_000_000_000, "pin", "[1e999,1]", k)
        e = parsed_unknown(raw)
        assert e.k == k and e.line
        other = parsed_unknown(unknown_line(5, 1_700_000_000_000, "pin", "[1e999,2]", k))
        assert other.line != e.line  # a different line stays a different key
        # Folded: the line is skipped and counted, and the same line twice counts once.
        st = fold_pairs([(DEV_A, e), (DEV_A, parsed_unknown(raw))])
        assert st.unknown_skipped == 1 and not st.integrity_errors
    kind = parse_stored_line(b'{"v":1,"seq":1,"ts":1700000000000,"k":"zzz","x":1e999}', DEV_A)
    assert isinstance(kind, ev.UnknownEvent) and kind.k == "zzz"
