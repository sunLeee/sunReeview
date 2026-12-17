"""Spec tests for the writer lock (contract 6.10 rule 1, 9.1 ``lock``).

One process writes. A second writer, in this process or in another, is refused. The lock
is released on close, on a failed start and when the holding process dies.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from _eventlog_helpers import DEV, T0, layout_of, make_writer

from sunreeview.store import eventlog as el

SRC = str(Path(__file__).resolve().parents[2] / "src")
POSIX_ONLY = pytest.mark.skipif(
    el.fcntl is None and el.msvcrt is None, reason="no file locks on this platform"
)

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
