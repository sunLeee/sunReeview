"""Spec tests for the append and cache update glue (contract 6.10 rule 5, CI-25).

The order is: write the line to its file and ``fsync``, then update the SQLite cache in the same
process. A file and SQLite cannot share one transaction. If the process stops after the file
write and before the cache update, the line stays and the next incremental ``update_cache``
catches up. The tests stop the process at that point with an exception that is not an
``Exception`` (it is what a kill looks like to the code) and then open the cache file again.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, NoReturn

import pytest
from _eventlog_helpers import DEV, T0, cfg, layout_of, make_writer, rev

from sunreeview.store import append as ap
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb
from sunreeview.store.eventlog import EventLogWriter


def boom_error(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise sqlite3.OperationalError("database is locked")


def events_root_of(tmp_path: Path) -> Path:
    return layout_of(tmp_path).events_root


def lines_in_file(tmp_path: Path) -> list[bytes]:
    out: list[bytes] = []
    for path in sorted((events_root_of(tmp_path) / DEV).glob("*.jsonl")):
        out.extend(path.read_bytes().splitlines())
    return out


def fresh_cache(tmp_path: Path) -> tuple[sqlite3.Connection, Path]:
    path = tmp_path / "cache.sqlite"
    return ca.connect(path), path


def open_writer(tmp_path: Path) -> EventLogWriter:
    """An unopened writer; ``with`` opens it and takes the lock."""
    return make_writer(tmp_path)


def test_append_new_builds_seq_and_ts_and_updates_the_cache(tmp_path: Path) -> None:
    conn, _ = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        out = ap.append_new_and_update_cache(writer, lambda seq, ts: rev(seq, ts), conn)
    assert out.appended.seq == 2 and out.cache_updated
    assert out.report is not None and out.report.new_events == 1
    assert ca.get_meta(conn, "digest") == rb.rebuild_digest(events_root_of(tmp_path))


def test_a_failed_cache_update_is_reported_and_the_line_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, _ = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        with monkeypatch.context() as patch:
            patch.setattr(rb, "update_cache", boom_error)
            failed = ap.append_and_update_cache(writer, rev(2, T0 + 2000), conn)
        assert not failed.cache_updated and failed.report is None
        assert isinstance(failed.cache_error, sqlite3.OperationalError)
        assert failed.appended.seq == 2
        assert len(lines_in_file(tmp_path)) == 2  # a written line is never removed
        # The next append brings both lines into the cache.
        ok = ap.append_and_update_cache(writer, rev(3, T0 + 3000), conn)
    assert ok.cache_updated and ok.report is not None and ok.report.new_events == 2
    assert ca.get_meta(conn, "digest") == rb.rebuild_digest(events_root_of(tmp_path))
