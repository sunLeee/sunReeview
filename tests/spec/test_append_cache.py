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

from sunreeview import events as ev
from sunreeview.store import append as ap
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb
from sunreeview.store.eventlog import EventLogWriter


class Crash(BaseException):
    """A stand-in for the process dying: not an ``Exception``, so nothing may swallow it."""


def boom_crash(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise Crash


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


def test_append_then_cache_update_in_one_call(tmp_path: Path) -> None:
    conn, _ = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        first = ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        second = ap.append_and_update_cache(writer, rev(2, T0 + 2000), conn)
    assert first.cache_updated and second.cache_updated and first.cache_error is None
    assert first.report is not None and first.report.mode == "full"  # the first update builds
    assert second.report is not None and second.report.mode == "incremental"
    assert second.report.new_events == 1
    assert (second.appended.seq, second.appended.ts) == (2, T0 + 2000)
    assert second.appended.path.read_bytes().endswith(
        ev.serialize_line(rev(2, T0 + 2000), device_id=DEV)
    )
    assert ca.get_meta(conn, "digest") == rb.rebuild_digest(events_root_of(tmp_path))


def test_append_new_builds_seq_and_ts_and_updates_the_cache(tmp_path: Path) -> None:
    conn, _ = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        out = ap.append_new_and_update_cache(writer, lambda seq, ts: rev(seq, ts), conn)
    assert out.appended.seq == 2 and out.cache_updated
    assert out.report is not None and out.report.new_events == 1
    assert ca.get_meta(conn, "digest") == rb.rebuild_digest(events_root_of(tmp_path))


def test_stop_between_file_write_and_cache_update_keeps_the_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, path = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        digest_before = ca.get_meta(conn, "digest")
        with monkeypatch.context() as patch:
            patch.setattr(rb, "update_cache", boom_crash)
            with pytest.raises(Crash):
                ap.append_and_update_cache(writer, rev(2, T0 + 2000), conn)
        # The line is durable in its file; the cache has not seen it.
        assert len(lines_in_file(tmp_path)) == 2
        assert writer.last_seq == 2
    conn.close()

    # A new process opens the same cache file. The next incremental update catches up.
    again = ca.connect(path)
    assert ca.get_meta(again, "digest") == digest_before
    report = rb.update_cache(again, events_root_of(tmp_path))
    assert report.mode == "incremental" and not report.fallback_full
    assert report.new_events == 1 and report.lines_read == 1
    assert ca.get_meta(again, "digest") == rb.rebuild_digest(events_root_of(tmp_path))
    # Nothing is left to catch up.
    assert rb.update_cache(again, events_root_of(tmp_path)).mode == "unchanged"


def test_stop_in_the_middle_of_the_cache_transaction_rolls_back_and_catches_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, path = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        ap.append_and_update_cache(writer, rev(2, T0 + 2000), conn)
        digest_before = ca.get_meta(conn, "digest")
        with monkeypatch.context() as patch:
            patch.setattr(rb.inc, "refold", boom_crash)
            with pytest.raises(Crash):
                ap.append_and_update_cache(writer, rev(3, T0 + 3000), conn)
        assert len(lines_in_file(tmp_path)) == 3
    assert not conn.in_transaction  # the update was one transaction and was rolled back
    conn.close()

    again = ca.connect(path)
    assert ca.get_meta(again, "digest") == digest_before
    report = rb.update_cache(again, events_root_of(tmp_path))
    assert report.mode == "incremental" and report.new_events == 1
    assert ca.get_meta(again, "digest") == rb.rebuild_digest(events_root_of(tmp_path))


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


def test_a_write_error_does_not_touch_the_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, _ = fresh_cache(tmp_path)
    calls: list[int] = []

    def spy(*_args: Any, **_kwargs: Any) -> NoReturn:
        calls.append(1)
        raise AssertionError("the cache must not be updated after a failed write")

    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        monkeypatch.setattr(rb, "update_cache", spy)
        with pytest.raises(ev.EventError) as info:
            ap.append_and_update_cache(writer, rev(5, T0 + 2000), conn)  # seq gap
    assert info.value.code == "E_SEQ"
    assert calls == [] and len(lines_in_file(tmp_path)) == 1


def test_the_cache_may_be_thrown_away_and_the_log_is_enough(tmp_path: Path) -> None:
    conn, path = fresh_cache(tmp_path)
    with open_writer(tmp_path) as writer:
        ap.append_and_update_cache(writer, cfg(1, T0 + 1000), conn)
        ap.append_and_update_cache(writer, rev(2, T0 + 2000), conn)
    conn.close()
    path.unlink()  # decision 4: the cache is a derived file
    conn2 = ca.connect(path)
    with open_writer(tmp_path) as writer:
        out = ap.append_and_update_cache(writer, rev(3, T0 + 3000), conn2)
    assert out.report is not None and out.report.mode == "full"
    assert ca.get_meta(conn2, "digest") == rb.rebuild_digest(events_root_of(tmp_path))
