"""Scenario: a wrong clock for one session must not block the sync for good (contract 6.2)."""

from __future__ import annotations

from pathlib import Path

import pytest
from _log_helpers import DEV, NOW_MS, T_DEC, layout, lines_of, review, writer

from sunreeview import events as ev
from sunreeview.events import EventError
from sunreeview.store.eventlog import EventLogWriter, read_device_log
from sunreeview.verify import verify

FUTURE = T_DEC + 4 * 365 * 86_400_000  # a laptop clock that ran about four years ahead


def _answer_with_wrong_clock(tmp_path: Path, count: int) -> None:
    log = EventLogWriter(layout(tmp_path), DEV, clock=lambda: FUTURE, durable=False)
    with log:
        for _ in range(count):
            log.append_new(lambda seq, ts: review(seq, ts))


def test_lines_written_with_a_clock_in_the_future_are_moved_back_before_the_sync(
    tmp_path: Path,
) -> None:
    # Step 1: three answers with the wrong clock; the server would reject all of them.
    _answer_with_wrong_clock(tmp_path, 3)
    events_dir = layout(tmp_path).events_dir(DEV)
    before = read_device_log(events_dir, DEV)
    with pytest.raises(EventError) as err:
        ev.validate_device_stream(before.events, DEV, received_ms=T_DEC)
    assert err.value.code == "E_TS"

    # Step 2: the clock is right again. The next start retimes the unsent lines.
    with writer(tmp_path, durable=False) as log:
        assert log.retime_future_lines() == 3
        assert log.retime_future_lines() == 0  # nothing left to do
        after = read_device_log(events_dir, DEV)
        ev.validate_device_stream(after.events, DEV, received_ms=T_DEC)

        # Step 3: order, seq and content are kept and later answers continue after them.
        assert [e.seq for e in after.events] == [1, 2, 3]
        assert [e.card for e in after.events] == [e.card for e in before.events]  # type: ignore[union-attr]  # only some Event variants have .card
        assert after.events[-1].ts <= T_DEC
        appended = log.append_new(lambda seq, ts: review(seq, ts))
        assert appended.ts == after.events[-1].ts + 1
    assert verify(layout(tmp_path).records_dir, "L1", now_ms=NOW_MS).ok


def test_a_line_the_server_already_holds_is_never_rewritten(tmp_path: Path) -> None:
    # Step 1: two answers with the wrong clock; the first one reached the server.
    _answer_with_wrong_clock(tmp_path, 2)
    path = next(layout(tmp_path).events_dir(DEV).iterdir())
    original = path.read_bytes()
    sent = len(lines_of(path)[0])

    # Step 2: the retime refuses and the file is left as it was.
    with writer(tmp_path, durable=False) as log, pytest.raises(EventError) as err:
        log.retime_future_lines({path.name: sent})
    assert err.value.code == "E_TS"
    assert path.read_bytes() == original
