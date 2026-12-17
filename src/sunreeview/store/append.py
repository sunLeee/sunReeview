"""App glue between the event log writer and the SQLite cache (contract 6.10 rule 5, CI-25).

The writer (``store/eventlog.py``) only returns where a line landed. The cache
(``store/rebuild.py``) only reads files. This module joins them in the order 6.10 rule 5 gives:

1. The line is written to its file and flushed with ``fsync`` (the writer does this).
2. Then, in the same process, ``update_cache`` brings the SQLite cache up to date in one
   transaction.

A file and a SQLite database cannot share one transaction. If the process dies between the two
steps, or the cache update fails, the line stays in its file: the file is the source of truth
and a written line is never removed. The next incremental ``update_cache`` reads the new
line and catches up (8.3 rule 4, ``update_cache`` reads only lines it has not seen). A wrong
cache is fixed by a rebuild (decision 4).

Only the standard library and sibling modules are used.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from sunreeview.events import DEFAULT_LIMITS, Event, Limits
from sunreeview.ids import Aliases
from sunreeview.store import rebuild
from sunreeview.store.eventlog import AppendResult, EventLogWriter
from sunreeview.store.rebuild import RebuildReport


@dataclass(frozen=True, slots=True)
class AppendOutcome:
    """The result of one append: where the line landed and what happened to the cache."""

    appended: AppendResult
    """The line is durable in its file, whatever happened to the cache."""
    report: RebuildReport | None
    """What ``update_cache`` did, or ``None`` when it failed."""
    cache_error: Exception | None = None
    """The error of a failed cache update. The line is still written (6.10 rule 5)."""

    @property
    def cache_updated(self) -> bool:
        return self.report is not None


def refresh_cache(
    conn: sqlite3.Connection,
    events_root: Path,
    *,
    aliases: Aliases | None = None,
    deck_cards: Iterable[str] = (),
    limits: Limits = DEFAULT_LIMITS,
) -> tuple[RebuildReport | None, Exception | None]:
    """Run the incremental cache update after a write and keep a failure from escaping.

    ``update_cache`` is one transaction, so a failure leaves the cache as it was. Only
    ``Exception`` is caught: a ``KeyboardInterrupt`` or ``SystemExit`` still ends the call, and
    the next update catches up in the same way.
    """
    try:
        report = rebuild.update_cache(
            conn, events_root, aliases=aliases, deck_cards=deck_cards, limits=limits
        )
    except Exception as exc:
        return None, exc
    return report, None


def append_and_update_cache(
    writer: EventLogWriter,
    event: Event,
    conn: sqlite3.Connection,
    *,
    aliases: Aliases | None = None,
    deck_cards: Iterable[str] = (),
    limits: Limits = DEFAULT_LIMITS,
) -> AppendOutcome:
    """Append ``event`` to the device log, then update the cache (6.10 rule 5).

    A write error (``EventError``, ``AppendError``) propagates and the cache is not touched,
    because no new line exists. When the write succeeded and the cache update fails, the
    failure is returned in ``AppendOutcome.cache_error`` and the line stays. The next call, or
    any later ``update_cache``, reads the missing line.
    """
    appended = writer.append(event)
    return _after_write(writer, appended, conn, aliases, deck_cards, limits)


def append_new_and_update_cache(
    writer: EventLogWriter,
    build: Callable[[int, int], Event],
    conn: sqlite3.Connection,
    *,
    max_cached_ts: int | None = None,
    aliases: Aliases | None = None,
    deck_cards: Iterable[str] = (),
    limits: Limits = DEFAULT_LIMITS,
) -> AppendOutcome:
    """Like ``append_and_update_cache`` for ``EventLogWriter.append_new`` (next ``seq``, ``ts``)."""
    appended = writer.append_new(build, max_cached_ts=max_cached_ts)
    return _after_write(writer, appended, conn, aliases, deck_cards, limits)


def _after_write(
    writer: EventLogWriter,
    appended: AppendResult,
    conn: sqlite3.Connection,
    aliases: Aliases | None,
    deck_cards: Iterable[str],
    limits: Limits,
) -> AppendOutcome:
    events_root = writer.events_dir.parent
    report, error = refresh_cache(
        conn, events_root, aliases=aliases, deck_cards=deck_cards, limits=limits
    )
    return AppendOutcome(appended, report, error)
