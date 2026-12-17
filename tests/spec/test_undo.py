"""Spec tests for undo and compensating events (contract 6.6, 7.3, T10)."""

from __future__ import annotations

from typing import Any

import pytest
from _fold_helpers import (
    CARD,
    DAY1,
    DECK,
    DEV_A,
    DEV_I,
    NOTE,
    SIB,
    after,
    bury,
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
from hypothesis import given, settings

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


# ---------------------------------------------------------------------------
# Order independence with undo (T07 + T10) and properties
# ---------------------------------------------------------------------------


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
