"""Scenario: two real processes try to write to the same data folder.

The second one is refused at once, on every platform, and the lock goes away when the
holder exits or is killed (contract 6.10 rule 1, K10). Nothing here is POSIX specific.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from sunreeview.store.eventlog import EventLogWriter, LocalLayout, WriterLockError

SRC = str(Path(__file__).resolve().parents[2] / "src")
DEVICE = "d-k3q7x2m6a4tb"
T0 = 1797471000000

HOLDER = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from sunreeview.store.eventlog import EventLogWriter, LocalLayout

    EventLogWriter(LocalLayout(Path(sys.argv[1])), sys.argv[2], clock=lambda: 1797471000000).open()
    print("locked", flush=True)
    sys.stdin.readline()  # hold the lock until the parent closes stdin or kills us
    """
)

TRY_OPEN = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from sunreeview.store.eventlog import EventLogWriter, LocalLayout, WriterLockError

    try:
        EventLogWriter(LocalLayout(Path(sys.argv[1])), sys.argv[2]).open()
    except WriterLockError:
        print("refused")
    else:
        print("opened")
    """
)


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC + os.pathsep + env.get("PYTHONPATH", "")
    return env


def _try_open_in_child(data_dir: Path) -> str:
    done = subprocess.run(
        [sys.executable, "-c", TRY_OPEN, str(data_dir), DEVICE],
        capture_output=True,
        text=True,
        env=_env(),
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_second_process_is_refused_and_the_lock_dies_with_the_holder(tmp_path: Path) -> None:
    """A holder blocks this process and a third one; killing the holder frees the lock."""
    layout = LocalLayout(tmp_path)
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(tmp_path), DEVICE],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_env(),
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "locked"
        with pytest.raises(WriterLockError):
            EventLogWriter(layout, DEVICE, clock=lambda: T0).open()
        assert _try_open_in_child(tmp_path) == "refused"
        holder.kill()  # no clean close: the operating system must drop the lock
        holder.wait(timeout=30)
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.wait()
        for stream in (holder.stdin, holder.stdout, holder.stderr):
            if stream is not None:
                stream.close()
    with EventLogWriter(layout, DEVICE, clock=lambda: T0) as writer:
        assert writer.last_seq == 0
    assert _try_open_in_child(tmp_path) == "opened"
