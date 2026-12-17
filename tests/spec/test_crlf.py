"""Spec tests for line endings (contract 6.1 rule 1: UTF-8, no BOM, LF only; V04, V05).

The writer emits LF only and never CR. Files that contain CR (for example after a Windows
checkout with ``autocrlf``) are rejected by the reader, and the writer refuses to continue
them instead of mixing line endings.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _eventlog_helpers import DEV, cfg, layout_of, make_writer

from sunreeview import events as ev
from sunreeview.store import eventlog as el


def lf_file(tmp_path: Path, count: int = 3) -> Path:
    with make_writer(tmp_path) as writer:
        for _ in range(count):
            writer.append_new(cfg)
    return writer.events_dir / "2026-12.jsonl"


def crlf(data: bytes) -> bytes:
    return data.replace(b"\n", b"\r\n")


def test_reader_rejects_a_crlf_file(tmp_path: Path) -> None:
    path = lf_file(tmp_path)
    path.write_bytes(crlf(path.read_bytes()))
    with pytest.raises(ev.EventError) as err:
        el.read_device_log(path.parent, DEV)
    assert err.value.line_no == 1 and "CR" in str(err.value) and "2026-12.jsonl" in str(err.value)


def test_writer_refuses_to_continue_a_crlf_file_and_leaves_it_alone(tmp_path: Path) -> None:
    path = lf_file(tmp_path)
    converted = crlf(path.read_bytes())
    path.write_bytes(converted)
    with pytest.raises(ev.EventError) as err:
        make_writer(tmp_path).open()
    assert "CR" in str(err.value)
    assert path.read_bytes() == converted  # nothing was rewritten or appended
    assert not layout_of(tmp_path).lock_path.is_dir()
