"""Incremental refold of the cache: only the register groups a new line touches (8.3 rule 5).

A full fold reads every line. This module does the same work for a few lines. The cache keeps

* ``evgroup``: for every stored line the register groups it can write to (``fold.event_groups``),
  the per-card event index of 8.3 rule 5, extended to notes, decks, ``cfg`` and ``app``,
* ``cancel``: the merged cancel ranges of the undo lines (6.6),
* the ``integrity`` rows of ``issues``: the ``(device, seq)`` keys whose lines differ (6.6).

For a batch of new lines ``refold`` finds the dirty groups, loads only the lines of those
groups through ``evgroup``, folds them with ``fold.fold_group`` and replaces the rows the
groups own. A group is dirty when

* a new line touches it,
* a key became poisoned (two different lines with one ``(device, seq)``): the old line
  stopped counting, so every group of both lines is dirty,
* the cancel set changed (an undo arrived, or a line that decides whether an undo has a
  target): every group of a line in a changed range is dirty.

The undo plan is the one global piece. It is recomputed from the undo lines alone (their
number, not the number of lines, bounds the cost) whenever there is a new line and any undo.

Only the standard library is used.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sunreeview.events import DEFAULT_LIMITS, Limits, Undo
from sunreeview.ids import Aliases, event_id, split_event_id
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store.lines import parse_stored_line

__all__ = [
    "RefoldStats",
    "plan_from_cache",
    "refold",
    "sync_cancel",
    "sync_deck",
    "sync_issue_kind",
]

Key = tuple[str, int]
Ranges = Mapping[str, tuple[tuple[int, int], ...]]


@dataclass(frozen=True, slots=True)
class NewLine:
    """A line that was just stored: its place in ``events`` and its parsed form."""

    file_id: int
    line_no: int
    device: str
    event: Any  # Event | UnknownEvent


@dataclass(slots=True)
class RefoldStats:
    """What an incremental refold did."""

    groups_refolded: int = 0
    events_refolded: int = 0
    cards_written: int = 0
    other_rows_written: int = 0
    unknown_skipped: int = 0
    integrity_errors: int = 0
    plan_recomputed: bool = False
    dirty: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Small SQL helpers
# ---------------------------------------------------------------------------


def _q(name: str) -> str:
    return f'"{name}"'


def _replace_rows(
    conn: sqlite3.Connection,
    table: str,
    scope: Mapping[str, Any],
    key_cols: tuple[str, ...],
    val_cols: tuple[str, ...],
    rows: Mapping[tuple[Any, ...], tuple[Any, ...]],
) -> int:
    """Make the rows of ``table`` that match ``scope`` equal to ``rows``. Return rows touched.

    ``rows`` maps the values of ``key_cols`` to the values of ``val_cols``; the ``scope``
    columns are fixed. Only differences are written.
    """
    cols = (*key_cols, *val_cols)
    where = " AND ".join(f"{_q(c)} = ?" for c in scope)
    existing = {
        tuple(r[: len(key_cols)]): tuple(r[len(key_cols) :])
        for r in conn.execute(
            f"SELECT {', '.join(_q(c) for c in cols)} FROM {_q(table)} WHERE {where}",
            tuple(scope.values()),
        )
    }
    touched = 0
    key_where = " AND ".join(f"{_q(c)} = ?" for c in (*scope, *key_cols))
    for key in existing.keys() - rows.keys():
        conn.execute(f"DELETE FROM {_q(table)} WHERE {key_where}", (*scope.values(), *key))
        touched += 1
    all_cols = (*scope, *cols)
    marks = ", ".join("?" for _ in all_cols)
    for key, val in rows.items():
        if existing.get(key) != val:
            conn.execute(
                f"INSERT OR REPLACE INTO {_q(table)} ({', '.join(_q(c) for c in all_cols)})"
                f" VALUES ({marks})",
                (*scope.values(), *key, *val),
            )
            touched += 1
    return touched


def sync_issue_kind(conn: sqlite3.Connection, kind: str, rows: Mapping[str, str]) -> int:
    """Make the ``issues`` rows of one ``kind`` equal to ``rows`` (``ref`` to ``detail``)."""
    return _replace_rows(
        conn, "issues", {"kind": kind}, ("ref",), ("detail",), {(r,): (d,) for r, d in rows.items()}
    )


def sync_cancel(conn: sqlite3.Connection, ranges: Ranges) -> int:
    """Store the merged cancel ranges (``cancel`` table) and return the rows touched."""
    wanted = {(dev, lo): (hi,) for dev, rs in ranges.items() for lo, hi in rs}
    return ca._sync_rows(conn, "cancel", ("device", "lo"), ("hi",), wanted)


def load_cancel(conn: sqlite3.Connection) -> dict[str, tuple[tuple[int, int], ...]]:
    """Read the stored cancel ranges."""
    out: dict[str, list[tuple[int, int]]] = {}
    for dev, lo, hi in conn.execute("SELECT device, lo, hi FROM cancel ORDER BY device, lo"):
        out.setdefault(dev, []).append((lo, hi))
    return {dev: tuple(rs) for dev, rs in out.items()}


def load_poisoned(conn: sqlite3.Connection) -> set[Key]:
    """The keys whose lines differ, from the ``integrity`` rows of ``issues``."""
    return {
        split_event_id(ref)
        for (ref,) in conn.execute("SELECT ref FROM issues WHERE kind = ?", ("integrity",))
    }


def _next_card_id(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT coalesce(max(card_id), 0) + 1 FROM cards").fetchone()[0])


def sync_deck(conn: sqlite3.Connection, deck_cards: Iterable[str]) -> int:
    """Make the deck-only card rows (``has_state`` 0) match the deck. Return rows touched."""
    deck = set(deck_cards)
    existing = dict(conn.execute("SELECT card_key, has_state FROM cards"))
    touched = 0
    for key in sorted(k for k, has_state in existing.items() if not has_state and k not in deck):
        conn.execute("DELETE FROM cards WHERE card_key = ?", (key,))
        touched += 1
    next_id = _next_card_id(conn)
    for key in sorted(deck - existing.keys()):
        conn.execute(
            "INSERT INTO cards (card_id, card_key, has_state, reps, lapses) VALUES (?, ?, 0, 0, 0)",
            (next_id, key),
        )
        next_id += 1
        touched += 1
    return touched


# ---------------------------------------------------------------------------
# The undo plan from the cache
# ---------------------------------------------------------------------------


def plan_from_cache(
    conn: sqlite3.Connection, poisoned: set[Key], limits: Limits = DEFAULT_LIMITS
) -> fo.UndoPlan:
    """Compute the undo plan (step 2) from the stored lines, asking SQL only for what it needs.

    It parses the undo lines and, for each, looks up the line at its target and whether a
    ``rev`` or ``ovr`` exists in its range. The result equals ``fold``'s plan on the same
    lines because both call ``fold.plan_undos``.
    """
    undos: dict[Key, Undo] = {}
    for dev, body in conn.execute("SELECT device, body FROM events WHERE k = 'undo'"):
        e = parse_stored_line(body.encode("utf-8"), dev, limits)
        if isinstance(e, Undo) and (dev, e.seq) not in poisoned:
            undos[(dev, e.seq)] = e

    def kind_at(dev: str, seq: int) -> str | None:
        if (dev, seq) in poisoned:
            return None
        row = conn.execute(
            "SELECT k FROM events WHERE device = ? AND seq = ? LIMIT 1", (dev, seq)
        ).fetchone()
        return None if row is None else str(row[0])

    def has_target(dev: str, lo: int, hi: int) -> bool:
        for (seq,) in conn.execute(
            "SELECT seq FROM events WHERE device = ? AND seq BETWEEN ? AND ?"
            " AND k IN ('rev', 'ovr') ORDER BY seq",
            (dev, lo, hi),
        ):
            if (dev, seq) not in poisoned:
                return True
        return False

    return fo.plan_undos(((d, s, e) for (d, s), e in undos.items()), kind_at, has_target)


def _range_diff(old: Ranges, new: Ranges) -> list[tuple[str, int, int]]:
    """The inclusive seq ranges, per device, that are in exactly one of the two cancel sets."""
    out: list[tuple[str, int, int]] = []
    for dev in sorted(old.keys() | new.keys()):
        points: list[tuple[int, int, int]] = []  # (coordinate, delta, which set)
        for which, table in ((0, old), (1, new)):
            for lo, hi in table.get(dev, ()):
                points.append((lo, 1, which))
                points.append((hi + 1, -1, which))
        points.sort()
        inside = [0, 0]
        start = 0
        i = 0
        while i < len(points):
            coord = points[i][0]
            was = inside[0] != inside[1]
            while i < len(points) and points[i][0] == coord:
                inside[points[i][2]] += points[i][1]
                i += 1
            now = inside[0] != inside[1]
            if now and not was:
                start = coord
            elif was and not now:
                out.append((dev, start, coord - 1))
    return out


# ---------------------------------------------------------------------------
# Refold
# ---------------------------------------------------------------------------


def _groups_of_range(conn: sqlite3.Connection, dev: str, lo: int, hi: int) -> set[str]:
    """The groups of the ``rev``/``ovr`` lines in a seq range, and of the lines whose ``pe``
    names one of them (their fork status depends on whether the parent is cancelled)."""
    groups: set[str] = set()
    parents: set[Key] = set()
    for seq, grp in conn.execute(
        "SELECT e.seq, g.grp FROM events e JOIN evgroup g"
        " ON g.file_id = e.file_id AND g.line_no = e.line_no"
        " WHERE e.device = ? AND e.seq BETWEEN ? AND ? AND e.k IN ('rev', 'ovr')",
        (dev, lo, hi),
    ):
        groups.add(grp)
        parents.add((dev, seq))
    for pdev, pseq in sorted(parents):
        for (grp,) in conn.execute(
            "SELECT g.grp FROM events e JOIN evgroup g"
            " ON g.file_id = e.file_id AND g.line_no = e.line_no WHERE e.pe = ?",
            (event_id(pdev, pseq),),
        ):
            groups.add(grp)
    return groups


def _groups_of_key(conn: sqlite3.Connection, key: Key) -> set[str]:
    return {
        g
        for (g,) in conn.execute(
            "SELECT g.grp FROM events e JOIN evgroup g"
            " ON g.file_id = e.file_id AND g.line_no = e.line_no"
            " WHERE e.device = ? AND e.seq = ?",
            key,
        )
    }


def _update_poison(
    conn: sqlite3.Connection,
    new_lines: list[NewLine],
    poisoned: set[Key],
    limits: Limits,
) -> tuple[set[Key], set[str]]:
    """Find keys that became poisoned. Return them and the groups that a new line makes dirty."""
    per_key: dict[Key, int] = {}
    for line in new_lines:
        key = (line.device, line.event.seq)
        per_key[key] = per_key.get(key, 0) + 1
    newly: set[Key] = set()
    dirty: set[str] = set()
    for key, added in sorted(per_key.items()):
        if key in poisoned:
            continue  # the lines of this key were already out of the fold
        rows = conn.execute("SELECT body FROM events WHERE device = ? AND seq = ?", key).fetchall()
        canons = {
            fo.canon(parse_stored_line(body.encode("utf-8"), key[0], limits)) for (body,) in rows
        }
        if len(canons) > 1:
            newly.add(key)
            dirty |= _groups_of_key(conn, key)  # the older line stops counting
        elif len(rows) == added:
            dirty |= _groups_of_key(conn, key)  # nothing was there before: a real new line
        # else: an exact duplicate of a line that was already folded: no change
    return newly, dirty


def refold(
    conn: sqlite3.Connection,
    new_lines: list[NewLine],
    *,
    aliases: Aliases,
    deck_cards: Iterable[str],
    limits: Limits = DEFAULT_LIMITS,
    force_plan: bool = False,
) -> RefoldStats:
    """Refold only what ``new_lines`` (already stored in ``events`` and ``evgroup``) changed.

    Writes the register rows, the cancel ranges and the ``integrity``, ``dangling_undo``,
    ``double_undo``, ``invalid_undo`` and ``unknown_skipped`` issues. The caller owns the
    transaction and writes the ``bad_line`` issues, the meta rows and the digest.
    """
    stats = RefoldStats()
    deck_set = set(deck_cards)
    poisoned = load_poisoned(conn)

    newly, dirty = _update_poison(conn, new_lines, poisoned, limits)
    poisoned |= newly

    # The undo plan: recomputed when something it depends on may have changed.
    has_undo = conn.execute("SELECT 1 FROM events WHERE k = 'undo' LIMIT 1").fetchone() is not None
    cancel_old = load_cancel(conn)
    cancel = cancel_old
    if new_lines and (has_undo or cancel_old or newly) or force_plan:
        plan = plan_from_cache(conn, poisoned, limits)
        stats.plan_recomputed = True
        cancel = plan.ranges
        for dev, lo, hi in _range_diff(cancel_old, cancel):
            dirty |= _groups_of_range(conn, dev, lo, hi)
        sync_cancel(conn, cancel)
        sync_issue_kind(conn, "invalid_undo", dict.fromkeys(plan.invalid, "invalid_undo"))
        sync_issue_kind(conn, "dangling_undo", dict.fromkeys(plan.dangling, "dangling_undo"))
        sync_issue_kind(conn, "double_undo", dict.fromkeys(plan.doubles, "double_undo"))
    sync_issue_kind(
        conn,
        "integrity",
        {event_id(d, s): "integrity" for d, s in sorted(poisoned)},
    )

    dirty.discard(fo.GROUP_UNKNOWN)
    next_id = _next_card_id(conn)
    for grp in sorted(dirty):
        events = _load_group(conn, grp, limits)
        stats.events_refolded += len(events)
        state = fo.fold_group(events, aliases, cancel, poisoned)
        written, next_id, other = _write_group(conn, grp, state, deck_set, next_id)
        stats.cards_written += written
        stats.other_rows_written += other
    stats.groups_refolded = len(dirty)
    stats.dirty = sorted(dirty)

    # Lines this version skips: one per distinct key that is not poisoned.
    keys = {
        (dev, seq)
        for dev, seq in conn.execute(
            "SELECT e.device, e.seq FROM evgroup g JOIN events e"
            " ON e.file_id = g.file_id AND e.line_no = g.line_no WHERE g.grp = ?",
            (fo.GROUP_UNKNOWN,),
        )
    } - poisoned
    stats.unknown_skipped = len(keys)
    sync_issue_kind(conn, "unknown_skipped", {"count": str(len(keys))} if keys else {})
    stats.integrity_errors = len(poisoned)
    return stats


def _load_group(conn: sqlite3.Connection, grp: str, limits: Limits) -> list[tuple[str, Any]]:
    return [
        (dev, parse_stored_line(body.encode("utf-8"), dev, limits))
        for dev, body in conn.execute(
            "SELECT e.device, e.body FROM evgroup g JOIN events e"
            " ON e.file_id = g.file_id AND e.line_no = g.line_no WHERE g.grp = ?",
            (grp,),
        )
    ]


def _write_group(
    conn: sqlite3.Connection, grp: str, state: fo.State, deck_set: set[str], next_id: int
) -> tuple[int, int, int]:
    """Replace the rows a group owns. Return ``(cards written, next card id, other rows)``."""
    kind, *parts = grp.split(fo.GROUP_SEP)
    if kind == "c":
        return _write_card(conn, parts[0], state, deck_set, next_id)
    other = 0
    if kind == "n":
        note = parts[0]
        other = _replace_rows(
            conn,
            "tags",
            {"note": note},
            ("name",),
            ("on",),
            {(n,): (int(v),) for (nt, n), v in state.tag.items() if nt == note},
        )
    elif kind == "x":
        deck, day = parts
        ext = state.ext.get((deck, day))
        other = _replace_rows(
            conn,
            "ext",
            {"deck": deck, "day": day},
            (),
            ("new", "rev"),
            {} if ext is None else {(): (ext.new, ext.rev)},
        )
    elif kind == "s":
        deck, day = parts
        other = _replace_rows(
            conn,
            "deck_day",
            {"deck": deck, "day": day},
            ("bucket",),
            ("n",),
            {(b,): (n,) for (d, dy, b), n in state.cnt.items() if (d, dy) == (deck, day)},
        )
        ms = state.ms.get((deck, day))
        other += _replace_rows(
            conn,
            "deck_ms",
            {"deck": deck, "day": day},
            (),
            ("ms",),
            {} if ms is None else {(): (ms,)},
        )
    elif kind == "g":
        key, scope = parts
        val = state.cfg.get((key, scope))
        other = _replace_rows(
            conn,
            "cfg",
            {"key": key, "scope": scope},
            (),
            ("val",),
            {} if (key, scope) not in state.cfg else {(): (ca._json(val),)},
        )
    elif kind == "a":
        dev = parts[0]
        other = _replace_rows(
            conn,
            "app",
            {"device": dev},
            (),
            ("val",),
            {} if dev not in state.app else {(): (state.app[dev],)},
        )
    else:  # pragma: no cover - the groups are made by fold.event_groups
        raise ValueError(f"unknown group {grp!r}")
    return 0, next_id, other


def _write_card(
    conn: sqlite3.Connection, card: str, state: fo.State, deck_set: set[str], next_id: int
) -> tuple[int, int, int]:
    row: tuple[Any, ...] | None
    if card in ca.state_cards(state):
        row = ca._card_row(state, card)
    elif card in deck_set:
        row = (0, None, None, None, None, None, 0, 0)
    else:
        row = None
    old = conn.execute(
        "SELECT card_id, has_state, sched, susp, bury_day, bury_src, flag, reps, lapses"
        " FROM cards WHERE card_key = ?",
        (card,),
    ).fetchone()
    written = 0
    if row is None:
        if old is not None:
            conn.execute("DELETE FROM cards WHERE card_key = ?", (card,))
            written = 1
    elif old is None or tuple(old[1:]) != row:
        if old is None:
            card_id = next_id
            next_id += 1
        else:
            card_id = old[0]
        conn.execute(
            "INSERT OR REPLACE INTO cards (card_id, card_key, has_state, sched, susp, bury_day,"
            " bury_src, flag, reps, lapses) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (card_id, card, *row),
        )
        written = 1
    forks = {(f.event,): (f.card, f.prev) for f in state.forks if f.card == card}
    other = _replace_rows(
        conn, "forks", {"card": card}, ("event",), ("prev",), {k: (v[1],) for k, v in forks.items()}
    )
    return written, next_id, other
