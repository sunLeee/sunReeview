"""Scenario tests for Windows text handling (2026-12-17 decision: Windows support).

On Windows the C runtime opens ``os.open`` descriptors in text mode, so ``os.write`` turns
each LF into CR LF unless ``O_BINARY`` is set. These tests emulate that on any host and check
the written bytes. They also switch the Windows-only branches on with ``fsutil.IS_WINDOWS``.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from sunreeview import events as ev
from sunreeview.app import syncstate
from sunreeview.relay import queue
from sunreeview.store import eventlog as el
from sunreeview.store import fsutil
from sunreeview.store import rebuild as rb
from sunreeview.validator import init_repo

FAKE_BINARY = 1 << 28  # a flag no host uses: it marks "opened in binary mode"
DEVICE = "d-k3q7x2m6a4tb"
REMOTE = "d-aaaaaaaaaaaa"
T0 = 1797471000000


@pytest.fixture
def crt_text_mode(monkeypatch: pytest.MonkeyPatch) -> Callable[[bool], None]:
    """Emulate the Windows C runtime. ``set_binary(False)`` simulates a missing O_BINARY."""
    binary_fds: set[int] = set()
    real_open, real_write = os.open, os.write

    def fake_open(path: object, flags: int, mode: int = 0o777, **kw: object) -> int:
        # On a real Windows host the CRT translates by itself unless the real O_BINARY is set.
        real_flags = (flags & ~FAKE_BINARY) | (
            getattr(os, "O_BINARY", 0) if flags & FAKE_BINARY else 0
        )
        fd = real_open(path, real_flags, mode, **kw)  # type: ignore[arg-type]  # path is an object in this fake os.open
        (binary_fds.add if flags & FAKE_BINARY else binary_fds.discard)(fd)
        return fd

    def fake_write(fd: int, data: bytes | memoryview) -> int:
        if fd in binary_fds:
            return real_write(fd, data)
        text = bytes(data).replace(b"\n", b"\r\n")
        real_write(fd, text)
        return len(data)  # the caller counts the bytes it passed in, as the CRT reports

    def set_binary(on: bool) -> None:
        flag = FAKE_BINARY if on else 0
        for module in (el, syncstate, queue, rb):
            monkeypatch.setattr(module, "O_BINARY", flag)

    monkeypatch.setattr(os, "open", fake_open)
    monkeypatch.setattr(os, "write", fake_write)
    set_binary(True)
    return set_binary


def write_every_kind_of_data_file(root: Path) -> list[Path]:
    """Write an event line, a remote copy, a sync-state file and a queue file."""
    layout = el.LocalLayout.for_user(root, "1234567")
    with el.EventLogWriter(layout, DEVICE, clock=lambda: T0) as writer:
        writer.append_new(
            lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key="app", scope="all", val="0.1.0")
        )
    events_root = root / "remote-events"
    remote_line = ev.serialize_line(
        ev.Cfg(seq=1, ts=T0, key="app", scope="all", val="0.1.0"), device_id=REMOTE
    )
    rb.receive_remote_file(events_root, DEVICE, REMOTE, "2026-12.jsonl", remote_line)
    syncstate.atomic_write(root / "sync-state.json", b'{"a":1}\n')
    queue._atomic_write(root / "job.json", b'{"b":2}\n')
    return [
        writer.events_dir / "2026-12.jsonl",
        events_root / REMOTE / "2026-12.jsonl",
        root / "sync-state.json",
        root / "job.json",
    ]


def test_data_files_never_get_a_cr_even_when_the_runtime_is_in_text_mode(
    tmp_path: Path, crt_text_mode: Callable[[bool], None]
) -> None:
    """Every data writer sets O_BINARY; the emulation shows what its absence would do."""
    for path in write_every_kind_of_data_file(tmp_path / "ok"):
        data = path.read_bytes()
        assert data.endswith(b"\n") and b"\r" not in data, path.name

    crt_text_mode(False)  # negative control: without O_BINARY the emulation does add CR
    broken = write_every_kind_of_data_file(tmp_path / "broken")
    assert all(b"\r\n" in path.read_bytes() for path in broken)


def test_init_records_repo_is_lf_only_even_from_a_crlf_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A template checked out with CR LF still gives LF-only files in the new records repo."""
    crlf_templates = tmp_path / "templates"
    crlf_templates.mkdir()
    for template in init_repo.TEMPLATES.iterdir():
        text = template.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (crlf_templates / template.name).write_bytes(text)
    monkeypatch.setattr(init_repo, "TEMPLATES", crlf_templates)

    folder = tmp_path / "records"
    written = init_repo.init_records_repo(folder, records_repo="operator/records")

    for rel in written:
        if rel != "tools/validate.pyz":
            assert b"\r" not in (folder / rel).read_bytes(), rel


def test_replace_retries_on_windows_only_and_a_directory_flush_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A blocked rename is retried a few times on Windows and fails at once on POSIX."""
    monkeypatch.setattr(fsutil, "REPLACE_DELAY_S", 0.0)
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.write_bytes(b"new\n")
    dst.write_bytes(b"old\n")
    real_replace, blocked = os.replace, {"left": 2}

    def flaky(a: object, b: object) -> None:
        if blocked["left"]:
            blocked["left"] -= 1
            raise PermissionError(13, "in use")
        real_replace(a, b)  # type: ignore[arg-type]  # a and b are paths in this fake os.replace

    monkeypatch.setattr(os, "replace", flaky)

    monkeypatch.setattr(fsutil, "IS_WINDOWS", False)
    with pytest.raises(PermissionError):
        fsutil.replace_file(src, dst)
    assert dst.read_bytes() == b"old\n" and blocked["left"] == 1

    monkeypatch.setattr(fsutil, "IS_WINDOWS", True)
    fsutil.replace_file(src, dst)
    assert dst.read_bytes() == b"new\n" and not src.exists()

    blocked["left"] = 10**6  # a handle that never closes: give up after the attempts
    src.write_bytes(b"third\n")
    with pytest.raises(PermissionError):
        fsutil.replace_file(src, dst)
    assert blocked["left"] == 10**6 - fsutil.REPLACE_ATTEMPTS

    def must_not_open(*args: object, **kw: object) -> int:
        raise AssertionError("a directory must not be opened on Windows")

    monkeypatch.setattr(os, "open", must_not_open)
    el.fsync_dir(tmp_path)  # a no-op there: Windows cannot open a directory
