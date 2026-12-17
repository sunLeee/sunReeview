"""Scenario A, first half: from the event log to a rebuilt cache (contract 6.9, 6.10, 8).

Each test is one learner's flow on real files in ``tmp_path``. The writer, the SQLite cache,
the incremental update, the full rebuild and ``verify`` are the real modules. The checks are
what the learner can see: files on disk, the cards in the cache, the digest, the error codes.
"""

from __future__ import annotations

from pathlib import Path
from typing import NoReturn

import pytest
from _log_helpers import (
    CARDS,
    DEV,
    NOW_MS,
    STEP,
    T_DEC,
    T_JAN,
    digest_of_files,
    layout,
    lines_of,
    open_cache,
    reps_by_card,
    review,
    writer,
)

from sunreeview import events as ev
from sunreeview.events import Limits
from sunreeview.store import append as ap
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb
from sunreeview.store.eventlog import read_device_log
from sunreeview.verify import verify


class Killed(BaseException):
    """The process dies here. It is not an ``Exception``, so nothing may swallow it."""


def killed(*_args: object, **_kwargs: object) -> NoReturn:
    raise Killed


def test_fifty_answers_over_two_months_survive_deleting_the_cache(tmp_path: Path) -> None:
    conn, cache_file = open_cache(tmp_path)
    # Step 1: write 50 answers, 30 in December and 20 in January, a cache refresh after each.
    # A small part limit also forces December to roll over into part files (6.9).
    small_parts = Limits(part_bytes=6_000)
    with writer(tmp_path, durable=False, limits=small_parts) as log:
        for seq in range(1, 51):
            ts = T_DEC + seq * STEP if seq <= 30 else T_JAN + seq * STEP
            outcome = ap.append_and_update_cache(log, review(seq, ts), conn)
            assert outcome.cache_updated
    live_digest = ca.get_meta(conn, "digest")
    live_reps = reps_by_card(conn)
    conn.close()

    # Step 2: the files are month files, then numbered parts, and every line is there.
    names = sorted(p.name for p in layout(tmp_path).events_dir(DEV).iterdir())
    assert names[0] == "2026-12.jsonl" and names[-1].startswith("2027-01")
    assert any(".p2." in name for name in names)
    assert sum(len(lines_of(layout(tmp_path).events_dir(DEV) / n)) for n in names) == 50
    assert verify(layout(tmp_path).records_dir, "L1", now_ms=NOW_MS).ok

    # Step 3: throw the cache away and rebuild it from the files.
    cache_file.unlink()
    fresh = ca.connect(cache_file)
    report = rb.update_cache(fresh, layout(tmp_path).events_root)

    # Step 4: the same digest and the same cards as before.
    assert report.mode == "full" and report.new_events == 50
    assert report.digest == live_digest == digest_of_files(tmp_path)
    assert reps_by_card(fresh) == live_reps
    assert sum(live_reps.values()) == 50 and set(live_reps) == set(CARDS)


def test_a_stop_after_the_file_write_is_caught_up_by_the_next_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, cache_file = open_cache(tmp_path)
    # Step 1: five answers are written and cached as usual.
    with writer(tmp_path) as log:
        for seq in range(1, 6):
            ap.append_and_update_cache(log, review(seq, T_DEC + seq * STEP), conn)
        cached_digest = ca.get_meta(conn, "digest")
        # Step 2: the sixth line is written and fsynced, then the process dies before the cache.
        with monkeypatch.context() as patch:
            patch.setattr(rb, "update_cache", killed)
            with pytest.raises(Killed):
                ap.append_and_update_cache(log, review(6, T_DEC + 6 * STEP), conn)
    conn.close()

    # Step 3: after the restart the line is in its file but the cache has not seen it.
    again = ca.connect(cache_file)
    assert ca.get_meta(again, "digest") == cached_digest != digest_of_files(tmp_path)
    assert sum(reps_by_card(again).values()) == 5

    # Step 4: the writer recovers seq 6 from the file; the next answer brings both lines in.
    with writer(tmp_path) as log:
        assert log.last_seq == 6
        outcome = ap.append_and_update_cache(log, review(7, T_DEC + 7 * STEP), again)
    assert outcome.report is not None
    assert outcome.report.mode == "incremental" and not outcome.report.fallback_full
    assert outcome.report.new_events == 2
    assert ca.get_meta(again, "digest") == digest_of_files(tmp_path)
    assert sum(reps_by_card(again).values()) == 7


def test_a_half_written_last_line_is_ignored_and_then_cut_by_the_next_append(
    tmp_path: Path,
) -> None:
    conn, _ = open_cache(tmp_path)
    # Step 1: three answers are on disk and cached.
    with writer(tmp_path) as log:
        for seq in range(1, 4):
            ap.append_and_update_cache(log, review(seq, T_DEC + seq * STEP), conn)
        path = log.events_dir / "2026-12.jsonl"
    whole = path.read_bytes()
    clean_digest = ca.get_meta(conn, "digest")

    # Step 2: a crash left half of the next line behind, without its LF.
    half = ev.serialize_line(review(4, T_DEC + 4 * STEP), device_id=DEV)[:150]
    path.write_bytes(whole + half)

    # Step 3: readers ignore the fragment. It is not an error and nothing changes.
    assert read_device_log(path.parent, DEV).last_seq == 3
    assert verify(layout(tmp_path).records_dir, "L1", now_ms=NOW_MS).ok
    assert rb.update_cache(conn, layout(tmp_path).events_root).mode == "unchanged"
    assert digest_of_files(tmp_path) == clean_digest

    # Step 4: the next writer cuts the fragment and continues with seq 4 (6.10 rule 2).
    with writer(tmp_path) as log:
        assert log.last_seq == 3
        outcome = ap.append_and_update_cache(log, review(4, T_DEC + 4 * STEP), conn)
    # The file is the three old lines plus one whole new line: no fragment is left in between.
    assert path.read_bytes() == whole + ev.serialize_line(
        review(4, T_DEC + 4 * STEP), device_id=DEV
    )
    assert outcome.report is not None and outcome.report.mode == "incremental"
    assert not outcome.report.fallback_full and outcome.report.new_events == 1
    assert ca.get_meta(conn, "digest") == digest_of_files(tmp_path)
    assert verify(layout(tmp_path).records_dir, "L1", now_ms=NOW_MS).ok


def test_a_damaged_line_is_caught_by_verify_and_the_other_files_still_fold(
    tmp_path: Path,
) -> None:
    # Step 1: eight answers in December and four in January, written normally.
    with writer(tmp_path, durable=False) as log:
        for seq in range(1, 9):
            log.append(review(seq, T_DEC + seq * STEP))
        for seq in range(9, 13):
            log.append(review(seq, T_JAN + seq * STEP))
    december = layout(tmp_path).events_dir(DEV) / "2026-12.jsonl"

    # Step 2: line 5 of the December file is damaged on disk.
    lines = lines_of(december)
    lines[4] = b"{this is not json}\n"
    december.write_bytes(b"".join(lines))

    # Step 3: verify L1 points at exactly that line and does not pile up seq errors.
    report = verify(layout(tmp_path).records_dir, "L1", now_ms=NOW_MS)
    assert [(f.level, f.code, f.path, f.line) for f in report.errors] == [
        ("L1", "E_SCHEMA", f"events/{DEV}/2026-12.jsonl", 5)
    ]

    # Step 4: the rebuild quarantines the file from the damaged line on (8.3 rule 9)...
    conn = ca.connect()
    rebuilt = rb.update_cache(conn, layout(tmp_path).events_root)
    assert rebuilt.bad_lines == 1
    ((ref, detail),) = conn.execute("SELECT ref, detail FROM issues WHERE kind = 'bad_line'")
    assert ref == f"{DEV}/2026-12.jsonl" and detail.startswith("line 5: E_SCHEMA")

    # ...and folds the rest: lines 1-4 of December plus the whole January file.
    kept = [*range(1, 5), *range(9, 13)]
    expected: dict[str, int] = {}
    for seq in kept:
        expected[review(seq, T_DEC).card] = expected.get(review(seq, T_DEC).card, 0) + 1
    assert reps_by_card(conn) == expected

    # The digest is that of a log in which the lost lines never existed.
    clean = tmp_path / "clean" / "events" / DEV
    clean.mkdir(parents=True)
    (clean / "2026-12.jsonl").write_bytes(b"".join(lines[:4]))
    (clean / "2027-01.jsonl").write_bytes(
        (layout(tmp_path).events_dir(DEV) / "2027-01.jsonl").read_bytes()
    )
    assert rebuilt.digest == rb.rebuild_digest(clean.parent)
