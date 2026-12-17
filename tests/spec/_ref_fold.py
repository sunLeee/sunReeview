"""A literal transcription of the fold pseudocode of contract 7.3, as an independent reference.

It shares no code with ``sunreeview.store.fold`` (no ``fold``, no ``plan_undos``, no group or
range code): it walks the pseudocode line by line with plain dicts and lists. Only the value
classes (``fo.State`` as a container, ``fo.Bury``, ``fo.Fork``) and the digest writer
``fo.dump_lines`` are borrowed, so that the reference and the cache end in the same text form.

It handles valid inputs only: an ``undo`` with a bad target, an unknown line kind and similar
cases that the real fold reports as diagnostics are outside of what the pseudocode says.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sunreeview import events as ev
from sunreeview.ids import Aliases
from sunreeview.store import fold as fo


def ref_sort_key(dev: str, e: Any) -> tuple[int, bytes, int]:
    return (e.ts, dev.encode("ascii"), e.seq)


def ref_bucket(fq: str) -> str:
    return {"new": "new", "day": "review", "review": "review"}.get(fq, "learn")


def ref_fold(
    pairs: Iterable[tuple[str, Any]], aliases: Aliases
) -> tuple[fo.State, set[tuple[str, int]]]:
    """Return the folded state and the poisoned keys (7.3, steps 1 to 4)."""
    # Step 1: deduplicate.
    E: dict[tuple[str, int], tuple[str, Any]] = {}
    poisoned: set[tuple[str, int]] = set()
    for dev, e in pairs:
        key = (dev, e.seq)
        if key in poisoned:
            continue
        if key in E:
            if ev.canonical_key(E[key][1]) != ev.canonical_key(e):
                poisoned.add(key)
                del E[key]
            continue
        E[key] = (dev, e)

    # Step 2: the cancel set, as a plain list of ranges.
    ranges: list[tuple[str, int, int]] = []
    for (dev, _seq), (_d, e) in E.items():
        if e.k == "undo":
            ranges.append((e.td or dev, e.tgt, e.to or e.tgt))

    def cancelled(dev: str, seq: int) -> bool:
        return any(d == dev and lo <= seq <= hi for d, lo, hi in ranges)

    # Step 3: the effective events.
    eff = [
        (dev, e)
        for (dev, seq), (_d, e) in E.items()
        if e.k == "cfg" or (e.k in ("rev", "ovr") and not cancelled(dev, seq))
    ]
    eff.sort(key=lambda p: ref_sort_key(p[0], p[1]))

    # Step 4: apply in order.
    S = fo.State()
    for dev, e in eff:
        if e.k == "rev":
            c = aliases.resolve_card(e.card)
            n = c.split("-", 1)[0]
            if e.after is not None:
                _note_sched_writer(S, c, dev, e, cancelled)
                S.sched[c] = e.after
            S.hist.setdefault(c, []).append(e)
            # The (*) fields may be missing on an import device: the guards below are the
            # only addition to the pseudocode.
            for s in (e.bs or []) if e.day is not None else []:
                S.bury[aliases.resolve_card(n + "-" + s)] = fo.Bury(day=e.day, src="sched")
            if e.lk:
                S.tag[(n, "leech")] = True
                if e.lk == 2:
                    S.susp[c] = True
            if e.fq is not None and e.did is not None and e.day is not None:
                S.cnt[(e.did, e.day, ref_bucket(e.fq))] = (
                    S.cnt.get((e.did, e.day, ref_bucket(e.fq)), 0) + 1
                )
                S.ms[(e.did, e.day)] = S.ms.get((e.did, e.day), 0) + e.ms
        elif e.k == "ovr":
            _apply_ovr(S, dev, e, aliases, cancelled)
        else:  # cfg
            if e.key == "app":
                S.app[dev] = e.val
            elif e.val is None:
                S.cfg.pop((e.key, e.scope), None)
            else:
                S.cfg[(e.key, e.scope)] = e.val
    return S, poisoned


def _apply_ovr(S: fo.State, dev: str, e: Any, aliases: Aliases, cancelled: Any) -> None:
    if e.op == "tag":
        S.tag[(aliases.resolve_note(e.tgt), e.val.n)] = e.val.on
        return
    if e.op == "extend":
        S.ext[(e.tgt, e.day)] = e.val
        return
    c = aliases.resolve_card(e.tgt)
    if e.op == "susp":
        S.susp[c] = e.val
    elif e.op == "bury":
        if e.val:
            S.bury[c] = fo.Bury(day=e.day, src="user")
        else:
            S.bury.pop(c, None)
    elif e.op == "flag":
        S.flag[c] = e.val
    elif e.op == "sched":
        _note_sched_writer(S, c, dev, e, cancelled)
        S.sched[c] = e.after
        if e.val.rc:
            S.hist[c] = []


def _note_sched_writer(S: fo.State, c: str, dev: str, e: Any, cancelled: Any) -> None:
    prev = S.last_writer.get(c)
    pe_ok = e.pe == prev
    if not pe_ok and e.pe is not None:
        d, s = e.pe.rsplit(":", 1)
        pe_ok = cancelled(d, int(s))
    if prev is not None and not pe_ok:
        S.forks.append(fo.Fork(card=c, event=f"{dev}:{e.seq}", prev=prev))
    S.last_writer[c] = f"{dev}:{e.seq}"
