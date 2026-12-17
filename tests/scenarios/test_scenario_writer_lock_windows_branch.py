"""Scenario: the Windows branch of the writer, run on any platform with a fake ``msvcrt``.

A fake module records every ``msvcrt.locking`` call. The writer must take the lock with
``LK_NBLCK`` on one byte at offset 0, refuse a second holder, unlock before closing, skip the
directory flush, and cut a truncated tail without ``os.pread`` (contract 6.10, K10).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sunreeview import events as ev
from sunreeview.store import eventlog as el
from sunreeview.store import fsutil

DEVICE = "d-k3q7x2m6a4tb"
T0 = 1797471000000


class FakeMsvcrt:
    """Mimics the Windows rule: one byte-range lock at a time on the lock file."""

    LK_UNLCK = 0
    LK_NBLCK = 2

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, int]] = []
        self._holder: int | None = None

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        position = os.lseek(fd, 0, os.SEEK_CUR)  # the real call locks from here
        if mode == self.LK_NBLCK:
            if self._holder is not None:
                self.calls.append(("refused", position, nbytes))
                raise PermissionError(13, "Permission denied")
            self._holder = fd
            self.calls.append(("lock", position, nbytes))
        else:
            assert mode == self.LK_UNLCK and self._holder == fd
            self._holder = None
            self.calls.append(("unlock", position, nbytes))


def test_windows_lock_order_refusal_and_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lock, refuse the second writer, unlock on close, and lock again."""
    fake = FakeMsvcrt()
    monkeypatch.setattr(el, "msvcrt", fake)
    monkeypatch.setattr(el, "fcntl", None)  # as on Windows
    layout = el.LocalLayout(tmp_path)

    with el.EventLogWriter(layout, DEVICE, clock=lambda: T0) as writer:
        with pytest.raises(el.WriterLockError):
            el.EventLogWriter(layout, DEVICE, clock=lambda: T0).open()
        assert [name for name, _, _ in fake.calls] == ["lock", "refused"]
        writer.append_new(
            lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key="app", scope="all", val="0.1.0")
        )
    assert [name for name, _, _ in fake.calls] == ["lock", "refused", "unlock"]
    assert {(pos, size) for _, pos, size in fake.calls} == {(0, 1)}

    with el.EventLogWriter(layout, DEVICE, clock=lambda: T0) as again:
        assert again.last_seq == 1
    assert [name for name, _, _ in fake.calls][-2:] == ["lock", "unlock"]


def test_windows_skips_directory_flush_and_pread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No directory is opened for fsync, and a truncated tail is cut without ``os.pread``."""
    monkeypatch.setattr(el, "msvcrt", FakeMsvcrt())
    monkeypatch.setattr(el, "fcntl", None)
    monkeypatch.setattr(fsutil, "IS_WINDOWS", True)
    monkeypatch.delattr(os, "pread", raising=False)
    real_open = os.open

    def refuse_directories(path: str | os.PathLike[str], flags: int, *args: int) -> int:
        if Path(path).is_dir():
            raise PermissionError(13, "Permission denied")  # what Windows does
        return real_open(path, flags, *args)

    monkeypatch.setattr(os, "open", refuse_directories)
    layout = el.LocalLayout(tmp_path)
    with el.EventLogWriter(layout, DEVICE, clock=lambda: T0) as writer:
        first = writer.append_new(
            lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key="app", scope="all", val="0.1.0")
        )
    with first.path.open("ab") as handle:
        handle.write(b'{"torn":')  # a crash left half a line
    with el.EventLogWriter(layout, DEVICE, clock=lambda: T0) as writer:
        writer.append_new(
            lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key="app", scope="all", val="0.1.1")
        )
    raw = first.path.read_bytes()
    assert b"torn" not in raw and b"\r" not in raw
    assert raw.count(b"\n") == 2 and raw.endswith(b"\n")
