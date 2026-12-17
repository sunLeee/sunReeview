"""Spec tests for undo and compensating events (contract 6.6, 7.3, T10)."""

from __future__ import annotations

from typing import Any

import pytest
from _fold_helpers import (
    CARD,
    CARD2,
    DAY1,
    DECK,
    DEV_A,
    DEV_B,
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
    pairs,
    rev,
    sched,
    shuffled,
    susp,
    tag,
    undo,
)
from hypothesis import assume, given, settings
from hypothesis import strategies as hst

from sunreeview import events as ev
from sunreeview.store import fold as fo

HYP = settings(derandomize=True, database=None, max_examples=200, deadline=None)

SA = after(due=DAY1, ivl=1, s=1.0)
SB = after(due="2026-12-18", ivl=2, s=2.0)


def dump(state: fo.State) -> list[str]:
    return fo.dump_lines(state, with_forks=True)


# ---------------------------------------------------------------------------
# T10: undo restores counters, bs, lk and sched
# ---------------------------------------------------------------------------


def side_effect_rev(seq: int, ts: int, **kw: Any) -> ev.Rev:
    return rev(seq, ts, fq="new", bs=("t5d0e77b2",), lk=2, after=SB, **kw)


def test_T10_undo_restores_counter_bs_lk_and_sched() -> None:
    base = pairs(DEV_A, [rev(1, 10, fq="review", after=SA)])
    plain = fold_pairs(base)
    items = base + pairs(DEV_A, [side_effect_rev(2, 20, pe=f"{DEV_A}:1"), undo(3, 30, 2)])
    st = fold_pairs(items)
    # The effect of seq 2 is gone: sched, reps, counters, sibling bury, leech tag, suspend.
    assert st.sched[CARD] == SA and fo.reps(st, CARD) == 1
    assert fo.new_studied(st, DECK, DAY1) == 0
    assert SIB not in st.bury and CARD not in st.susp and (NOTE, "leech") not in st.tag
    assert st.ms == plain.ms
    assert fo.digest(st) == fo.digest(plain)  # no restore code: the rest is just refolded
    # Without the undo the effects are all there.
    full = fold_pairs(items[:2])
    assert full.sched[CARD] == SB and fo.new_studied(full, DECK, DAY1) == 1
    assert full.bury[SIB].src == "sched" and full.susp[CARD] and full.tag[(NOTE, "leech")]


def test_T10_consecutive_undos_undo_a_batch() -> None:
    stream = pairs(
        DEV_A,
        [
            rev(1, 10, after=SA),
            side_effect_rev(2, 20),
            flag(3, 30, CARD, 4),
            tag(4, 40, NOTE, "marked", True),
            undo(5, 50, 4),
            undo(6, 51, 3),
            undo(7, 52, 2),
        ],
    )
    st = fold_pairs(stream)
    assert fo.digest(st) == fo.digest(fold_pairs(stream[:1]))
    assert st.double_undos == [] and st.dangling_undos == [] and st.invalid_undos == []
    for seed in range(100):
        assert fo.digest(fold_pairs(shuffled(stream, seed))) == fo.digest(st)


def test_T10_undo_of_each_ovr_op_restores_the_register() -> None:
    cases = [
        susp(2, 20, CARD, True),
        bury(2, 20, CARD, True),
        flag(2, 20, CARD, 5),
        tag(2, 20, NOTE, "marked", True),
        extend(2, 20, DECK, 5, 5),
        sched(2, 20, CARD, rc=True, pe=f"{DEV_A}:1"),
    ]
    for ovr_line in cases:
        base = pairs(DEV_A, [rev(1, 10, after=SA)])
        st = fold_pairs(base + pairs(DEV_A, [ovr_line, undo(3, 30, 2)]))
        assert dump(st) == dump(fold_pairs(base)), ovr_line.op
        assert fo.reps(st, CARD) == 1


def test_T10_undo_of_sched_reset_restores_the_count() -> None:
    items = pairs(
        DEV_A,
        [
            rev(1, 10, after=SA),
            rev(2, 20, after=SB, pe=f"{DEV_A}:1"),
            sched(3, 30, CARD, rc=True, pe=f"{DEV_A}:2"),
        ],
    )
    assert fo.reps(fold_pairs(items), CARD) == 0
    st = fold_pairs([*items, (DEV_A, undo(4, 40, 3))])
    assert fo.reps(st, CARD) == 2 and st.sched[CARD] == SB


def test_T10_second_undo_of_the_same_target_is_a_warning_only() -> None:
    base = pairs(DEV_A, [rev(1, 10, after=SA), rev(2, 20, after=SB)])
    one = fold_pairs([*base, (DEV_A, undo(3, 30, 2))])
    two = fold_pairs([*base, (DEV_A, undo(3, 30, 2)), (DEV_A, undo(4, 40, 2))])
    assert two.double_undos == [f"{DEV_A}:4"]  # the later one is the second
    assert one.double_undos == []
    assert fo.digest(one) == fo.digest(two)
    assert fo.reps(two, CARD) == 1
    # The writer-side validator refuses the second undo (V09), the reader only warns.
    stream = [rev(1, ev.TS_MIN + 1), undo(2, ev.TS_MIN + 2, 1), undo(3, ev.TS_MIN + 3, 1)]
    with pytest.raises(ev.EventError) as err:
        ev.validate_device_stream(stream, DEV_A)
    assert err.value.code == "E_SCHEMA"


# ---------------------------------------------------------------------------
# Boundaries: no target, other device, undo of undo, cfg
# ---------------------------------------------------------------------------


def test_undo_without_target_is_ignored_and_marked_dangling() -> None:
    items = pairs(DEV_A, [rev(1, 10, after=SA), undo(7, 20, 5)])
    st = fold_pairs(items)
    assert st.dangling_undos == [f"{DEV_A}:7"]
    assert st.sched[CARD] == SA and fo.reps(st, CARD) == 1
    assert st.cancelled == {}
    # When the target line arrives later (partial sync) the undo applies; no state is lost.
    later = fold_pairs([*items, (DEV_A, rev(5, 5))])  # the missing line arrives
    assert later.dangling_undos == [] and fo.is_cancelled(later, DEV_A, 5)
    assert fo.reps(later, CARD) == 1


def test_undo_on_empty_log_is_dangling() -> None:
    st = fold_pairs(pairs(DEV_A, [undo(2, 20, 1)]))
    assert st.dangling_undos == [f"{DEV_A}:2"] and st.effective == 0


def test_undo_does_not_reach_another_devices_line() -> None:
    items = [
        (DEV_A, rev(1, 10, after=SA)),
        (DEV_B, rev(1, 20, after=SB)),
        (DEV_B, undo(2, 30, 1)),  # cancels DEV_B:1, never DEV_A:1
    ]
    st = fold_pairs(items)
    assert fo.is_cancelled(st, DEV_B, 1) and not fo.is_cancelled(st, DEV_A, 1)
    assert st.sched[CARD] == SA and fo.reps(st, CARD) == 1


def test_CI18_td_of_a_normal_device_cancels_that_devices_line() -> None:
    items = [
        (DEV_A, rev(1, 10, after=SA)),
        (DEV_B, rev(1, 20, after=SB)),
        (DEV_B, ev.Undo(seq=2, ts=30, tgt=1, td=DEV_A)),  # DEV_B undoes the line DEV_A:1
    ]
    # The parser accepts the line (it is the form a device fork writes, 9.6 step 4).
    ev.parse_line(
        b'{"v":1,"seq":2,"ts":1797471860000,"k":"undo","tgt":1,"td":"%s"}\n' % DEV_A.encode(),
        device_id=DEV_B,
    )
    st = fold_pairs(items)
    assert st.invalid_undos == []
    assert fo.is_cancelled(st, DEV_A, 1) and not fo.is_cancelled(st, DEV_B, 1)
    assert st.sched[CARD] == SB and fo.reps(st, CARD) == 1


def test_undo_of_undo_does_not_exist() -> None:
    items = pairs(
        DEV_A,
        [
            rev(1, 10, after=SA),
            rev(2, 20, after=SB),
            undo(3, 30, 2),
            undo(4, 40, 3),  # redo is not allowed: this line is ignored
        ],
    )
    st = fold_pairs(items)
    assert st.invalid_undos == [f"{DEV_A}:4"]
    assert fo.is_cancelled(st, DEV_A, 2) and not fo.is_cancelled(st, DEV_A, 3)
    assert st.sched[CARD] == SA and fo.reps(st, CARD) == 1
    assert st.double_undos == [] and st.dangling_undos == []


def test_undo_of_cfg_is_ignored() -> None:
    items = pairs(DEV_A, [cfg(1, 10, "rollover", "all", 4), undo(2, 20, 1)])
    st = fold_pairs(items)
    assert st.cfg == {("rollover", "all"): 4}
    assert st.invalid_undos == [f"{DEV_A}:2"] and st.cancelled == {}


def test_undo_pointing_forward_or_at_itself_is_ignored() -> None:
    for tgt in (2, 3):
        items = pairs(DEV_A, [rev(1, 10, after=SA), undo(2, 20, tgt), rev(3, 30, after=SB)])
        st = fold_pairs(items)
        assert st.invalid_undos == [f"{DEV_A}:2"], tgt
        assert fo.reps(st, CARD) == 2 and st.sched[CARD] == SB
    with pytest.raises(ev.EventError):
        ev.parse_line(b'{"v":1,"seq":2,"ts":1797471860000,"k":"undo","tgt":3}\n', device_id=DEV_A)


# ---------------------------------------------------------------------------
# Range undo of an import device (6.6 rule 3)
# ---------------------------------------------------------------------------


def import_rev(seq: int, ts: int, card: str = CARD) -> ev.Rev:
    return ev.Rev(
        seq=seq, ts=ts, card=card, rating=3, rk=1, ms=1, ivl=5, lastivl=3, fac=2500, sched="import"
    )


def test_range_undo_cancels_a_whole_import_from_another_device() -> None:
    imported = pairs(DEV_I, [import_rev(i, i) for i in range(1, 7)])
    live = pairs(DEV_A, [rev(1, 100, after=SA)])
    items = imported + live + pairs(DEV_A, [undo(2, 200, 2, td=DEV_I, to=5)])
    st = fold_pairs(items)
    assert st.cancelled == {DEV_I: ((2, 5),)}
    assert fo.reps(st, CARD) == 1 + 2  # live line, import seq 1 and 6
    # A range that runs past the end still hits its existing lines.
    st = fold_pairs(imported + pairs(DEV_A, [undo(1, 200, 5, td=DEV_I, to=50)]))
    assert fo.reps(st, CARD) == 4 and st.dangling_undos == []
    # A single td without to targets one line.
    st = fold_pairs(imported + pairs(DEV_A, [undo(1, 200, 3, td=DEV_I)]))
    assert fo.reps(st, CARD) == 5
    # A range without any line is dangling.
    st = fold_pairs(imported + pairs(DEV_A, [undo(1, 200, 20, td=DEV_I, to=30)]))
    assert st.dangling_undos == [f"{DEV_A}:1"] and fo.reps(st, CARD) == 6


def test_range_undo_does_not_touch_cfg_or_undo_lines_in_its_range() -> None:
    items = pairs(
        DEV_I,
        [
            import_rev(1, 1),
            cfg(2, 2, "rollover", "all", 4),
            import_rev(3, 3),
            undo(4, 4, 1),  # an import device may undo its own earlier line
        ],
    ) + pairs(DEV_A, [undo(1, 50, 1, td=DEV_I, to=4)])
    st = fold_pairs(items)
    assert st.cfg == {("rollover", "all"): 4}
    assert fo.reps(st, CARD) == 0
    assert st.effective == 1  # only cfg is left


def test_overlapping_ranges_are_a_union_and_the_later_one_is_reported() -> None:
    imported = pairs(DEV_I, [import_rev(i, i) for i in range(1, 11)])
    first = (DEV_A, undo(1, 100, 2, td=DEV_I, to=6))
    second = (DEV_B, undo(1, 101, 5, td=DEV_I, to=9))
    st = fold_pairs([*imported, first, second])
    assert st.cancelled == {DEV_I: ((2, 9),)}
    assert st.double_undos == [f"{DEV_B}:1"]
    assert fo.reps(st, CARD) == 2
    again = fold_pairs([*imported, second, first])
    assert again.double_undos == st.double_undos and dump(again) == dump(st)
    # Adjacent ranges merge but are not a double undo.
    adj = fold_pairs([*imported, (DEV_A, undo(1, 100, 2, td=DEV_I, to=4)), second_adj()])
    assert adj.cancelled == {DEV_I: ((2, 9),)} and adj.double_undos == []


def test_the_double_undo_is_the_one_that_sorts_later_even_when_it_covers_the_lower_range() -> None:
    """6.6 rule 4: the undo that sorts later by (ts, device, seq) is the second one.

    The later-sorting undo (high ``ts``) covers the lower range 3..6; the earlier-sorting one
    covers 5..9. The ranges are visited by their low end, so a rule that reported the undo
    visited second would name the wrong line here.
    """
    imported = pairs(DEV_I, [import_rev(i, i) for i in range(1, 11)])
    late_low = (DEV_B, undo(1, 500, 3, td=DEV_I, to=6))
    early_high = (DEV_A, undo(1, 100, 5, td=DEV_I, to=9))
    for order in ([late_low, early_high], [early_high, late_low]):
        st = fold_pairs([*imported, *order])
        assert st.double_undos == [f"{DEV_B}:1"]
        assert st.cancelled == {DEV_I: ((3, 9),)}
    # Equal ts: the device id breaks the tie, the larger id is the second one.
    tie = fold_pairs(
        [
            *imported,
            (DEV_A, undo(1, 100, 3, td=DEV_I, to=6)),
            (DEV_B, undo(1, 100, 5, td=DEV_I, to=9)),
        ]
    )
    assert tie.double_undos == [f"{DEV_B}:1"]
    swapped = fold_pairs(
        [
            *imported,
            (DEV_B, undo(1, 100, 3, td=DEV_I, to=6)),
            (DEV_A, undo(1, 100, 5, td=DEV_I, to=9)),
        ]
    )
    assert swapped.double_undos == [f"{DEV_B}:1"]


def second_adj() -> tuple[str, Any]:
    return (DEV_B, undo(1, 101, 5, td=DEV_I, to=9))


def test_range_undo_of_unknown_device_is_dangling() -> None:
    st = fold_pairs(pairs(DEV_A, [rev(1, 1), undo(2, 2, 1, td=DEV_I, to=3)]))
    assert st.dangling_undos == [f"{DEV_A}:2"] and fo.reps(st, CARD) == 1


# ---------------------------------------------------------------------------
# Order independence with undo (T07 + T10) and properties
# ---------------------------------------------------------------------------


def test_undo_arrival_order_is_irrelevant_100_permutations() -> None:
    items = [
        (DEV_A, rev(1, 10, after=SA)),
        (DEV_B, rev(1, 10, after=SB)),
        (DEV_A, side_effect_rev(2, 20, pe=f"{DEV_A}:1")),
        (DEV_B, undo(2, 25, 1)),
        (DEV_A, undo(3, 30, 2)),
        (DEV_A, rev(4, 40, card=CARD2, after=SA)),
        (DEV_A, undo(5, 50, 4)),
        (DEV_A, undo(6, 51, 4)),
        (DEV_A, undo(8, 52, 7)),
    ]
    base = fold_pairs(items)
    assert fo.reps(base, CARD) == 1 and base.sched[CARD] == SA
    assert base.dangling_undos == [f"{DEV_A}:8"] and base.double_undos == [f"{DEV_A}:6"]
    for seed in range(120):
        st = fold_pairs(shuffled(items, seed))
        assert dump(st) == dump(base)
        assert (st.dangling_undos, st.double_undos, st.invalid_undos) == (
            base.dangling_undos,
            base.double_undos,
            base.invalid_undos,
        )


def naive_effective(items: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """Reference: remove cancelled lines and all undo lines, by direct enumeration."""
    kind = {(d, e.seq): e.k for d, e in items}
    gone: set[tuple[str, int]] = set()
    for dev, e in items:
        if not isinstance(e, ev.Undo):
            continue
        if e.td is None:
            if e.tgt >= e.seq:
                continue
            if kind.get((dev, e.tgt)) in ("undo", "cfg"):
                continue
            gone.add((dev, e.tgt))
        else:
            hi = e.to if e.to is not None else e.tgt
            if e.to is None and kind.get((e.td, e.tgt)) in ("undo", "cfg"):
                continue
            gone.update((e.td, s) for s in range(e.tgt, hi + 1))
    return [
        (d, e)
        for d, e in items
        if not isinstance(e, ev.Undo) and not (e.k in ("rev", "ovr") and (d, e.seq) in gone)
    ]


@HYP
@given(event_sets())
def test_property_fold_with_undo_equals_fold_of_the_remaining_lines(
    items: list[tuple[str, Any]],
) -> None:
    st = fold_pairs(items)
    ref = fold_pairs(naive_effective(items))
    assert fo.digest(st) == fo.digest(ref)
    assert st.effective == ref.effective


@HYP
@given(event_sets(with_undo=False), hst.data())
def test_property_undo_equals_removing_the_line(
    items: list[tuple[str, Any]], data: hst.DataObject
) -> None:
    cands = [(d, e) for d, e in items if isinstance(e, ev.Rev | ev.Ovr)]
    assume(cands)
    dev, target = data.draw(hst.sampled_from(cands))
    last = max((e for d, e in items if d == dev), key=lambda e: e.seq)
    line = (dev, undo(last.seq + 1, last.ts + 1, target.seq))
    with_undo = fold_pairs([*items, line])
    removed = fold_pairs([x for x in items if x[1] is not target])
    assert fo.digest(with_undo) == fo.digest(removed)
    assert with_undo.dangling_undos == [] and with_undo.invalid_undos == []


@HYP
@given(event_sets(), hst.randoms())
def test_property_undo_set_does_not_depend_on_arrival(
    items: list[tuple[str, Any]], rnd: Any
) -> None:
    perm = list(items)
    rnd.shuffle(perm)
    a, b = fold_pairs(items), fold_pairs(perm)
    assert a.cancelled == b.cancelled
    assert (a.dangling_undos, a.double_undos, a.invalid_undos) == (
        b.dangling_undos,
        b.double_undos,
        b.invalid_undos,
    )
