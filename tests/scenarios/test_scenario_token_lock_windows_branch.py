"""Scenario: the token file lock takes the Windows branch with a fake ``msvcrt`` (S9, K10)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sunreeview.app import devflow


class FakeMsvcrt:
    """One byte-range lock at a time; a refused call raises like the real module."""

    LK_UNLCK = 0
    LK_NBLCK = 2

    def __init__(self, refusals: int = 0) -> None:
        self.calls: list[tuple[str, int]] = []
        self._refusals = refusals

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        position = os.lseek(fd, 0, os.SEEK_CUR)
        if mode == self.LK_NBLCK and self._refusals:
            self._refusals -= 1
            self.calls.append(("refused", position))
            raise PermissionError(13, "Permission denied")
        self.calls.append(("lock" if mode == self.LK_NBLCK else "unlock", position))
        assert nbytes == 1


def test_windows_token_lock_waits_then_locks_byte_zero_and_unlocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A held lock is retried, the lock sits on byte 0, and the unlock runs on exit."""
    fake = FakeMsvcrt(refusals=2)
    monkeypatch.setattr(devflow, "msvcrt", fake)
    monkeypatch.setattr(devflow, "fcntl", None)
    store = devflow.TokenStore(tmp_path / "tokens.json")
    with store.locked():
        assert [name for name, _ in fake.calls] == ["refused", "refused", "lock"]
    assert [name for name, _ in fake.calls][-1] == "unlock"
    assert {pos for _, pos in fake.calls} == {0}


def test_windows_token_lock_gives_up_and_closes_the_descriptor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After the wait limit the lock raises OSError and the lock file can be removed."""
    monkeypatch.setattr(devflow, "msvcrt", FakeMsvcrt(refusals=10**6))
    monkeypatch.setattr(devflow, "fcntl", None)
    monkeypatch.setattr(devflow, "_LOCK_WAIT_S", 0.0)
    store = devflow.TokenStore(tmp_path / "tokens.json")
    with pytest.raises(OSError), store.locked():
        pytest.fail("the body must not run")
    # A leaked handle would make this unlink fail on Windows.
    (tmp_path / "tokens.json.lock").unlink()
