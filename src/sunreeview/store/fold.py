"""The fold: a pure function from a set of events to the learner state (contract 7, 6.6).

The state is a bundle of registers (last writer wins in the total order
``(ts, device id, seq)``) plus sums that are counted from the effective events
(``reps``, ``lapses``, daily counters). The scheduler is never run again here: every
event that changes a schedule carries the full ``after`` object (7.1).

Input is an unordered collection of ``(device_id, event)`` pairs. The device id comes
from the file path, not from the line (6.2). Arrival order, duplicates and file
splitting never change the result (T07, T08, T12). ``undo`` is a set operation: it
removes its target lines from the fold and never takes part in the fold itself (6.6).

Only the standard library and the sibling modules ``events`` and ``ids`` are used.
"""

from __future__ import annotations

import hashlib
import json
from bisect import bisect_right
from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sunreeview.events import (
    After,
    Cfg,
    Event,
    ExtendVal,
    Ovr,
    Rev,
    SchedVal,
    TagVal,
    Undo,
    UnknownEvent,
    canonical_key,
    format_float,
    sort_key,
)
from sunreeview.ids import (
    ANY_DEVICE_ID_RE,
    Aliases,
    IdError,
    card_key_from_bs,
    event_id,
    note_of_card_key,
    split_event_id,
)

EMPTY_EXTENSION = ExtendVal(new=0, rev=0)

BURY_SRC_USER = "user"
BURY_SRC_SCHED = "sched"

_SEQ_INF = 2**63

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bury:
    """A value of the ``bury`` register: valid on ``day`` only (7.5)."""

    day: str
    src: str  # "user" or "sched"


@dataclass(frozen=True, slots=True)
class Fork:
    """A trace of concurrent answers (7.6): ``event`` did not know ``prev`` as its parent."""

    card: str
    event: str
    prev: str


@dataclass(slots=True)
class State:
    """The folded state. Registers and sums are plain dicts keyed as in 7.2 and 7.3."""

    # Registers (7.2).
    sched: dict[str, After] = field(default_factory=dict)
    susp: dict[str, bool] = field(default_factory=dict)
    bury: dict[str, Bury] = field(default_factory=dict)
    flag: dict[str, int] = field(default_factory=dict)
    tag: dict[tuple[str, str], bool] = field(default_factory=dict)
    ext: dict[tuple[str, str], ExtendVal] = field(default_factory=dict)
    cfg: dict[tuple[str, str], Any] = field(default_factory=dict)
    app: dict[str, str] = field(default_factory=dict)

    # Sums counted from the effective events (7.1 rule 4).
    hist: dict[str, list[Rev]] = field(default_factory=dict)
    cnt: dict[tuple[str, str, str], int] = field(default_factory=dict)
    ms: dict[tuple[str, str], int] = field(default_factory=dict)

    # Concurrency trace (7.6).
    last_writer: dict[str, str] = field(default_factory=dict)
    forks: list[Fork] = field(default_factory=list)
    sched_writes: int = 0

    # Undo bookkeeping: merged inclusive seq ranges per target device (6.6).
    cancelled: dict[str, tuple[tuple[int, int], ...]] = field(default_factory=dict)

    # Diagnostics. All lists are sorted, so they do not depend on arrival order.
    effective: int = 0
    integrity_errors: list[str] = field(default_factory=list)
    dangling_undos: list[str] = field(default_factory=list)
    double_undos: list[str] = field(default_factory=list)
    invalid_undos: list[str] = field(default_factory=list)
    unknown_skipped: int = 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def initial_state(card: str, pos: int | None = None) -> After:
    """Return the initial schedule of a card: type 0, queue 0, ``due`` = note position (7.2).

    The fold does not know the deck, so ``pos`` is optional and ``due`` is ``None`` by
    default. The state does not depend on ``card``; the signature follows 7.3.
    """
    return After(ty=0, qu=0, due=pos, ivl=0, fac=0, left=0, s=None, d=None)


def bucket(fq: str) -> str:
    """Map ``fq`` to a bucket: ``new``, ``review`` (for ``day`` and ``review``) or ``learn``."""
    if fq == "new":
        return "new"
    if fq in ("day", "review"):
        return "review"
    return "learn"


def is_cram(h: Rev) -> bool:
    """Cram answers have ``rk`` 3 and ``fac`` 0. They are excluded from metrics (6.3)."""
    return h.rk == 3 and h.fac == 0


def canon(ev: Event | UnknownEvent) -> bytes:
    """Return the key-sorted canonical form of a whole line, used to compare duplicates.

    An ``UnknownEvent`` carries the form of its whole line (``line``), so two unknown lines
    that differ only in ``val`` differ here too (6.1 rule 4, CI-38). An event built by hand
    without ``line`` falls back to ``repr``.
    """
    if isinstance(ev, UnknownEvent):
        return ev.line or repr(ev).encode("utf-8")
    return canonical_key(ev)


def _merge(ranges: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1] + 1:
            if hi > merged[-1][1]:
                merged[-1] = (merged[-1][0], hi)
        else:
            merged.append((lo, hi))
    return tuple(merged)


def is_cancelled(state: State, dev: str, seq: int) -> bool:
    """Return True if an undo covers line ``(dev, seq)``."""
    ranges = state.cancelled.get(dev)
    if not ranges:
        return False
    idx = bisect_right(ranges, (seq, _SEQ_INF)) - 1
    return idx >= 0 and ranges[idx][0] <= seq <= ranges[idx][1]


@dataclass(frozen=True, slots=True)
class _UndoInfo:
    uid: tuple[str, int]  # (device, seq) of the undo line
    skey: tuple[int, bytes, int]
    tdev: str
    lo: int
    hi: int


@dataclass(frozen=True, slots=True)
class UndoPlan:
    """The cancel set and the undo diagnostics of step 2. All lists are sorted event ids."""

    ranges: dict[str, tuple[tuple[int, int], ...]]
    invalid: list[str]
    dangling: list[str]
    doubles: list[str]


def plan_undos(
    undos: Iterable[tuple[str, int, Undo]],
    kind_at: Callable[[str, int], str | None],
    has_target: Callable[[str, int, int], bool],
) -> UndoPlan:
    """Step 2: compute the cancel set and the undo diagnostics. A pure set operation.

    ``undos`` are the deduplicated, unpoisoned undo lines as ``(device, seq, event)``.
    ``kind_at(device, seq)`` gives the ``k`` of the line at that key (``None`` if there is
    none) and ``has_target(device, lo, hi)`` tells whether a ``rev`` or ``ovr`` line with a
    seq in ``lo..hi`` exists on that device. The in-memory fold and the cache (which asks
    SQL for the same two facts) share this one function.
    """
    valid: list[_UndoInfo] = []
    invalid: list[tuple[str, int]] = []
    dangling: list[tuple[str, int]] = []
    for dev, seq, e in undos:
        if e.td is None:
            tdev = dev
            # Without td the target is an earlier line of the same device (6.6 rule 3).
            if e.tgt >= seq or e.to is not None:
                invalid.append((dev, seq))
                continue
        else:
            tdev = e.td
            if ANY_DEVICE_ID_RE.fullmatch(tdev) is None:
                invalid.append((dev, seq))
                continue
        lo = e.tgt
        hi = e.to if e.to is not None else e.tgt
        if hi < lo:
            invalid.append((dev, seq))
            continue
        if e.to is None:
            kind = kind_at(tdev, lo)
            if kind is not None and kind not in ("rev", "ovr"):
                # undo and cfg cannot be cancelled, and there is no redo (6.6 rules 2, 5, 8).
                invalid.append((dev, seq))
                continue
        if not has_target(tdev, lo, hi):
            # No target in the log: the undo is ignored and marked (6.6 rule 7).
            dangling.append((dev, seq))
            continue
        valid.append(_UndoInfo((dev, seq), sort_key(e, dev), tdev, lo, hi))

    # Overlapping ranges on the same target device: the later undo (by sort key) is the
    # "second" one and is reported (6.6 rule 4). The cancel set itself is a union.
    doubles: set[tuple[str, int]] = set()
    by_target: dict[str, list[_UndoInfo]] = {}
    for u in valid:
        by_target.setdefault(u.tdev, []).append(u)
    ranges: dict[str, tuple[tuple[int, int], ...]] = {}
    for tdev, infos in by_target.items():
        infos.sort(key=lambda u: (u.lo, u.hi, u.skey))
        active: list[_UndoInfo] = []
        for u in infos:
            active = [a for a in active if a.hi >= u.lo]
            for a in active:
                doubles.add(a.uid if a.skey > u.skey else u.uid)
            active.append(u)
        ranges[tdev] = _merge((u.lo, u.hi) for u in infos)

    return UndoPlan(
        ranges=ranges,
        invalid=sorted(event_id(d, s) for d, s in invalid),
        dangling=sorted(event_id(d, s) for d, s in dangling),
        doubles=sorted(event_id(d, s) for d, s in doubles),
    )


def _plan_undos(
    E: Mapping[tuple[str, int], Event | UnknownEvent], state: State
) -> dict[str, tuple[tuple[int, int], ...]]:
    """Step 2 on an in-memory event set. Fills the undo diagnostics of ``state``."""
    # Seqs of the lines an undo can reach (rev, ovr) per device, for dangling detection.
    reachable: dict[str, list[int]] = {}
    for (dev, seq), e in E.items():
        if e.k in ("rev", "ovr"):
            reachable.setdefault(dev, []).append(seq)
    for seqs in reachable.values():
        seqs.sort()

    def kind_at(dev: str, seq: int) -> str | None:
        target = E.get((dev, seq))
        return None if target is None else target.k

    def has_target(dev: str, lo: int, hi: int) -> bool:
        seqs = reachable.get(dev, [])
        at = bisect_right(seqs, hi)
        return at > 0 and seqs[at - 1] >= lo

    undos = ((dev, seq, e) for (dev, seq), e in E.items() if isinstance(e, Undo))
    plan = plan_undos(undos, kind_at, has_target)
    state.invalid_undos = plan.invalid
    state.dangling_undos = plan.dangling
    state.double_undos = plan.doubles
    return plan.ranges


# ---------------------------------------------------------------------------
# The fold (7.3)
# ---------------------------------------------------------------------------


def fold(
    events: Iterable[tuple[str, Event | UnknownEvent]], aliases: Aliases | None = None
) -> State:
    """Fold a set of ``(device_id, event)`` pairs into a ``State``.

    ``events`` may be in any order and may contain duplicates (the same canonical line
    twice counts once). Two different lines with the same ``(device, seq)`` are an
    integrity error: both are excluded and reported in ``State.integrity_errors``.
    Events of an unknown ``ovr`` op or ``cfg`` key (``UnknownEvent``) are skipped and
    counted in ``State.unknown_skipped``. The input must already have passed the line
    validation (L0, L1); truncated lines are not part of it.
    """
    aliases = Aliases.empty() if aliases is None else aliases
    state = State()

    # Step 1: deduplicate by (device, seq).
    E: dict[tuple[str, int], Event | UnknownEvent] = {}
    poisoned: set[tuple[str, int]] = set()
    for dev, e in events:
        if ANY_DEVICE_ID_RE.fullmatch(dev) is None:
            raise ValueError(f"invalid device id: {dev!r}")
        key = (dev, e.seq)
        if key in poisoned:
            continue
        old = E.get(key)
        if old is not None:
            if canon(old) != canon(e):
                poisoned.add(key)
                del E[key]
            continue
        E[key] = e
    state.integrity_errors = sorted(event_id(d, s) for d, s in poisoned)

    # Step 2: the cancel set.
    state.cancelled = _plan_undos(E, state)
    _apply_all(state, E, aliases)
    return state


def _apply_all(
    state: State, E: Mapping[tuple[str, int], Event | UnknownEvent], aliases: Aliases
) -> None:
    """Steps 3 and 4: select the effective events, sort them and apply them in order."""

    def cancelled(dev: str, seq: int) -> bool:
        return is_cancelled(state, dev, seq)

    # Step 3: the effective events. Undo lines never enter the fold; cfg is never cancelled.
    eff: list[tuple[str, Event]] = []
    for (dev, seq), e in E.items():
        if isinstance(e, UnknownEvent):
            state.unknown_skipped += 1
        elif isinstance(e, Cfg) or (isinstance(e, Rev | Ovr) and not cancelled(dev, seq)):
            eff.append((dev, e))
    eff.sort(key=lambda p: sort_key(p[1], p[0]))
    state.effective = len(eff)

    # Step 4: apply in order.
    for dev, e in eff:
        if isinstance(e, Rev):
            _apply_rev(state, dev, e, aliases, cancelled)
        elif isinstance(e, Ovr):
            _apply_ovr(state, dev, e, aliases, cancelled)
        elif isinstance(e, Cfg):
            _apply_cfg(state, dev, e)


def fold_group(
    events: Iterable[tuple[str, Event | UnknownEvent]],
    aliases: Aliases,
    cancelled: Mapping[str, tuple[tuple[int, int], ...]],
    poisoned: Container[tuple[str, int]],
) -> State:
    """Fold the events of one register group with a cancel set and poison set given.

    This is the refold of 8.3 rule 5. ``events`` are all lines that touch the group
    (see ``event_groups``), in any order. The undo plan and the integrity check are global,
    so the caller passes their results: ``cancelled`` (merged seq ranges per device) and
    ``poisoned`` (keys whose lines differ and are left out). Registers of other groups that
    these lines also write are incomplete in the result and must be ignored by the caller.
    """
    state = State(cancelled=dict(cancelled))
    E: dict[tuple[str, int], Event | UnknownEvent] = {}
    for dev, e in events:
        key = (dev, e.seq)
        if key in poisoned:
            continue
        old = E.get(key)
        if old is not None and canon(old) != canon(e):
            raise ValueError(f"{dev}:{e.seq} has two different lines but is not marked poisoned")
        E[key] = e
    _apply_all(state, E, aliases)
    return state


# ---------------------------------------------------------------------------
# Register groups (8.3 rule 5)
# ---------------------------------------------------------------------------

GROUP_SEP = "\x1f"
"""Separates the parts of a group id. It never occurs in a card_key, deck id, day or scope."""

GROUP_UNKNOWN = "u"
"""The group of lines this version skips. It has no registers; it only lets the cache count."""


def _gid(kind: str, *parts: str) -> str:
    return GROUP_SEP.join((kind, *parts))


def event_groups(dev: str, e: Event | UnknownEvent, aliases: Aliases) -> tuple[str, ...]:
    """Return the register groups a line can write to, in a stable order.

    The cache keeps this per-line index, so that a new line refolds only the groups it
    touches (8.3 rule 5). A group is a set of registers that depend on exactly the same
    lines:

    * ``c`` + card_key: ``sched``, ``susp``, ``bury``, ``flag``, the history (``reps``,
      ``lapses``) and the fork trace of one card. A ``rev`` with ``bs`` is also in the
      group of every buried sibling.
    * ``n`` + note_id: the tags of a note (``ovr tag`` and the leech tag of ``rev``).
    * ``x`` + deck + day: the limit extension. ``s`` + deck + day: the daily counters.
    * ``g`` + key + scope: one ``cfg`` register. ``a`` + device: the ``app`` register.

    Card keys and notes are resolved through ``aliases`` first, as the fold does. ``undo``
    lines have no group (they act through the cancel set). Lines the fold skips are in the
    group ``u``.
    """
    if isinstance(e, UnknownEvent):
        return (GROUP_UNKNOWN,)
    if isinstance(e, Rev):
        c = aliases.resolve_card(e.card)
        n = note_of_card_key(c)
        out = [_gid("c", c)]
        if e.day is not None:
            for s in e.bs or ():
                out.append(_gid("c", aliases.resolve_card(card_key_from_bs(n, s))))
        if e.lk:
            out.append(_gid("n", n))
        if e.fq is not None and e.did is not None and e.day is not None:
            out.append(_gid("s", e.did, e.day))
        return tuple(dict.fromkeys(out))
    if isinstance(e, Ovr):
        if e.op == "tag":
            return (_gid("n", aliases.resolve_note(e.tgt)),)
        if e.op == "extend":
            return (_gid("x", e.tgt, e.day or ""),)
        return (_gid("c", aliases.resolve_card(e.tgt)),)
    if isinstance(e, Cfg):
        if e.key == "app":
            return (_gid("a", dev),)
        return (_gid("g", e.key, e.scope),)
    return ()  # Undo


def fold_streams(
    streams: Mapping[str, Iterable[Event | UnknownEvent]], aliases: Aliases | None = None
) -> State:
    """Fold per-device event streams (the device id is the key, as in the file path)."""
    return fold(((dev, e) for dev, evs in streams.items() for e in evs), aliases)


def _note_sched_writer(
    state: State,
    c: str,
    dev: str,
    e: Rev | Ovr,
    cancelled: Callable[[str, int], bool],
) -> None:
    """Record a fork when the writer did not know the previous sched write (7.6).

    ``pe`` never changes the state; it only measures concurrent answers.
    """
    prev = state.last_writer.get(c)
    eid = event_id(dev, e.seq)
    state.sched_writes += 1
    if prev is not None:
        pe_ok = e.pe == prev
        if not pe_ok and e.pe is not None:
            try:
                pe_ok = cancelled(*split_event_id(e.pe))
            except IdError:
                pe_ok = False
        if not pe_ok:
            state.forks.append(Fork(card=c, event=eid, prev=prev))
    state.last_writer[c] = eid


def _apply_rev(
    state: State,
    dev: str,
    e: Rev,
    aliases: Aliases,
    cancelled: Callable[[str, int], bool],
) -> None:
    c = aliases.resolve_card(e.card)
    n = note_of_card_key(c)
    if e.after is not None:
        _note_sched_writer(state, c, dev, e, cancelled)
        state.sched[c] = e.after
    state.hist.setdefault(c, []).append(e)  # source of reps and lapses
    if e.day is not None:
        for s in e.bs or ():
            sibling = aliases.resolve_card(card_key_from_bs(n, s))
            state.bury[sibling] = Bury(day=e.day, src=BURY_SRC_SCHED)
    if e.lk:
        state.tag[(n, "leech")] = True
        if e.lk == 2:
            state.susp[c] = True
    if e.fq is not None and e.did is not None and e.day is not None:
        ckey = (e.did, e.day, bucket(e.fq))
        state.cnt[ckey] = state.cnt.get(ckey, 0) + 1
        mkey = (e.did, e.day)
        state.ms[mkey] = state.ms.get(mkey, 0) + e.ms


def _apply_ovr(
    state: State,
    dev: str,
    e: Ovr,
    aliases: Aliases,
    cancelled: Callable[[str, int], bool],
) -> None:
    val = e.val
    if e.op == "tag":
        if not isinstance(val, TagVal):
            raise ValueError("ovr tag needs a TagVal")
        # The note may have moved (4.4); the leech tag of rev uses the resolved note too.
        state.tag[(aliases.resolve_note(e.tgt), val.n)] = val.on
        return
    if e.op == "extend":
        if not isinstance(val, ExtendVal) or e.day is None:
            raise ValueError("ovr extend needs an ExtendVal and day")
        state.ext[(e.tgt, e.day)] = val  # cumulative total: overwrite
        return
    c = aliases.resolve_card(e.tgt)
    if e.op == "susp":
        state.susp[c] = bool(val)
    elif e.op == "bury":
        if val:
            if e.day is None:
                raise ValueError("ovr bury true needs day")
            state.bury[c] = Bury(day=e.day, src=BURY_SRC_USER)
        else:
            state.bury.pop(c, None)  # clears sibling bury too: one register
    elif e.op == "flag":
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError("ovr flag needs an int")
        state.flag[c] = val
    elif e.op == "sched":
        if not isinstance(val, SchedVal) or e.after is None:
            raise ValueError("ovr sched needs a SchedVal and after")
        _note_sched_writer(state, c, dev, e, cancelled)
        state.sched[c] = e.after
        if val.rc:
            state.hist[c] = []  # count again from here


def _apply_cfg(state: State, dev: str, e: Cfg) -> None:
    if e.key == "app":
        if e.val is None:
            state.app.pop(dev, None)
        else:
            state.app[dev] = str(e.val)
    elif e.val is None:
        state.cfg.pop((e.key, e.scope), None)
    else:
        state.cfg[(e.key, e.scope)] = e.val


# ---------------------------------------------------------------------------
# Derived values (7.3). All are computed from the folded state.
# ---------------------------------------------------------------------------


def reps(state: State, c: str) -> int:
    """Number of effective non-cram answers since the last ``rc`` reset."""
    return sum(1 for h in state.hist.get(c, ()) if not is_cram(h))


def lapses(state: State, c: str) -> int:
    """Number of non-cram answers with ``fq`` review and rating Again (7.3, O04)."""
    return sum(
        1 for h in state.hist.get(c, ()) if not is_cram(h) and h.fq == "review" and h.rating == 1
    )


def effective_queue(state: State, c: str, today: str) -> int | str:
    """Return ``"suspended"``, ``"buried-user"``, ``"buried-sched"`` or the queue number.

    ``today`` is a local date ``YYYY-MM-DD`` chosen by the reading device (7.5).
    """
    if state.susp.get(c):
        return "suspended"
    b = state.bury.get(c)
    if b is not None and b.day == today:
        return "buried-" + b.src
    return (state.sched.get(c) or initial_state(c)).qu


def _studied(
    state: State,
    deck: str,
    day: str,
    name: str,
    subtree: Callable[[str], Iterable[str]] | None,
) -> int:
    decks = (deck,) if subtree is None else tuple(subtree(deck))
    return sum(state.cnt.get((d, day, name), 0) for d in decks)


def new_studied(
    state: State, deck: str, day: str, subtree: Callable[[str], Iterable[str]] | None = None
) -> int:
    """New cards answered on ``day`` in ``deck`` and its descendants (``subtree``, 7.5)."""
    return _studied(state, deck, day, "new", subtree)


def review_studied(
    state: State, deck: str, day: str, subtree: Callable[[str], Iterable[str]] | None = None
) -> int:
    """Review and day-learning answers on ``day`` in ``deck`` and its descendants."""
    return _studied(state, deck, day, "review", subtree)


def limit_extension(state: State, deck: str, day: str) -> ExtendVal:
    """The cumulative limit extension of ``deck`` on ``day`` (zero when none)."""
    return state.ext.get((deck, day), EMPTY_EXTENSION)


def fork_rate(state: State) -> float:
    """``len(forks)`` divided by the number of sched writes (7.6). 0.0 without writes."""
    return len(state.forks) / state.sched_writes if state.sched_writes else 0.0


def orphan_cards(state: State, deck_cards: Container[str]) -> list[str]:
    """Card keys with registers or history that are not in the deck (7.8).

    Registers stay untouched; only the queue skips these cards. Keys are already
    resolved through ``aliases.json`` by the fold.
    """
    keys: set[str] = set(state.sched) | set(state.susp) | set(state.bury) | set(state.flag)
    keys |= set(state.hist)
    return sorted(k for k in keys if k not in deck_cards)


# ---------------------------------------------------------------------------
# Canonical dump and digest (8.4)
# ---------------------------------------------------------------------------


def _json(value: Any) -> str:
    """Deterministic JSON: sorted keys, no spaces, floats rounded to 6 decimals."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return format_float(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list | tuple):
        return "[" + ",".join(_json(x) for x in value) + "]"
    if isinstance(value, dict):
        items = sorted(value.items())
        return "{" + ",".join(f"{_json(k)}:{_json(v)}" for k, v in items) + "}"
    raise TypeError(f"cannot serialize {type(value).__name__}")


def _after_obj(after: After | None) -> dict[str, Any] | None:
    if after is None:
        return None
    out: dict[str, Any] = {
        "ty": after.ty,
        "qu": after.qu,
        "due": after.due,
        "ivl": after.ivl,
        "fac": after.fac,
        "left": after.left,
        "s": after.s,
        "d": after.d,
    }
    for key in ("dr", "dec", "lrt", "pos", "odue"):
        value = getattr(after, key)
        if value is not None:
            out[key] = value
    return out


def dump_lines(state: State, *, with_forks: bool = False) -> list[str]:
    """The canonical dump of 8.4 as sorted lines.

    Per card ``{sched, susp, bury, flag, reps, lapses}``, per note the tags, then
    ``cfg``, ``app``, ``ext`` and ``deck_day``. The raw ``bury`` register is included;
    values that depend on "today" (effective bury, today's limit) are not. With
    ``with_forks`` the fork list is added for tests (it is not part of the 8.4 digest).
    """
    lines: list[str] = []
    cards: set[str] = set(state.sched) | set(state.susp) | set(state.bury) | set(state.flag)
    cards |= set(state.hist)
    for c in cards:
        b = state.bury.get(c)
        rec = {
            "sched": _after_obj(state.sched.get(c)),
            "susp": state.susp.get(c),
            "bury": None if b is None else {"day": b.day, "src": b.src},
            "flag": state.flag.get(c),
            "reps": reps(state, c),
            "lapses": lapses(state, c),
        }
        lines.append(_json(["card", c, rec]))
    for (note, name), on in state.tag.items():
        lines.append(_json(["tag", note, name, on]))
    for (key, scope), val in state.cfg.items():
        lines.append(_json(["cfg", key, scope, val]))
    for dev, app in state.app.items():
        lines.append(_json(["app", dev, app]))
    for (deck, day), x in state.ext.items():
        lines.append(_json(["ext", deck, day, {"new": x.new, "rev": x.rev}]))
    for (did, day, name), n in state.cnt.items():
        lines.append(_json(["deck_day", did, day, name, n]))
    for (did, day), total in state.ms.items():
        lines.append(_json(["deck_ms", did, day, total]))
    if with_forks:
        for f in state.forks:
            lines.append(_json(["fork", f.card, f.event, f.prev]))
    lines.sort()
    return lines


def digest(state: State) -> str:
    """sha256 (hex) of the canonical dump (8.4). Equal event sets give equal digests."""
    h = hashlib.sha256()
    for line in dump_lines(state):
        h.update(line.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()
