"""Spec tests for line endings (contract 6.1 rule 1: UTF-8, no BOM, LF only; V04, V05).

The writer emits LF only and never CR. Files that contain CR (for example after a Windows
checkout with ``autocrlf``) are rejected by the reader, and the writer refuses to continue
them instead of mixing line endings.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from _eventlog_helpers import DEV, T0, cfg, layout_of, make_writer, rev

from sunreeview import events as ev
from sunreeview.store import eventlog as el


def lf_file(tmp_path: Path, count: int = 3) -> Path:
    with make_writer(tmp_path) as writer:
        for _ in range(count):
            writer.append_new(cfg)
    return writer.events_dir / "2026-12.jsonl"


def test_writer_output_has_no_cr_and_every_line_ends_with_one_lf(tmp_path: Path) -> None:
    with make_writer(tmp_path, durable=False) as writer:
        for i in range(50):
            writer.append_new(rev if i % 2 else cfg)
    data = (writer.events_dir / "2026-12.jsonl").read_bytes()
    assert b"\r" not in data
    assert data.endswith(b"\n") and b"\n\n" not in data
    assert data.count(b"\n") == 50
    assert not data.startswith(b"\xef\xbb\xbf")
    data.decode("utf-8")  # valid UTF-8


def test_serialized_lines_never_contain_cr_whatever_the_values(tmp_path: Path) -> None:
    rng = random.Random(7)
    for _ in range(50):
        event = ev.Cfg(
            seq=1, ts=T0, key="fsrs_params", scope="all", val=[rng.random() for _ in range(21)]
        )
        line = ev.serialize_line(event, device_id=DEV)
        assert line.endswith(b"\n") and line.count(b"\n") == 1 and b"\r" not in line


def test_text_with_cr_cannot_be_written_as_a_line(tmp_path: Path) -> None:
    """A value with CR is outside the schema, so the writer refuses it before any write."""
    bad = ev.Cfg(seq=1, ts=T0, key="app", scope="all", val="0.1.0\r")
    with make_writer(tmp_path) as writer:
        with pytest.raises(ev.EventError):
            writer.append(bad)
        assert not writer.events_dir.exists()


def test_the_writer_does_not_translate_newlines_on_append(tmp_path: Path) -> None:
    path = lf_file(tmp_path, 2)
    first = path.read_bytes()
    with make_writer(tmp_path) as writer:
        writer.append_new(cfg)
    data = path.read_bytes()
    assert data.startswith(first) and b"\r" not in data


def crlf(data: bytes) -> bytes:
    return data.replace(b"\n", b"\r\n")


def test_reader_rejects_a_crlf_file(tmp_path: Path) -> None:
    path = lf_file(tmp_path)
    path.write_bytes(crlf(path.read_bytes()))
    with pytest.raises(ev.EventError) as err:
        el.read_device_log(path.parent, DEV)
    assert err.value.line_no == 1 and "CR" in str(err.value) and "2026-12.jsonl" in str(err.value)


def test_reader_rejects_a_lone_cr_and_a_cr_before_the_truncated_tail(tmp_path: Path) -> None:
    path = lf_file(tmp_path)
    good = path.read_bytes()
    lines = good.split(b"\n")
    path.write_bytes(b"\n".join([lines[0], lines[1].replace(b'"seq"', b'\r"seq"'), lines[2], b""]))
    with pytest.raises(ev.EventError) as err:
        el.read_device_log(path.parent, DEV)
    assert err.value.line_no == 2


def test_reader_rejects_a_mixed_file_at_the_first_crlf_line(tmp_path: Path) -> None:
    path = lf_file(tmp_path, 4)
    lines = path.read_bytes().split(b"\n")
    path.write_bytes(b"\n".join(lines[:2]) + b"\n" + b"\r\n".join(lines[2:]))
    with pytest.raises(ev.EventError) as err:
        el.read_device_log(path.parent, DEV)
    assert err.value.line_no == 3


def test_parse_line_rejects_cr_with_or_without_lf() -> None:
    line = ev.serialize_line(cfg(1, T0), device_id=DEV)
    for bad in (line[:-1] + b"\r\n", line[:-1] + b"\r", b"\r" + line):
        with pytest.raises(ev.EventError):
            ev.parse_line(bad, device_id=DEV)


def test_writer_refuses_to_continue_a_crlf_file_and_leaves_it_alone(tmp_path: Path) -> None:
    path = lf_file(tmp_path)
    converted = crlf(path.read_bytes())
    path.write_bytes(converted)
    with pytest.raises(ev.EventError) as err:
        make_writer(tmp_path).open()
    assert "CR" in str(err.value)
    assert path.read_bytes() == converted  # nothing was rewritten or appended
    assert not layout_of(tmp_path).lock_path.is_dir()


def test_a_cr_right_before_the_cut_does_not_count_as_a_line_end(tmp_path: Path) -> None:
    """``...\\r`` without LF is a truncated tail: cut at the last LF, never keep the CR."""
    path = lf_file(tmp_path)
    complete = path.read_bytes()
    path.write_bytes(complete + b'{"v":1,"seq":4}\r')
    with make_writer(tmp_path) as writer:
        assert writer.last_seq == 3
        writer.append_new(cfg)
    assert b"\r" not in path.read_bytes()
    assert path.read_bytes().startswith(complete)


def test_split_and_truncate_use_lf_only() -> None:
    assert ev.split_lines(b"a\r\nb\r\nc") == ([b"a\r", b"b\r"], b"c")
    assert ev.truncate_to_last_lf(b"a\nb\r") == b"a\n"
    assert ev.truncate_to_last_lf(b"a\r") == b""


def test_fork_comparison_is_byte_exact_about_line_endings() -> None:
    lf = ev.serialize_line(cfg(1, T0), device_id=DEV)
    cmp = el.compare_with_server(lf, lf[:-1] + b"\r\n")
    assert cmp.status is el.ForkStatus.DIVERGED  # a CRLF copy is not a byte prefix
