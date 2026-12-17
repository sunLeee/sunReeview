"""Builders shared by the fold and undo spec tests (contract 6, 7).

Events are built directly as dataclasses. The fold does not validate lines (that is
the job of ``sunreeview.events``), so tests may use small ``ts`` values as in 7.4.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from typing import Any

from hypothesis import strategies as st

from sunreeview import events as ev
from sunreeview.store import fold as fo

DEV_A = "d-aaaaaaaaaaaa"
DEV_B = "d-bbbbbbbbbbbb"
DEV_C = "d-cccccccccccc"
DEV_I = "i-aaaaaaaaaaaa"

NOTE = "e4ajq7ngxz5k2mrw"
NOTE2 = "f4ajq7ngxz5k2mrw"
CARD = NOTE + "-t9f3a1c07"
SIB = NOTE + "-t5d0e77b2"
CARD2 = NOTE2 + "-t9f3a1c07"
DECK = "m5xk2r7tq3ab"
DECK2 = "n5xk2r7tq3ab"
DAY1 = "2026-12-17"
DAY2 = "2026-12-18"

Pair = tuple[str, Any]


def after(**kw: Any) -> ev.After:
    base: dict[str, Any] = {
        "ty": 2,
        "qu": 2,
        "due": DAY2,
        "ivl": 1,
        "fac": 0,
        "left": 0,
        "s": 2.0,
        "d": 3.0,
    }
    base.update(kw)
    return ev.After(**base)


def rev(seq: int, ts: int, **kw: Any) -> ev.Rev:
    base: dict[str, Any] = {
        "seq": seq,
        "ts": ts,
        "card": CARD,
        "rating": 3,
        "rk": 1,
        "ms": 1000,
        "ivl": 1,
        "lastivl": 0,
        "fac": 0,
        "sched": "fsrs6",
        "fq": "review",
        "did": DECK,
        "day": DAY1,
        "off": 540,
        "cv": "a1b2c3d4e5f6",
        "after": after(),
    }
    base.update(kw)
    return ev.Rev(**base)


def ovr(seq: int, ts: int, op: str, tgt: str, val: Any, **kw: Any) -> ev.Ovr:
    return ev.Ovr(seq=seq, ts=ts, op=op, tgt=tgt, val=val, **kw)


def susp(seq: int, ts: int, card: str, on: bool) -> ev.Ovr:
    return ovr(seq, ts, "susp", card, on)


def bury(seq: int, ts: int, card: str, on: bool, day: str = DAY1) -> ev.Ovr:
    return ovr(seq, ts, "bury", card, on, day=day, off=540)


def flag(seq: int, ts: int, card: str, n: int) -> ev.Ovr:
    return ovr(seq, ts, "flag", card, n)


def tag(seq: int, ts: int, note: str, name: str, on: bool) -> ev.Ovr:
    return ovr(seq, ts, "tag", note, ev.TagVal(n=name, on=on))


def extend(seq: int, ts: int, deck: str, new: int, rev_: int, day: str = DAY1) -> ev.Ovr:
    return ovr(seq, ts, "extend", deck, ev.ExtendVal(new=new, rev=rev_), day=day, off=540)


def sched(
    seq: int,
    ts: int,
    card: str,
    why: str = "forget",
    rc: bool = True,
    pe: str | None = None,
    **after_kw: Any,
) -> ev.Ovr:
    new = {"ty": 0, "qu": 0, "due": 1024, "ivl": 0, "s": None, "d": None, "fac": 0, "left": 0}
    new.update(after_kw)
    return ovr(
        seq,
        ts,
        "sched",
        card,
        ev.SchedVal(why=why, rc=rc),
        pe=pe,
        after=after(**new),
    )


def undo(seq: int, ts: int, tgt: int, td: str | None = None, to: int | None = None) -> ev.Undo:
    return ev.Undo(seq=seq, ts=ts, tgt=tgt, td=td, to=to)


def cfg(seq: int, ts: int, key: str, scope: str, val: Any) -> ev.Cfg:
    return ev.Cfg(seq=seq, ts=ts, key=key, scope=scope, val=val)


def pairs(dev: str, events: Iterable[Any]) -> list[Pair]:
    return [(dev, e) for e in events]


def fold_pairs(items: Sequence[Pair], aliases: Any = None) -> fo.State:
    return fo.fold(items, aliases)


def shuffled(items: Sequence[Pair], seed: int) -> list[Pair]:
    out = list(items)
    random.Random(seed).shuffle(out)
    return out


# ---------------------------------------------------------------------------
# Hypothesis strategy: random event sets over three devices (2 normal, 1 import)
# ---------------------------------------------------------------------------

GEN_CARDS = (CARD, SIB, CARD2)
GEN_NOTES = (NOTE, NOTE2)
GEN_DECKS = (DECK, DECK2)
GEN_DAYS = (DAY1, DAY2)


@st.composite
def _after_st(draw: Any) -> ev.After:
    qu = draw(st.sampled_from([0, 1, 2, 3]))
    due: int | str = draw(st.integers(0, 3)) if qu in (0, 1) else draw(st.sampled_from(GEN_DAYS))
    return ev.After(
        ty=draw(st.integers(0, 3)),
        qu=qu,
        due=due,
        ivl=draw(st.integers(0, 5)),
        fac=0,
        left=0,
        s=draw(st.sampled_from([None, 1.5, 2.25])),
        d=draw(st.sampled_from([None, 3.0, 4.5])),
    )


@st.composite
def event_sets(draw: Any, *, with_undo: bool = True, max_len: int = 10) -> list[Pair]:
    """A random event set. Seqs run 1..n per device and ``ts`` ties across devices are common."""
    devs = draw(
        st.lists(st.sampled_from([DEV_A, DEV_B, DEV_I]), min_size=1, max_size=3, unique=True)
    )
    out: list[Pair] = []
    writers: list[str] = []  # ids of sched writers generated so far (for pe)
    for dev in devs:
        is_import = dev.startswith("i-")
        n = draw(st.integers(0, max_len))
        ts = draw(st.integers(1, 4))
        for seq in range(1, n + 1):
            ts += draw(st.integers(1, 2))
            kinds = ["rev", "rev", "susp", "bury", "flag", "tag", "extend", "sched", "cfg"]
            if with_undo and seq > 1:
                kinds += ["undo", "undo"]
                if not is_import:
                    kinds.append("range_undo")
            kind = draw(st.sampled_from(kinds))
            card = draw(st.sampled_from(GEN_CARDS))
            pe = draw(st.sampled_from([None, *writers[-3:]])) if writers else None
            event: Any
            if kind == "rev":
                lk = draw(st.sampled_from([None, None, 1, 2]))
                bs = draw(st.sampled_from([None, (), ("t5d0e77b2",), ("t9f3a1c07",)]))
                if is_import:
                    event = ev.Rev(
                        seq=seq,
                        ts=ts,
                        card=card,
                        rating=draw(st.integers(1, 4)),
                        rk=draw(st.integers(0, 3)),
                        ms=draw(st.integers(0, 50)),
                        ivl=1,
                        lastivl=0,
                        fac=draw(st.sampled_from([0, 2500])),
                        sched="import",
                        after=draw(st.sampled_from([None, draw(_after_st())])),
                    )
                else:
                    event = ev.Rev(
                        seq=seq,
                        ts=ts,
                        card=card,
                        rating=draw(st.integers(1, 4)),
                        rk=draw(st.integers(0, 3)),
                        ms=draw(st.integers(0, 50)),
                        ivl=1,
                        lastivl=0,
                        fac=draw(st.sampled_from([0, 0, 2500])),
                        sched="fsrs6",
                        fq=draw(st.sampled_from(["new", "learn", "day", "review"])),
                        did=draw(st.sampled_from(GEN_DECKS)),
                        day=draw(st.sampled_from(GEN_DAYS)),
                        off=540,
                        cv="a1b2c3d4e5f6",
                        bs=bs,
                        lk=lk,
                        pe=pe,
                        after=draw(_after_st()),
                    )
                if event.after is not None:
                    writers.append(f"{dev}:{seq}")
            elif kind == "susp":
                event = susp(seq, ts, card, draw(st.booleans()))
            elif kind == "bury":
                event = bury(seq, ts, card, draw(st.booleans()), draw(st.sampled_from(GEN_DAYS)))
            elif kind == "flag":
                event = flag(seq, ts, card, draw(st.integers(0, 7)))
            elif kind == "tag":
                event = tag(
                    seq,
                    ts,
                    draw(st.sampled_from(GEN_NOTES)),
                    draw(st.sampled_from(["marked", "leech"])),
                    draw(st.booleans()),
                )
            elif kind == "extend":
                event = extend(
                    seq,
                    ts,
                    draw(st.sampled_from(GEN_DECKS)),
                    draw(st.integers(0, 9)),
                    draw(st.integers(0, 9)),
                    draw(st.sampled_from(GEN_DAYS)),
                )
            elif kind == "sched":
                event = sched(
                    seq,
                    ts,
                    card,
                    why=draw(st.sampled_from(["forget", "setdue", "resched"])),
                    rc=draw(st.booleans()),
                    pe=pe,
                    ivl=draw(st.integers(0, 3)),
                )
                writers.append(f"{dev}:{seq}")
            elif kind == "undo":
                event = undo(seq, ts, draw(st.integers(1, seq - 1)))
            elif kind == "range_undo":
                lo = draw(st.integers(1, 6))
                event = undo(seq, ts, lo, td=DEV_I, to=lo + draw(st.integers(0, 4)))
            elif draw(st.booleans()):
                event = cfg(seq, ts, "rollover", "all", draw(st.sampled_from([None, 3, 4, 5])))
            else:
                event = cfg(seq, ts, "app", "all", draw(st.sampled_from(["0.1.0", "0.2.0"])))
            out.append((dev, event))
    return out
