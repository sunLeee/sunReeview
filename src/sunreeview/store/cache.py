"""The disposable SQLite cache of the learner state (contract 8.3, S02 2.6).

The event files are the source of truth. Everything in this database is a pure function
of the event files (and the deck checkout: aliases and the card universe), so the file may
be deleted at any time and rebuilt (decision 4). This module owns

* the DDL (``events``, the per-line group index ``evgroup``, ``cancel``, register tables,
  ``deck_day``, ``cfg``, ``issues`` ...),
* the connection setup with deterministic SQL functions (``create_function(...,
  deterministic=True)``), which SQLite requires for functions used in index expressions,
* ``transact()``, a transaction context manager that nests through savepoints,
* ``write_state()``: writes a folded ``State`` into the tables and only touches rows
  that changed, and gives integer card ids as ``sorted(card_key)`` ranks on a full
  rebuild (8.3 rule 2),
* ``cache_digest()``: the 8.4 digest computed from the *tables*, so a damaged cache is
  detected by comparing it with the digest of a fresh fold,
* ``today_dump()``: the values that depend on "today", kept out of the digest (8.4).

The integer card id is a cache detail. It is never used for sorting, random queue order or
fuzz seeds (8.3 rules 2 and 3); ``card_seed`` gives the seed from ``sha256(card_key + day)``.
Python's ``hash()`` is never used.

Only the standard library is used.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sunreeview.ids import note_of_card_key
from sunreeview.store import fold as fo

__all__ = [
    "SCHEMA_VERSION",
    "STATE_TABLES",
    "WriteStats",
    "cache_digest",
    "card_order",
    "card_seed",
    "connect",
    "digest_lines",
    "get_meta",
    "init_schema",
    "set_meta",
    "state_today_dump",
    "today_dump",
    "transact",
    "wipe",
    "write_state",
]

SCHEMA_VERSION = 2
"""Bump when the DDL changes. A cache with another version is thrown away and rebuilt."""

STATE_TABLES = ("tags", "cfg", "app", "ext", "deck_day", "deck_ms", "forks", "issues", "cancel")

_DDL: tuple[str, ...] = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID",
    # One row per event file. ``size`` and ``prefix_sha256`` describe the consumed prefix:
    # the complete good lines read so far (8.3 rule 4).
    """CREATE TABLE files (
        file_id INTEGER PRIMARY KEY,
        device TEXT NOT NULL,
        name TEXT NOT NULL,
        size INTEGER NOT NULL,
        prefix_sha256 TEXT NOT NULL,
        lines INTEGER NOT NULL,
        UNIQUE (device, name)
    )""",
    # The parsed lines and their sort key.
    """CREATE TABLE events (
        file_id INTEGER NOT NULL REFERENCES files (file_id) ON DELETE CASCADE,
        line_no INTEGER NOT NULL,
        device TEXT NOT NULL,
        seq INTEGER NOT NULL,
        ts INTEGER NOT NULL,
        k TEXT NOT NULL,
        pe TEXT,
        body TEXT NOT NULL,
        PRIMARY KEY (file_id, line_no)
    ) WITHOUT ROWID""",
    "CREATE INDEX events_order ON events (ts, device, seq)",
    "CREATE INDEX events_key ON events (device, seq)",
    "CREATE INDEX events_undo ON events (k) WHERE k = 'undo'",
    # ``pe`` (the parent event of a schedule write) decides if a write is a fork (7.6), and
    # that depends on whether the parent is cancelled: this index finds the dependent lines.
    "CREATE INDEX events_pe ON events (pe) WHERE pe IS NOT NULL",
    # The per-card event index of 8.3 rule 5: the register groups each line can write to
    # (``fold.event_groups``, after alias resolution). A new line refolds only its groups.
    """CREATE TABLE evgroup (
        grp TEXT NOT NULL, file_id INTEGER NOT NULL, line_no INTEGER NOT NULL,
        PRIMARY KEY (grp, file_id, line_no)
    ) WITHOUT ROWID""",
    # Merged inclusive seq ranges cancelled by undo lines (6.6), per target device.
    """CREATE TABLE cancel (
        device TEXT NOT NULL, lo INTEGER NOT NULL, hi INTEGER NOT NULL,
        PRIMARY KEY (device, lo)
    ) WITHOUT ROWID""",
    # Registers per card. ``card_id`` is the integer id (rank in sorted card_keys after a
    # full rebuild). ``has_state`` is 0 for a card that only exists in the deck.
    """CREATE TABLE cards (
        card_id INTEGER PRIMARY KEY,
        card_key TEXT NOT NULL UNIQUE,
        has_state INTEGER NOT NULL,
        sched TEXT,
        susp INTEGER,
        bury_day TEXT,
        bury_src TEXT,
        flag INTEGER,
        reps INTEGER NOT NULL,
        lapses INTEGER NOT NULL
    )""",
    """CREATE TABLE tags (
        note TEXT NOT NULL, name TEXT NOT NULL, "on" INTEGER NOT NULL,
        PRIMARY KEY (note, name)
    ) WITHOUT ROWID""",
    """CREATE TABLE cfg (
        key TEXT NOT NULL, scope TEXT NOT NULL, val TEXT NOT NULL,
        PRIMARY KEY (key, scope)
    ) WITHOUT ROWID""",
    "CREATE TABLE app (device TEXT PRIMARY KEY, val TEXT NOT NULL) WITHOUT ROWID",
    """CREATE TABLE ext (
        deck TEXT NOT NULL, day TEXT NOT NULL, new INTEGER NOT NULL, rev INTEGER NOT NULL,
        PRIMARY KEY (deck, day)
    ) WITHOUT ROWID""",
    """CREATE TABLE deck_day (
        deck TEXT NOT NULL, day TEXT NOT NULL, bucket TEXT NOT NULL, n INTEGER NOT NULL,
        PRIMARY KEY (deck, day, bucket)
    ) WITHOUT ROWID""",
    """CREATE TABLE deck_ms (
        deck TEXT NOT NULL, day TEXT NOT NULL, ms INTEGER NOT NULL,
        PRIMARY KEY (deck, day)
    ) WITHOUT ROWID""",
    # Concurrent answers (7.6). Diagnostics only: not part of the digest.
    """CREATE TABLE forks (
        card TEXT NOT NULL, event TEXT NOT NULL, prev TEXT NOT NULL,
        PRIMARY KEY (event)
    ) WITHOUT ROWID""",
    # Quarantine list and integrity reports (B10, B11). Diagnostics only.
    """CREATE TABLE issues (
        kind TEXT NOT NULL, ref TEXT NOT NULL, detail TEXT NOT NULL,
        PRIMARY KEY (kind, ref)
    ) WITHOUT ROWID""",
)


# ---------------------------------------------------------------------------
# Deterministic SQL functions
# ---------------------------------------------------------------------------


def card_seed(card_key: str, day: str) -> int:
    """Return the fuzz and shuffle seed of a card on a day: ``sha256(card_key + day)`` (8.3).

    The value is a non-negative 63-bit integer so SQLite can hold it. It does not depend
    on the process, on ``hash()`` or on the integer card id.
    """
    digest = hashlib.sha256((card_key + day).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") >> 1


def _sql_note_of(card_key: str | None) -> str | None:
    return None if card_key is None else note_of_card_key(card_key)


def _sql_seed(card_key: str | None, day: str | None) -> int | None:
    if card_key is None or day is None:
        return None
    return card_seed(card_key, day)


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open a cache database. The connection is in autocommit mode; use ``transact()``.

    The deterministic functions ``sr_note_of(card_key)`` and ``sr_seed(card_key, day)``
    are registered on every connection. A cache file can only be read by a connection that
    has them, because an index uses ``sr_note_of``.
    """
    conn = sqlite3.connect(str(path), isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("sr_note_of", 1, _sql_note_of, deterministic=True)
    conn.create_function("sr_seed", 2, _sql_seed, deterministic=True)
    return conn


_savepoints = itertools.count(1)


@contextmanager
def transact(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block in one transaction: commit on success, roll back on any exception.

    ``BEGIN IMMEDIATE`` takes the write lock first, so two writers do not deadlock halfway.
    Inside a running transaction the block becomes a savepoint, so ``transact`` calls nest.
    """
    if conn.in_transaction:
        name = f"sr_sp{next(_savepoints)}"
        conn.execute(f"SAVEPOINT {name}")
        try:
            yield conn
        except BaseException:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
            raise
        conn.execute(f"RELEASE {name}")
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


def wipe(conn: sqlite3.Connection) -> None:
    """Drop every table and index of the cache (inside the caller's transaction)."""
    rows = conn.execute(
        "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type DESC"
    ).fetchall()
    for kind, name in rows:
        if kind == "index":
            conn.execute(f'DROP INDEX IF EXISTS "{name}"')
    for kind, name in rows:
        if kind == "table":
            conn.execute(f'DROP TABLE IF EXISTS "{name}"')
        elif kind == "view":
            conn.execute(f'DROP VIEW IF EXISTS "{name}"')


def init_schema(conn: sqlite3.Connection, *, reset: bool = False) -> bool:
    """Create the tables if they are missing. Return True when the cache starts empty.

    A database with another ``user_version`` (or ``reset=True``) is wiped first. The
    version is checked by ``PRAGMA user_version``.
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    has_meta = (
        conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
        is not None
    )
    if has_meta and version == SCHEMA_VERSION and not reset:
        return False
    with transact(conn):
        wipe(conn)
        for statement in _DDL:
            conn.execute(statement)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return True


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return default if row is None else str(row[0])


def set_meta(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    if value is None:
        conn.execute("DELETE FROM meta WHERE key = ?", (key,))
    else:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))


# ---------------------------------------------------------------------------
# Writing a folded state
# ---------------------------------------------------------------------------

_json = fo._json  # the one deterministic JSON writer of the digest


@dataclass(frozen=True, slots=True)
class WriteStats:
    """How many rows ``write_state`` touched. Unchanged rows are not written (8.3 rule 5)."""

    cards_written: int
    cards_deleted: int
    other_rows_written: int


def _bury_cols(state: fo.State, card: str) -> tuple[str | None, str | None]:
    b = state.bury.get(card)
    return (None, None) if b is None else (b.day, b.src)


def _card_row(state: fo.State, card: str) -> tuple[Any, ...]:
    """The register row of a card (without id and key)."""
    sched = state.sched.get(card)
    susp = state.susp.get(card)
    day, src = _bury_cols(state, card)
    return (
        1,
        None if sched is None else _json(fo._after_obj(sched)),
        None if susp is None else int(susp),
        day,
        src,
        state.flag.get(card),
        fo.reps(state, card),
        fo.lapses(state, card),
    )


def state_cards(state: fo.State) -> set[str]:
    """The cards the digest covers: any card with a register or a history (8.4)."""
    return set(state.sched) | set(state.susp) | set(state.bury) | set(state.flag) | set(state.hist)


def _sync_rows(
    conn: sqlite3.Connection,
    table: str,
    key_cols: tuple[str, ...],
    val_cols: tuple[str, ...],
    rows: dict[tuple[Any, ...], tuple[Any, ...]],
) -> int:
    """Make ``table`` equal to ``rows``, writing only differences. Return rows touched."""
    nk = len(key_cols)
    cols = ", ".join(f'"{c}"' for c in (*key_cols, *val_cols))
    existing = {tuple(r[:nk]): tuple(r[nk:]) for r in conn.execute(f'SELECT {cols} FROM "{table}"')}
    touched = 0
    where = " AND ".join(f'"{c}" = ?' for c in key_cols)
    for key in existing.keys() - rows.keys():
        conn.execute(f'DELETE FROM "{table}" WHERE {where}', key)
        touched += 1
    marks = ", ".join("?" for _ in range(nk + len(val_cols)))
    for key, val in rows.items():
        if existing.get(key) != val:
            conn.execute(
                f'INSERT OR REPLACE INTO "{table}" ({cols}) VALUES ({marks})', (*key, *val)
            )
            touched += 1
    return touched


def write_state(
    conn: sqlite3.Connection,
    state: fo.State,
    *,
    full: bool,
    deck_cards: Iterable[str] = (),
    issues: dict[tuple[str, str], str] | None = None,
) -> WriteStats:
    """Write a folded state into the tables, touching only rows that differ.

    ``full`` is True after a wipe: the integer card ids are then the 1-based ranks in
    ``sorted(card_key)`` of every card of the state and the deck (8.3 rule 2). On an
    incremental write, existing ids stay and new cards get the next numbers in sorted
    order, so the next full rebuild renumbers them. The caller owns the transaction.
    """
    cards = state_cards(state)
    universe = sorted(cards | set(deck_cards))
    existing = {
        key: (cid, tuple(rest))
        for cid, key, *rest in conn.execute(
            "SELECT card_id, card_key, has_state, sched, susp, bury_day, bury_src, flag, reps,"
            " lapses FROM cards"
        )
    }
    if full:
        existing = {}
        conn.execute("DELETE FROM cards")
    next_id = 1 + max((cid for cid, _ in existing.values()), default=0)
    written = deleted = 0
    for key in sorted(existing.keys() - set(universe)):
        conn.execute("DELETE FROM cards WHERE card_key = ?", (key,))
        deleted += 1
    for rank, key in enumerate(universe, start=1):
        row = _card_row(state, key) if key in cards else (0, None, None, None, None, None, 0, 0)
        old = existing.get(key)
        if old is not None and old[1] == row:
            continue
        if old is not None:
            card_id = old[0]
        elif full:
            card_id = rank
        else:
            card_id = next_id
            next_id += 1
        conn.execute(
            "INSERT OR REPLACE INTO cards (card_id, card_key, has_state, sched, susp, bury_day,"
            " bury_src, flag, reps, lapses) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (card_id, key, *row),
        )
        written += 1

    other = 0
    other += _sync_rows(
        conn,
        "tags",
        ("note", "name"),
        ("on",),
        {k: (int(v),) for k, v in state.tag.items()},
    )
    other += _sync_rows(
        conn, "cfg", ("key", "scope"), ("val",), {k: (_json(v),) for k, v in state.cfg.items()}
    )
    other += _sync_rows(
        conn, "app", ("device",), ("val",), {(d,): (v,) for d, v in state.app.items()}
    )
    other += _sync_rows(
        conn,
        "ext",
        ("deck", "day"),
        ("new", "rev"),
        {k: (v.new, v.rev) for k, v in state.ext.items()},
    )
    other += _sync_rows(
        conn, "deck_day", ("deck", "day", "bucket"), ("n",), {k: (v,) for k, v in state.cnt.items()}
    )
    other += _sync_rows(
        conn, "deck_ms", ("deck", "day"), ("ms",), {k: (v,) for k, v in state.ms.items()}
    )
    other += _sync_rows(
        conn,
        "forks",
        ("event",),
        ("card", "prev"),
        {(f.event,): (f.card, f.prev) for f in state.forks},
    )
    other += _sync_rows(
        conn,
        "issues",
        ("kind", "ref"),
        ("detail",),
        {k: (v,) for k, v in (issues or {}).items()},
    )
    return WriteStats(written, deleted, other)


# ---------------------------------------------------------------------------
# Digest from the tables (8.4)
# ---------------------------------------------------------------------------


_CARD_LINES: dict[str, tuple[tuple[Any, ...], str]] = {}
"""The digest line of each card with the row it was built from, kept from the last dump.

A card line is a pure function of its row, so a line is reused only while the row is equal.
That makes the memo safe for any connection, after a rollback or a rewrite, and it needs no
invalidation. Card lines are by far the largest part of the dump and one answer changes a
few of them, so the next dump rebuilds only those. Every dump replaces the memo, which keeps
it as small as the last cache that was dumped.
"""


def _card_line(key: str, row: tuple[Any, ...]) -> str:
    sched, susp, bury_day, bury_src, flag, reps, lapses = row
    rec = {
        "sched": None if sched is None else json.loads(sched),
        "susp": None if susp is None else bool(susp),
        "bury": None if bury_day is None else {"day": bury_day, "src": bury_src},
        "flag": flag,
        "reps": reps,
        "lapses": lapses,
    }
    return _json(["card", key, rec])


def digest_lines(conn: sqlite3.Connection) -> list[str]:
    """The canonical dump of 8.4 read from the tables. It equals ``fold.dump_lines``."""
    lines: list[str] = []
    seen: dict[str, tuple[tuple[Any, ...], str]] = {}
    for key, *values in conn.execute(
        "SELECT card_key, sched, susp, bury_day, bury_src, flag, reps, lapses FROM cards"
        " WHERE has_state = 1"
    ):
        row = tuple(values)
        known = _CARD_LINES.get(key)
        line = known[1] if known is not None and known[0] == row else _card_line(key, row)
        seen[key] = (row, line)
        lines.append(line)
    _CARD_LINES.clear()
    _CARD_LINES.update(seen)
    for note, name, on in conn.execute('SELECT note, name, "on" FROM tags'):
        lines.append(_json(["tag", note, name, bool(on)]))
    for key, scope, val in conn.execute("SELECT key, scope, val FROM cfg"):
        lines.append(_json(["cfg", key, scope, json.loads(val)]))
    for device, val in conn.execute("SELECT device, val FROM app"):
        lines.append(_json(["app", device, val]))
    for deck, day, new, rev in conn.execute("SELECT deck, day, new, rev FROM ext"):
        lines.append(_json(["ext", deck, day, {"new": new, "rev": rev}]))
    for deck, day, bucket, n in conn.execute("SELECT deck, day, bucket, n FROM deck_day"):
        lines.append(_json(["deck_day", deck, day, bucket, n]))
    for deck, day, ms in conn.execute("SELECT deck, day, ms FROM deck_ms"):
        lines.append(_json(["deck_ms", deck, day, ms]))
    lines.sort()
    return lines


def cache_digest(conn: sqlite3.Connection) -> str:
    """sha256 (hex) of the canonical dump of the cache tables. Same format as ``fold.digest``."""
    h = hashlib.sha256()
    for line in digest_lines(conn):
        h.update(line.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Values that depend on "today" (kept out of the digest, 8.4)
# ---------------------------------------------------------------------------


def state_today_dump(state: fo.State, today: str) -> list[str]:
    """The today-dependent values of a folded state: effective queues, limits, counts."""
    lines = [
        _json(["queue", c, fo.effective_queue(state, c, today)]) for c in sorted(state_cards(state))
    ]
    for (deck, day), x in state.ext.items():
        if day == today:
            lines.append(_json(["limit", deck, {"new": x.new, "rev": x.rev}]))
    for (deck, day, bucket), n in state.cnt.items():
        if day == today:
            lines.append(_json(["studied", deck, bucket, n]))
    lines.sort()
    return lines


def today_dump(conn: sqlite3.Connection, today: str) -> list[str]:
    """``state_today_dump`` computed from the cache tables."""
    lines: list[str] = []
    for key, sched, susp, bury_day, bury_src in conn.execute(
        "SELECT card_key, sched, susp, bury_day, bury_src FROM cards WHERE has_state = 1"
    ):
        queue: int | str
        if susp:
            queue = "suspended"
        elif bury_day is not None and bury_day == today:
            queue = "buried-" + bury_src
        else:
            queue = 0 if sched is None else json.loads(sched)["qu"]
        lines.append(_json(["queue", key, queue]))
    for deck, new, rev in conn.execute("SELECT deck, new, rev FROM ext WHERE day = ?", (today,)):
        lines.append(_json(["limit", deck, {"new": new, "rev": rev}]))
    for deck, bucket, n in conn.execute(
        "SELECT deck, bucket, n FROM deck_day WHERE day = ?", (today,)
    ):
        lines.append(_json(["studied", deck, bucket, n]))
    lines.sort()
    return lines


def card_order(conn: sqlite3.Connection, day: str) -> list[str]:
    """Card keys in the pseudo-random order of ``day``: sorted by ``sha256(card_key + day)``.

    Ties (a 63-bit collision) fall back to the card_key. The integer card id plays no part.
    """
    rows = conn.execute(
        "SELECT card_key FROM cards ORDER BY sr_seed(card_key, ?), card_key",
        (day,),
    )
    return [r[0] for r in rows]
