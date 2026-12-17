"""Spec tests for the writer lock (contract 6.10 rule 1, 9.1 ``lock``).

One process writes. A second writer, in this process or in another, is refused. The lock
is released on close, on a failed start and when the holding process dies.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from _eventlog_helpers import DEV, OTHER_DEV, T0, cfg, layout_of, make_writer

from sunreeview import events as ev
from sunreeview.store import eventlog as el

SRC = str(Path(__file__).resolve().parents[2] / "src")
POSIX_ONLY = pytest.mark.skipif(el.fcntl is None, reason="POSIX file locks")

HOLDER = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from sunreeview.store.eventlog import EventLogWriter, LocalLayout

    layout = LocalLayout(Path(sys.argv[1]))
    writer = EventLogWriter(layout, sys.argv[2], clock=lambda: {t0}).open()
    print("locked", flush=True)
    sys.stdin.readline()  # hold the lock until the parent says so
    writer.close()
    """
).format(t0=T0)

APPENDER = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from sunreeview import events as ev
    from sunreeview.store.eventlog import EventLogWriter, LocalLayout

    layout = LocalLayout(Path(sys.argv[1]))
    count = int(sys.argv[3])
    with EventLogWriter(layout, sys.argv[2], durable=False, lock_timeout=60) as writer:
        for _ in range(count):
            writer.append_new(
                lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key="app", scope="all", val="0.1.0")
            )
    """
)

TRY_OPEN = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from sunreeview.store.eventlog import EventLogWriter, LocalLayout, WriterLockError

    layout = LocalLayout(Path(sys.argv[1]))
    try:
        EventLogWriter(layout, sys.argv[2]).open()
    except WriterLockError:
        print("refused")
        sys.exit(0)
    print("opened")
    """
)


def child_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC + os.pathsep + env.get("PYTHONPATH", "")
    return env


def spawn(code: str, *args: str, stdin: bool = False) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", code, *args],
        stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=child_env(),
    )


def run_child(code: str, *args: str) -> str:
    done = subprocess.run(
        [sys.executable, "-c", code, *args],
        capture_output=True,
        text=True,
        env=child_env(),
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


# --- inside one process ----------------------------------------------------


@POSIX_ONLY
def test_second_writer_in_the_same_process_is_refused(tmp_path: Path) -> None:
    with make_writer(tmp_path) as first:
        first.append(cfg(1, T0))
        with pytest.raises(el.WriterLockError):
            make_writer(tmp_path).open()
        with pytest.raises(el.WriterLockError):
            make_writer(tmp_path, device_id=OTHER_DEV).open()  # the lock is per data dir
        before = (first.events_dir / "2026-12.jsonl").read_bytes()
        first.append(cfg(2, T0 + 1))
    assert (first.events_dir / "2026-12.jsonl").read_bytes().startswith(before)
    assert not layout_of(tmp_path).events_dir(OTHER_DEV).exists()


@POSIX_ONLY
def test_lock_is_released_on_close_and_can_be_retaken(tmp_path: Path) -> None:
    writer = make_writer(tmp_path).open()
    writer.append(cfg(1, T0))
    writer.close()
    writer.close()  # closing twice is harmless
    with make_writer(tmp_path) as again:
        assert again.last_seq == 1
        assert again.append(cfg(2, T0 + 1)).seq == 2


@POSIX_ONLY
def test_lock_file_is_the_lock_of_the_layout(tmp_path: Path) -> None:
    lay = layout_of(tmp_path)
    with make_writer(tmp_path):
        assert lay.lock_path == lay.data_dir / "lock" and lay.lock_path.is_file()
        lock = el.WriterLock(lay.lock_path)
        with pytest.raises(el.WriterLockError):
            lock.acquire()
        assert not lock.held


@POSIX_ONLY
def test_lock_object_behaviour(tmp_path: Path) -> None:
    path = tmp_path / "x" / "lock"
    lock = el.WriterLock(path)
    assert not lock.held
    with lock:
        assert lock.held and path.exists()
        with pytest.raises(el.WriterLockError):
            lock.acquire()  # the same object cannot take it twice
        other = el.WriterLock(path)
        with pytest.raises(el.WriterLockError):
            other.acquire()
    assert not lock.held
    lock.release()
    with el.WriterLock(path):
        pass


@POSIX_ONLY
def test_acquire_waits_for_the_timeout_then_gives_up(tmp_path: Path) -> None:
    import time

    path = tmp_path / "lock"
    with el.WriterLock(path):
        started = time.monotonic()
        with pytest.raises(el.WriterLockError):
            el.WriterLock(path).acquire(timeout=0.2)
        assert 0.15 <= time.monotonic() - started < 5


@POSIX_ONLY
def test_failed_start_releases_the_lock(tmp_path: Path) -> None:
    path = layout_of(tmp_path).events_dir(DEV) / "2026-12.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not json\n")
    with pytest.raises(ev.EventError):
        make_writer(tmp_path).open()
    path.write_bytes(b"")
    make_writer(tmp_path).open().close()


def test_writer_cannot_be_opened_twice(tmp_path: Path) -> None:
    with make_writer(tmp_path) as writer, pytest.raises(el.WriterLockError):
        writer.open()


def test_windows_is_not_implemented_behind_the_abstraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(el, "fcntl", None)
    with pytest.raises(NotImplementedError):
        el.WriterLock(tmp_path / "lock").acquire()
    with pytest.raises(NotImplementedError):
        make_writer(tmp_path).open()


# --- across processes ------------------------------------------------------


@POSIX_ONLY
def test_two_processes_cannot_write_at_the_same_time(tmp_path: Path) -> None:
    lay = layout_of(tmp_path)
    holder = spawn(HOLDER, str(lay.data_dir), DEV, stdin=True)
    try:
        assert holder.stdout is not None and holder.stdin is not None
        assert holder.stdout.readline().strip() == "locked"
        # this process is refused while the child writes
        with pytest.raises(el.WriterLockError):
            make_writer(tmp_path).open()
        # a third process is refused as well
        assert run_child(TRY_OPEN, str(lay.data_dir), DEV) == "refused"
        holder.stdin.write("go\n")
        holder.stdin.flush()
        assert holder.wait(timeout=30) == 0
    finally:
        if holder.poll() is None:
            holder.kill()
        holder.wait()
    with make_writer(tmp_path) as writer:  # free again
        assert writer.last_seq == 0
    assert run_child(TRY_OPEN, str(lay.data_dir), DEV) == "opened"  # that child has exited


@POSIX_ONLY
def test_child_is_refused_while_the_parent_writes(tmp_path: Path) -> None:
    lay = layout_of(tmp_path)
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        assert run_child(TRY_OPEN, str(lay.data_dir), DEV) == "refused"
        writer.append(cfg(2, T0 + 1))
    assert [e.seq for e in el.read_device_log(lay.events_dir(DEV), DEV).events] == [1, 2]


@POSIX_ONLY
def test_lock_dies_with_the_process(tmp_path: Path) -> None:
    lay = layout_of(tmp_path)
    holder = spawn(HOLDER, str(lay.data_dir), DEV, stdin=True)
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "locked"
        with pytest.raises(el.WriterLockError):
            make_writer(tmp_path).open()
        holder.send_signal(signal.SIGKILL)
        holder.wait(timeout=30)
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.wait()
    with make_writer(tmp_path) as writer:
        assert writer.append_new(cfg).seq == 1


@POSIX_ONLY
def test_writers_in_turn_keep_one_gapless_stream(tmp_path: Path) -> None:
    """Four processes start together. The lock serializes them; seq has no hole or repeat."""
    lay = layout_of(tmp_path)
    per_child = 30
    children = [spawn(APPENDER, str(lay.data_dir), DEV, str(per_child)) for _ in range(4)]
    for child in children:
        _, err = child.communicate(timeout=120)
        assert child.returncode == 0, err
    log = el.read_device_log(lay.events_dir(DEV), DEV)
    assert [e.seq for e in log.events] == list(range(1, 4 * per_child + 1))
    ts = [e.ts for e in log.events]
    assert ts == sorted(set(ts))  # strictly increasing across the hand-overs


@POSIX_ONLY
def test_a_writer_started_while_another_holds_the_lock_can_wait_for_it(tmp_path: Path) -> None:
    lay = layout_of(tmp_path)
    with make_writer(tmp_path) as writer:
        writer.append(cfg(1, T0))
        waiter = spawn(APPENDER, str(lay.data_dir), DEV, "5")
        try:
            with pytest.raises(subprocess.TimeoutExpired):
                waiter.wait(timeout=0.5)  # still waiting for the lock
        except BaseException:
            waiter.kill()
            raise
    _, err = waiter.communicate(timeout=60)
    assert waiter.returncode == 0, err
    log = el.read_device_log(lay.events_dir(DEV), DEV)
    assert [e.seq for e in log.events] == [1, 2, 3, 4, 5, 6]
