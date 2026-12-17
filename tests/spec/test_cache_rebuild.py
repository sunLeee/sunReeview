"""Spec tests for the SQLite cache and the rebuild (contract 8.2, 8.3, 8.5, 9.4; T23).

The fixture is the synthetic records folder of ``tests/fixtures/make_records.py``: two normal
devices with concurrent answers, ``ts`` ties, undo, ``bs`` and ``lk`` side effects, a month
change and ``.p2`` files, plus an import device. Random inputs use fixed seeds.
"""

from __future__ import annotations

import hashlib
import random
import shutil
import sqlite3
from pathlib import Path

import pytest
from _cache_helpers import (
    CARD,
    DAY1,
    DEV_A,
    DEV_B,
    DEV_I,
    NOTE,
    RECORDS,
    SIB,
    T0,
    append,
    cfg,
    copy_records,
    full_digest,
    load_maker,
    memory_cache,
    put,
    rev,
    tag,
    undo,
)

from sunreeview import events as ev
from sunreeview.ids import Aliases
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import rebuild as rb

ROOT = RECORDS / "events"


def fold_of(events_root: Path, aliases: Aliases | None = None) -> fo.State:
    """Fold the files with the fold alone (no cache), the reference of these tests."""
    pairs = []
    for f in rb.list_event_files(events_root):
        for raw in f.path.read_bytes().split(b"\n")[:-1]:
            pairs.append((f.device, rb.parse_stored_line(raw, f.device)))
    return fo.fold(pairs, aliases)


# ---------------------------------------------------------------------------
# The fixture itself
# ---------------------------------------------------------------------------


def test_fixture_is_reproducible_from_the_script(tmp_path: Path) -> None:
    out = load_maker().build_records(tmp_path / "again")
    mine = {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    kept = {
        p.relative_to(RECORDS).as_posix(): p.read_bytes() for p in RECORDS.rglob("*") if p.is_file()
    }
    assert mine == kept
    assert any(".p2." in name for name in kept)  # a part rollover
    assert {"d-laptopaaaa22", "d-phonebbbb222", "i-importzzzz22"} == {n.split("/")[1] for n in kept}


# ---------------------------------------------------------------------------
# Rebuild equals the fold, and is deterministic (8.3 rule 1, L2)
# ---------------------------------------------------------------------------


def test_cache_digest_equals_the_digest_of_the_fold() -> None:
    conn, report = memory_cache(ROOT)
    state = fold_of(ROOT)
    assert report.mode == "full" and report.refolded
    assert report.digest == ca.cache_digest(conn) == fo.digest(state)
    assert ca.digest_lines(conn) == fo.dump_lines(state)
    assert ca.get_meta(conn, "digest") == report.digest


def test_T23_two_consecutive_full_rebuilds_give_the_same_digest() -> None:
    conn = ca.connect()
    first = rb.update_cache(conn, ROOT, full=True)
    second = rb.update_cache(conn, ROOT, full=True)
    assert first.digest == second.digest
    assert first.mode == second.mode == "full"


def test_T23_deleting_the_cache_and_rebuilding_gives_the_same_digest(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite"
    conn = ca.connect(path)
    first = rb.update_cache(conn, ROOT)
    conn.close()
    path.unlink()
    conn = ca.connect(path)
    again = rb.update_cache(conn, ROOT)
    conn.close()
    assert again.mode == "full" and again.digest == first.digest


def test_a_second_update_without_changes_reads_nothing_and_keeps_the_digest() -> None:
    conn, first = memory_cache(ROOT)
    again = rb.update_cache(conn, ROOT)
    assert again.mode == "unchanged" and not again.refolded
    assert (again.lines_read, again.bytes_read, again.new_events) == (0, 0, 0)
    assert again.digest == first.digest


def test_a_cache_file_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite"
    conn = ca.connect(path)
    first = rb.update_cache(conn, ROOT)
    conn.close()
    conn = ca.connect(path)
    again = rb.update_cache(conn, ROOT)
    conn.close()
    assert again.mode == "unchanged" and again.digest == first.digest


def test_cache_of_another_schema_version_is_thrown_away(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite"
    conn = ca.connect(path)
    first = rb.update_cache(conn, ROOT)
    conn.execute(f"PRAGMA user_version = {ca.SCHEMA_VERSION + 1}")
    again = rb.update_cache(conn, ROOT)
    conn.close()
    assert again.mode == "full" and again.digest == first.digest


# ---------------------------------------------------------------------------
# Integer card ids (8.3 rules 2 and 3, M2)
# ---------------------------------------------------------------------------


def card_ids(conn: sqlite3.Connection) -> dict[str, int]:
    return {k: i for i, k in conn.execute("SELECT card_id, card_key FROM cards")}


def test_card_ids_after_a_full_rebuild_are_ranks_in_sorted_card_keys() -> None:
    conn, _ = memory_cache(ROOT)
    ids = card_ids(conn)
    assert ids == {key: rank for rank, key in enumerate(sorted(ids), start=1)}
    assert len(ids) == 12


def test_deck_cards_enter_the_id_ranking_but_not_the_digest() -> None:
    base_conn, base = memory_cache(ROOT)
    extra = "a" * 16 + "-t00000000"
    conn, with_deck = memory_cache(ROOT, deck_cards=[extra])
    ids = card_ids(conn)
    assert ids[extra] == 1  # sorts first
    assert ids != card_ids(base_conn)
    assert with_deck.digest == base.digest
    assert conn.execute("SELECT has_state FROM cards WHERE card_key = ?", (extra,)).fetchone() == (
        0,
    )


def test_incremental_update_keeps_ids_and_a_full_rebuild_renumbers(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    before = card_ids(conn)
    newcard = "a" * 16 + "-t00000000"  # sorts before every other card
    last = ev.parse_line(
        (root / DEV_FIX_A / "2026-12.p2.jsonl").read_bytes().split(b"\n")[-2], device_id=DEV_FIX_A
    )
    append(
        root,
        DEV_FIX_A,
        "2026-12.p2.jsonl",
        [rev(last.seq + 1, last.ts + 1000, card=newcard, pe=None)],
    )
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental" and report.cards_written == 1
    after = card_ids(conn)
    assert {k: v for k, v in after.items() if k != newcard} == before  # no renumbering
    assert after[newcard] == max(before.values()) + 1
    rb.update_cache(conn, root, full=True)
    final = card_ids(conn)
    assert final == {key: rank for rank, key in enumerate(sorted(final), start=1)}
    assert final[newcard] == 1


DEV_FIX_A = "d-laptopaaaa22"
DEV_FIX_B = "d-phonebbbb222"


def test_the_order_of_cards_does_not_depend_on_the_integer_ids() -> None:
    conn, _ = memory_cache(ROOT)
    day = "2026-12-01"
    want = sorted(
        card_ids(conn),
        key=lambda k: (
            int.from_bytes(hashlib.sha256((k + day).encode()).digest()[:8], "big") >> 1,
            k,
        ),
    )
    assert ca.card_order(conn, day) == want
    assert ca.card_order(conn, "2026-12-02") != want  # another day, another order
    # A second cache with other ids (deck cards shift the ranks) gives the same order.
    other, _ = memory_cache(ROOT, deck_cards=["a" * 16 + "-t00000000"])
    assert [k for k in ca.card_order(other, day) if k in want] == want
    assert ca.card_seed(CARD, day) == ca.card_seed(CARD, day)
    assert ca.card_seed(CARD, day) != ca.card_seed(SIB, day)


def test_card_seed_is_the_first_63_bits_of_sha256_of_card_key_and_day() -> None:
    raw = hashlib.sha256((CARD + DAY1).encode("utf-8")).digest()
    assert ca.card_seed(CARD, DAY1) == int.from_bytes(raw[:8], "big") >> 1


# ---------------------------------------------------------------------------
# SQLite: deterministic functions and transact()
# ---------------------------------------------------------------------------


def test_deterministic_functions_are_registered_and_used_in_an_index() -> None:
    conn, _ = memory_cache(ROOT)
    assert conn.execute("SELECT sr_note_of(?)", (CARD,)).fetchone() == (NOTE,)
    assert conn.execute("SELECT sr_seed(?, ?)", (CARD, DAY1)).fetchone() == (
        ca.card_seed(CARD, DAY1),
    )


def test_a_function_that_is_not_deterministic_cannot_index_an_expression() -> None:
    """Why ``deterministic=True`` matters: SQLite refuses the other kind in an index."""
    conn = sqlite3.connect(":memory:")
    conn.create_function("sr_plain", 1, lambda x: x)
    conn.create_function("sr_det", 1, lambda x: x, deterministic=True)
    conn.execute("CREATE TABLE t (a)")
    conn.execute("CREATE INDEX ok ON t (sr_det(a))")
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("CREATE INDEX bad ON t (sr_plain(a))")


def test_transact_commits_and_rolls_back() -> None:
    conn = ca.connect()
    conn.execute("CREATE TABLE t (a INTEGER)")
    with ca.transact(conn):
        conn.execute("INSERT INTO t VALUES (1)")
    assert not conn.in_transaction
    with pytest.raises(RuntimeError), ca.transact(conn):
        conn.execute("INSERT INTO t VALUES (2)")
        raise RuntimeError("boom")
    assert not conn.in_transaction
    assert conn.execute("SELECT a FROM t").fetchall() == [(1,)]


def test_transact_nests_with_savepoints() -> None:
    conn = ca.connect()
    conn.execute("CREATE TABLE t (a INTEGER)")
    with ca.transact(conn):
        conn.execute("INSERT INTO t VALUES (1)")
        with pytest.raises(RuntimeError), ca.transact(conn):
            conn.execute("INSERT INTO t VALUES (2)")
            raise RuntimeError("inner")
        conn.execute("INSERT INTO t VALUES (3)")
    assert conn.execute("SELECT a FROM t ORDER BY a").fetchall() == [(1,), (3,)]


# ---------------------------------------------------------------------------
# T23: incremental cache equals a full rebuild (8.5 rules 1 and 6)
# ---------------------------------------------------------------------------


def split_in_chunks(data: bytes, rng: random.Random) -> list[bytes]:
    """Cut file bytes into 1 to 3 pieces at line ends."""
    lines = data.split(b"\n")[:-1]
    pieces = rng.randint(1, min(3, len(lines))) if lines else 1
    cuts = sorted(rng.sample(range(1, len(lines)), pieces - 1)) if pieces > 1 else []
    bounds = [0, *cuts, len(lines)]
    return [
        b"".join(line + b"\n" for line in lines[a:b])
        for a, b in zip(bounds, bounds[1:], strict=False)
    ]


def test_T23_incremental_cache_equals_full_rebuild_for_100_random_arrival_orders(
    tmp_path: Path,
) -> None:
    files = [(f.device, f.name, f.path.read_bytes()) for f in rb.list_event_files(ROOT)]
    want = full_digest(ROOT)
    rng = random.Random(23)
    seen: set[str] = set()
    fallbacks = 0
    for trial in range(100):
        dst = tmp_path / f"t{trial}" / "events"
        queues = [
            [(dev, name, chunk) for chunk in split_in_chunks(data, rng)]
            for dev, name, data in files
        ]
        conn = ca.connect()
        while any(queues):
            live = [q for q in queues if q]
            dev, name, chunk = rng.choice(live).pop(0)  # every file arrives in order
            path = dst / dev / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("ab") as handle:
                handle.write(chunk)
            if rng.random() < 0.6:
                step = rb.update_cache(conn, dst)
                seen.add(step.mode)
                fallbacks += step.fallback_full
        final = rb.update_cache(conn, dst)
        seen.add(final.mode)
        fallbacks += final.fallback_full
        assert final.digest == want, f"trial {trial}"
        assert ca.cache_digest(conn) == want
        shutil.rmtree(tmp_path / f"t{trial}")
    assert {"full", "incremental"} <= seen  # the incremental path really ran
    assert fallbacks == 0  # append-only arrival never needs the full-rebuild fallback


def test_T07_two_devices_answering_the_same_card_give_one_digest_in_both_arrival_orders(
    tmp_path: Path,
) -> None:
    a = [
        rev(
            8,
            T0,
            rating=3,
            after=ev.After(ty=2, qu=2, due=DAY1, ivl=1, fac=0, left=0, s=1.0, d=2.0),
        )
    ]
    b = [
        rev(3, T0, rating=1, after=ev.After(ty=3, qu=1, due=1, ivl=1, fac=0, left=0, s=0.5, d=5.0)),
        undo(4, T0 + 400, 3),
    ]
    # B has seq 1 and 2 as cfg lines so that seq 3 and 4 exist; A needs seq 1..7 before seq 8.
    b_full = [cfg(1, T0 - 2), cfg(2, T0 - 1, key="rollover", val=4), *b]
    a_full = [cfg(i, T0 - 20 + i, key="rollover", val=i % 24) for i in range(1, 8)] + a
    digests = []
    for order in ((DEV_A, DEV_B), (DEV_B, DEV_A)):
        root = tmp_path / "-".join(order) / "events"
        conn = ca.connect()
        for dev in order:
            put(root, dev, "2026-12.jsonl", a_full if dev == DEV_A else b_full)
            rb.update_cache(conn, root)
        digests.append(ca.cache_digest(conn))
    assert digests[0] == digests[1] == full_digest(tmp_path / f"{DEV_A}-{DEV_B}" / "events")
    conn = ca.connect()
    rb.update_cache(conn, tmp_path / f"{DEV_A}-{DEV_B}" / "events")
    # B3 is undone, so A8 decides and counts once (7.4).
    assert conn.execute("SELECT reps FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (1,)


def test_T12_splitting_a_month_into_parts_does_not_change_the_digest(tmp_path: Path) -> None:
    merged = tmp_path / "merged" / "events"
    for f in rb.list_event_files(ROOT):
        month = f.name.split(".")[0]
        target = merged / f.device / f"{month}.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("ab") as handle:
            handle.write(f.path.read_bytes())
    assert len(list(merged.rglob("*.jsonl"))) < len(list(ROOT.rglob("*.jsonl")))
    assert full_digest(merged) == full_digest(ROOT)


# ---------------------------------------------------------------------------
# Incremental update reads only the new lines (8.3 rule 4)
# ---------------------------------------------------------------------------


def last_line(path: Path) -> ev.Event | ev.UnknownEvent:
    return ev.parse_line(path.read_bytes().split(b"\n")[-2], device_id=path.parent.name)


def test_incremental_update_parses_only_the_new_lines(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, first = memory_cache(root)
    path = root / DEV_FIX_A / "2026-12.p2.jsonl"
    prev = last_line(path)
    new = [rev(prev.seq + 1, prev.ts + 5), rev(prev.seq + 2, prev.ts + 6, card=SIB)]
    append(root, DEV_FIX_A, "2026-12.p2.jsonl", new)
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental" and not report.fallback_full
    assert (report.files_read, report.lines_read, report.new_events) == (1, 2, 2)
    assert report.bytes_read == len(path.read_bytes()) - (path.stat().st_size - report.bytes_read)
    assert report.digest != first.digest
    # The result is what a rebuild from scratch gives.
    assert report.digest == full_digest(root)
    assert ca.cache_digest(conn) == report.digest


def test_incremental_update_does_not_run_the_parser_on_old_lines_of_other_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    prev = last_line(root / DEV_FIX_B / "2026-12.p2.jsonl")
    append(root, DEV_FIX_B, "2026-12.p2.jsonl", [rev(prev.seq + 1, prev.ts + 5)])
    read: list[str] = []
    real = Path.read_bytes

    def spy(self: Path) -> bytes:
        read.append(self.name)
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", spy)
    rb.update_cache(conn, root)
    # Every file is read once for the prefix hash; no file is parsed twice.
    assert sorted(read) == sorted(f.name for f in rb.list_event_files(root))


def test_a_new_file_of_a_known_device_is_read_whole(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    prev = last_line(root / DEV_FIX_A / "2026-12.p2.jsonl")
    put(root, DEV_FIX_A, "2027-01.jsonl", [rev(prev.seq + 1, prev.ts + 40 * 86_400_000)])
    report = rb.update_cache(conn, root)
    assert (report.mode, report.files_read, report.lines_read) == ("incremental", 1, 1)
    assert report.digest == full_digest(root)


def test_affected_cards_only_are_written(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    prev = last_line(root / DEV_FIX_A / "2026-12.p2.jsonl")
    append(root, DEV_FIX_A, "2026-12.p2.jsonl", [tag(prev.seq + 1, prev.ts + 5, NOTE, True)])
    report = rb.update_cache(conn, root)
    assert report.cards_written == 0  # a tag is no card register
    append(root, DEV_FIX_A, "2026-12.p2.jsonl", [rev(prev.seq + 2, prev.ts + 9)])
    report = rb.update_cache(conn, root)
    assert report.cards_written == 1


def test_a_late_event_that_sorts_before_old_ones_gives_the_same_digest(tmp_path: Path) -> None:
    """The new line sorts before lines already folded (8.3 rule 5): the card is folded again."""
    root = tmp_path / "events"
    put(
        root,
        DEV_A,
        "2026-12.jsonl",
        [
            rev(
                1,
                T0 + 100,
                after=ev.After(ty=2, qu=2, due=DAY1, ivl=1, fac=0, left=0, s=1.0, d=1.0),
            )
        ],
    )
    conn, first = memory_cache(root)
    put(
        root,
        DEV_B,
        "2026-12.jsonl",
        [rev(1, T0, after=ev.After(ty=3, qu=1, due=5, ivl=1, fac=0, left=0, s=9.0, d=9.0))],
    )
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental" and report.digest == full_digest(root)
    sched = conn.execute("SELECT sched FROM cards WHERE card_key = ?", (CARD,)).fetchone()[0]
    assert '"s":1.0' in sched  # the later line (device A at T0+100) still decides
    assert conn.execute("SELECT reps FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (2,)
    assert report.digest != first.digest


# ---------------------------------------------------------------------------
# A change without a new valid line still reaches the cache
# ---------------------------------------------------------------------------


def test_a_bad_line_that_is_the_only_change_is_recorded_and_later_cleared(tmp_path: Path) -> None:
    root = tmp_path / "events"
    path = put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    conn, first = memory_cache(root)
    assert conn.execute("SELECT count(*) FROM issues WHERE kind = 'bad_line'").fetchone() == (0,)
    good_size = path.stat().st_size
    with path.open("ab") as handle:
        handle.write(b"{not json}\n")  # a complete line that is no event
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental" and report.new_events == 0
    assert report.bad_lines == 1
    ((ref, detail),) = conn.execute("SELECT ref, detail FROM issues WHERE kind = 'bad_line'")
    assert ref == f"{DEV_A}/2026-12.jsonl" and detail.startswith("line 3:")
    assert report.digest == first.digest  # no state changed
    # The same file again: nothing to do.
    assert rb.update_cache(conn, root).mode == "unchanged"
    # The line is repaired in place by the writer's own cut and a real line: the issue goes away.
    path.write_bytes(path.read_bytes()[:good_size])
    cleared = rb.update_cache(conn, root)
    assert cleared.mode == "incremental" and cleared.bad_lines == 0
    assert conn.execute("SELECT count(*) FROM issues WHERE kind = 'bad_line'").fetchone() == (0,)


def test_a_changed_deck_alone_rewrites_the_deck_only_cards_and_the_deck_hash(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    conn, first = memory_cache(root)
    before = ca.get_meta(conn, "deck_sha")
    extra = "a" * 16 + "-t00000000"
    report = rb.update_cache(conn, root, deck_cards=[extra, CARD])
    assert report.mode == "incremental" and report.new_events == 0
    assert ca.get_meta(conn, "deck_sha") != before
    assert conn.execute("SELECT has_state FROM cards WHERE card_key = ?", (extra,)).fetchone() == (
        0,
    )
    assert conn.execute("SELECT has_state FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (
        1,
    )
    assert report.digest == first.digest  # deck-only cards are not in the digest
    # The card leaves the deck again: its deck-only row goes, the answered card stays.
    again = rb.update_cache(conn, root, deck_cards=[])
    assert again.mode == "incremental"
    assert conn.execute("SELECT card_key FROM cards").fetchall() == [(CARD,)]
    assert rb.update_cache(conn, root, deck_cards=[]).mode == "unchanged"


def test_a_cache_without_a_stored_digest_is_not_trusted_and_is_rebuilt(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, first = memory_cache(root)
    conn.execute("DELETE FROM meta WHERE key = 'digest'")  # an unfinished database
    assert conn.execute("SELECT count(*) FROM files").fetchone()[0] > 0
    report = rb.update_cache(conn, root)
    assert report.mode == "full"
    assert report.digest == first.digest == full_digest(root)
    assert ca.get_meta(conn, "digest") == report.digest


# ---------------------------------------------------------------------------
# A rewritten file: the prefix does not match (8.3 rule 4, B12)
# ---------------------------------------------------------------------------


def test_a_file_that_was_written_back_triggers_a_full_rebuild(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, first = memory_cache(root)
    path = root / DEV_FIX_A / "2026-12.jsonl"
    lines = path.read_bytes().split(b"\n")[:-1]
    path.write_bytes(b"".join(line + b"\n" for line in lines[:-3]))  # reverted to an older state
    report = rb.update_cache(conn, root)
    assert report.mode == "full" and report.fallback_full
    assert report.digest == full_digest(root) != first.digest
    assert ca.cache_digest(conn) == report.digest


def test_same_size_but_other_bytes_is_a_prefix_mismatch(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, first = memory_cache(root)
    path = root / DEV_FIX_B / "2026-11.jsonl"
    data = path.read_bytes()
    changed = data.replace(b'"val":"0.1.0"', b'"val":"0.1.1"', 1)
    assert changed != data and len(changed) == len(data)
    path.write_bytes(changed)
    report = rb.update_cache(conn, root)
    assert report.fallback_full and report.mode == "full"
    assert report.digest == full_digest(root)
    assert report.digest != first.digest


def test_a_file_that_disappeared_triggers_a_full_rebuild(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, first = memory_cache(root)
    (root / DEV_FIX_B / "2026-12.p2.jsonl").unlink()
    report = rb.update_cache(conn, root)
    assert report.fallback_full and report.digest == full_digest(root) != first.digest


def test_the_stored_prefix_hash_is_the_sha256_of_the_consumed_bytes(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    rows = conn.execute("SELECT device, name, size, prefix_sha256, lines FROM files").fetchall()
    assert len(rows) == 7
    for dev, name, size, sha, lines in rows:
        data = (root / dev / name).read_bytes()
        assert size == len(data) and sha == hashlib.sha256(data[:size]).hexdigest()
        assert lines == data.count(b"\n")


def test_a_failed_digest_check_falls_back_to_a_full_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B9: if the tables do not dump to the digest of the fold, rebuild from scratch."""
    root = copy_records(tmp_path) / "events"
    conn, _ = memory_cache(root)
    prev = last_line(root / DEV_FIX_A / "2026-12.p2.jsonl")
    append(root, DEV_FIX_A, "2026-12.p2.jsonl", [rev(prev.seq + 1, prev.ts + 5)])
    real = ca.cache_digest
    calls = {"n": 0}

    def flaky(c: sqlite3.Connection) -> str:
        calls["n"] += 1
        return "0" * 64 if calls["n"] == 1 else real(c)

    monkeypatch.setattr(ca, "cache_digest", flaky)
    report = rb.update_cache(conn, root, check=True)
    assert report.mode == "full" and report.fallback_full
    assert report.digest == full_digest(root)


def test_a_rebuild_that_never_matches_the_fold_is_reported_as_a_bug(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = copy_records(tmp_path) / "events"
    monkeypatch.setattr(ca, "cache_digest", lambda c: "0" * 64)
    with pytest.raises(rb.CacheMismatchError):
        rb.update_cache(ca.connect(), root)


# ---------------------------------------------------------------------------
# Truncated and broken lines (T11, 8.3 rules 7 and 9, B10)
# ---------------------------------------------------------------------------


def test_T11_a_truncated_last_line_is_ignored_and_picked_up_when_completed(tmp_path: Path) -> None:
    root = tmp_path / "events"
    first = rev(1, T0)
    second = rev(2, T0 + 1, card=SIB)
    path = put(root, DEV_A, "2026-12.jsonl", [first])
    whole = ev.serialize_line(second, device_id=DEV_A)
    with path.open("ab") as handle:
        handle.write(whole[:40])  # a crash in the middle of the next line
    conn, report = memory_cache(root)
    assert report.new_events == 1 and report.bad_lines == 0
    assert conn.execute("SELECT count(*) FROM events").fetchone() == (1,)
    stored = conn.execute("SELECT size FROM files").fetchone()[0]
    assert stored == len(ev.serialize_line(first, device_id=DEV_A))
    # The writer cuts the tail and appends the whole line; the stored prefix still matches.
    path.write_bytes(lines_prefix(path, stored) + whole)
    again = rb.update_cache(conn, root)
    assert again.mode == "incremental" and again.lines_read == 1 and not again.fallback_full
    assert again.digest == full_digest(root)


def lines_prefix(path: Path, size: int) -> bytes:
    return path.read_bytes()[:size]


def test_a_broken_line_in_the_middle_leaves_out_the_rest_of_that_file(tmp_path: Path) -> None:
    root = tmp_path / "events"
    path = put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1), rev(3, T0 + 2, card=SIB)])
    put(root, DEV_B, "2026-12.jsonl", [rev(1, T0 + 9, card=SIB)])
    good, bad_tail = path.read_bytes().split(b"\n", 2)[0:2], path.read_bytes().split(b"\n", 2)[2]
    path.write_bytes(good[0] + b"\n" + b"{not json}\n" + bad_tail)
    conn, report = memory_cache(root)
    assert report.bad_lines == 1
    assert conn.execute("SELECT count(*) FROM events WHERE device = ?", (DEV_A,)).fetchone() == (1,)
    ((ref, detail),) = conn.execute("SELECT ref, detail FROM issues WHERE kind = 'bad_line'")
    assert ref == f"{DEV_A}/2026-12.jsonl" and detail.startswith("line 2: E_SCHEMA")
    # The digest is that of a log where those lines never existed.
    clean = tmp_path / "clean" / "events"
    put(clean, DEV_A, "2026-12.jsonl", [cfg(1, T0)])
    put(clean, DEV_B, "2026-12.jsonl", [rev(1, T0 + 9, card=SIB)])
    assert report.digest == full_digest(clean)
    # Asking again changes nothing and does not pile up issues.
    again = rb.update_cache(conn, root)
    assert again.mode == "unchanged" and again.bad_lines == 1
    assert conn.execute("SELECT count(*) FROM issues WHERE kind = 'bad_line'").fetchone() == (1,)


def test_a_broken_line_that_is_later_repaired_is_read_incrementally(tmp_path: Path) -> None:
    root = tmp_path / "events"
    path = put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0)])
    good = ev.serialize_line(rev(2, T0 + 1), device_id=DEV_A)
    with path.open("ab") as handle:
        handle.write(b"{broken\n")
    conn, report = memory_cache(root)
    assert report.bad_lines == 1
    path.write_bytes(lines_prefix(path, len(ev.serialize_line(cfg(1, T0), device_id=DEV_A))) + good)
    again = rb.update_cache(conn, root)
    assert again.bad_lines == 0 and again.mode == "incremental"
    assert conn.execute("SELECT count(*) FROM issues WHERE kind = 'bad_line'").fetchone() == (0,)
    assert again.digest == full_digest(root)


def test_a_newer_event_version_stops_the_rebuild_and_leaves_the_cache_alone(tmp_path: Path) -> None:
    root = copy_records(tmp_path) / "events"
    conn, first = memory_cache(root)
    path = root / DEV_FIX_A / "2026-12.p2.jsonl"
    prev = last_line(path)
    newer = (
        f'{{"v":2,"seq":{prev.seq + 1},"ts":{prev.ts + 1},"k":"cfg","key":"app","scope":"all",'
        f'"val":"9.9.9"}}\n'
    ).encode()
    with path.open("ab") as handle:
        handle.write(newer)
    with pytest.raises(rb.AppUpdateNeeded) as info:
        rb.update_cache(conn, root)
    assert info.value.line_no == path.read_bytes().count(b"\n")
    assert "app update needed" in str(info.value)
    # Nothing was changed: the old digest is still stored and the tables still match it.
    assert ca.get_meta(conn, "digest") == first.digest == ca.cache_digest(conn)
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 95


def test_unknown_ovr_ops_cfg_keys_and_kinds_are_skipped_and_counted(tmp_path: Path) -> None:
    root = tmp_path / "events"
    path = put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    extra = [
        f'{{"v":1,"seq":3,"ts":{T0 + 2},"k":"ovr","op":"future","tgt":"{CARD}","val":1}}',
        f'{{"v":1,"seq":4,"ts":{T0 + 3},"k":"cfg","key":"future_key","scope":"all","val":1}}',
        f'{{"v":1,"seq":5,"ts":{T0 + 4},"k":"zzz","what":1}}',
    ]
    with path.open("ab") as handle:
        handle.write(("\n".join(extra) + "\n").encode())
    conn, report = memory_cache(root)
    assert report.unknown_skipped == 3 and report.bad_lines == 0
    assert conn.execute("SELECT detail FROM issues WHERE kind = 'unknown_skipped'").fetchone() == (
        "3",
    )
    clean = tmp_path / "clean" / "events"
    put(clean, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    assert report.digest == full_digest(clean)  # skipped lines do not change the state


# ---------------------------------------------------------------------------
# Same key, other content (T14) and undo (T10) through the cache
# ---------------------------------------------------------------------------


def test_T14_same_device_and_seq_with_other_content_leaves_both_out_and_reports(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [rev(1, T0, rating=3), cfg(2, T0 + 1)])
    # The same (device, seq) in a second file of the same device with other content.
    put(root, DEV_A, "2027-01.jsonl", [rev(1, T0 + 5, rating=1)])
    conn, report = memory_cache(root)
    assert report.integrity_errors == 1
    assert conn.execute("SELECT ref FROM issues WHERE kind = 'integrity'").fetchall() == [
        (f"{DEV_A}:1",)
    ]
    assert conn.execute("SELECT count(*) FROM cards").fetchone() == (0,)  # no card state
    assert conn.execute("SELECT count(*) FROM deck_day").fetchone() == (0,)
    # An exact duplicate line counts once.
    dup = tmp_path / "dup" / "events"
    put(dup, DEV_A, "2026-12.jsonl", [rev(1, T0)])
    put(dup, DEV_A, "2027-01.jsonl", [rev(1, T0)])
    c2, r2 = memory_cache(dup)
    assert r2.integrity_errors == 0
    assert c2.execute("SELECT reps FROM cards").fetchone() == (1,)


def test_T10_undo_restores_counters_bs_lk_and_sched(tmp_path: Path) -> None:
    root = tmp_path / "events"
    answer = rev(2, T0 + 1, bs=("t5d0e77b2",), lk=2, fq="new")
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), answer, undo(3, T0 + 2, 2)])
    conn, report = memory_cache(root)
    assert conn.execute("SELECT count(*) FROM deck_day").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM tags").fetchone() == (0,)  # no leech tag
    assert conn.execute("SELECT count(*) FROM cards").fetchone() == (0,)  # no sched, bury, susp
    bare = tmp_path / "bare" / "events"
    put(bare, DEV_A, "2026-12.jsonl", [cfg(1, T0)])
    assert report.digest == full_digest(bare)
    # Without the undo line everything is there.
    without = tmp_path / "without" / "events"
    put(without, DEV_A, "2026-12.jsonl", [cfg(1, T0), answer])
    c2, _ = memory_cache(without)
    assert c2.execute("SELECT n FROM deck_day WHERE bucket = 'new'").fetchone() == (1,)
    assert c2.execute('SELECT "on" FROM tags WHERE name = ?', ("leech",)).fetchone() == (1,)
    assert c2.execute("SELECT susp FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (1,)
    assert c2.execute("SELECT bury_src FROM cards WHERE card_key = ?", (SIB,)).fetchone() == (
        "sched",
    )


def test_T10_an_undo_that_arrives_later_in_another_update_restores_the_state(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    conn, first = memory_cache(root)
    assert conn.execute("SELECT reps FROM cards").fetchone() == (1,)
    append(root, DEV_A, "2026-12.jsonl", [undo(3, T0 + 2, 2)])
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental"
    assert conn.execute("SELECT count(*) FROM cards").fetchone() == (0,)
    assert report.digest == full_digest(root) != first.digest


def test_T27_concurrent_answers_are_recorded_in_forks_and_both_are_counted(tmp_path: Path) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [rev(1, T0)])
    put(root, DEV_B, "2026-12.jsonl", [rev(1, T0 + 5, pe=None)])
    conn, _ = memory_cache(root)
    assert conn.execute("SELECT card, event, prev FROM forks").fetchall() == [
        (CARD, f"{DEV_B}:1", f"{DEV_A}:1")
    ]
    assert conn.execute("SELECT reps FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (2,)


# ---------------------------------------------------------------------------
# Aliases and the "today" dump (8.4)
# ---------------------------------------------------------------------------


def test_a_changed_alias_table_folds_again_without_reading_files(tmp_path: Path) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [rev(1, T0)])
    conn, first = memory_cache(root)
    moved = "f4ajq7ngxz5k2mrw-t9f3a1c07"
    aliases = Aliases(cards={CARD: moved})
    report = rb.update_cache(conn, root, aliases=aliases)
    assert report.mode == "incremental" and report.refolded and report.lines_read == 0
    assert conn.execute("SELECT card_key FROM cards").fetchall() == [(moved,)]
    assert report.digest != first.digest
    assert report.digest == full_digest(root, aliases=aliases)
    again = rb.update_cache(conn, root, aliases=aliases)
    assert again.mode == "unchanged"


def test_today_dump_of_the_tables_equals_the_dump_of_the_fold() -> None:
    conn, _ = memory_cache(ROOT)
    state = fold_of(ROOT)
    for day in ("2026-11-29", "2026-12-01", "2026-12-03", "2026-12-17"):
        assert ca.today_dump(conn, day) == ca.state_today_dump(state, day)
    assert ca.today_dump(conn, "2026-12-01") != ca.today_dump(conn, "2026-12-17")


def test_effective_bury_depends_on_today_but_the_digest_does_not(tmp_path: Path) -> None:
    root = tmp_path / "events"
    bury = ev.Ovr(seq=1, ts=T0, op="bury", tgt=CARD, val=True, day=DAY1, off=540)
    put(root, DEV_A, "2026-12.jsonl", [bury])
    conn, report = memory_cache(root)
    assert f'["queue","{CARD}","buried-user"]' in ca.today_dump(conn, DAY1)
    assert f'["queue","{CARD}",0]' in ca.today_dump(conn, "2026-12-18")
    assert report.digest == ca.cache_digest(conn)


def test_digest_survives_the_float_round_trip_through_sqlite_text() -> None:
    rng = random.Random(8)
    after = ev.After(
        ty=2,
        qu=2,
        due=DAY1,
        ivl=3,
        fac=0,
        left=0,
        s=rng.random() * 40,
        d=rng.random() * 9,
        dr=0.9,
        dec=0.1542,
        lrt=1_797_471_123,
    )
    pairs = [(DEV_A, rev(1, T0, after=after))]
    state = fo.fold(pairs)
    conn = ca.connect()
    ca.init_schema(conn)
    with ca.transact(conn):
        ca.write_state(conn, state, full=True)
    assert ca.cache_digest(conn) == fo.digest(state)


# ---------------------------------------------------------------------------
# Local part of the sync procedure (9.4)
# ---------------------------------------------------------------------------


def server_view(path: Path) -> dict[str, tuple[int, str]]:
    return {
        p.name: (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in path.iterdir()
        if p.is_file()
    }


def test_plan_upload_sends_only_the_tail_when_the_server_copy_is_a_prefix(tmp_path: Path) -> None:
    root = tmp_path / "events"
    folder = root / DEV_A
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    server = server_view(folder)
    assert rb.plan_upload(folder, server).in_sync
    new = [rev(3, T0 + 2), rev(4, T0 + 3, card=SIB)]
    append(root, DEV_A, "2026-12.jsonl", new)
    plan = rb.plan_upload(folder, server)
    assert plan.diverged == ()
    assert plan.tails == (
        (
            "2026-12.jsonl",
            server["2026-12.jsonl"][0],
            b"".join(ev.serialize_line(e, device_id=DEV_A) for e in new),
        ),
    )
    # A file the server does not have yet is sent whole; nothing is sent twice (idempotent).
    assert rb.plan_upload(folder, {}).tails[0][1] == 0
    assert rb.plan_upload(folder, server_view(folder)).in_sync


def test_plan_upload_detects_a_device_fork_and_a_server_only_file(tmp_path: Path) -> None:
    root = tmp_path / "events"
    folder = root / DEV_A
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    server = server_view(folder)
    # Another install wrote a different line 2 on the same device id.
    other = tmp_path / "other" / "events"
    put(other, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1, rating=1)])
    forked = rb.plan_upload(folder, server_view(other / DEV_A))
    assert forked.diverged == ("2026-12.jsonl",) and forked.tails == ()
    # The server has a file that this device never wrote.
    extra = dict(server)
    extra["2027-01.jsonl"] = (10, "0" * 64)
    assert rb.plan_upload(folder, extra).diverged == ("2027-01.jsonl",)
    # A truncated last local line is never part of a tail.
    with (folder / "2026-12.jsonl").open("ab") as handle:
        handle.write(b'{"v":1,"seq":3')
    assert rb.plan_upload(folder, server).in_sync


def test_receive_remote_file_extends_a_foreign_file_and_the_cache_reads_only_new_lines(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0), rev(2, T0 + 1)])
    conn, _ = memory_cache(root)
    first_bytes = ev.serialize_line(cfg(1, T0), device_id=DEV_B) + ev.serialize_line(
        rev(2, T0 + 2, card=SIB), device_id=DEV_B
    )
    assert rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", first_bytes) == "created"
    report = rb.update_cache(conn, root)
    assert (report.mode, report.lines_read, report.files_read) == ("incremental", 2, 1)
    more = first_bytes + ev.serialize_line(rev(3, T0 + 3, card=SIB), device_id=DEV_B)
    assert (
        rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", more + b'{"v":1') == "extended"
    )
    assert (root / DEV_B / "2026-12.jsonl").read_bytes() == more  # the truncated piece is cut
    report = rb.update_cache(conn, root)
    assert (report.mode, report.lines_read) == ("incremental", 1)
    assert report.digest == full_digest(root)
    assert rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", more) == "unchanged"
    assert not [p for p in (root / DEV_B).iterdir() if p.name.endswith(".tmp")]


def test_receive_remote_file_replacing_with_other_bytes_rebuilds_the_cache(tmp_path: Path) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [cfg(1, T0)])
    old = ev.serialize_line(rev(1, T0 + 1), device_id=DEV_B)
    rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", old)
    conn, _ = memory_cache(root)
    new = ev.serialize_line(rev(1, T0 + 1, rating=1), device_id=DEV_B)
    assert new != old
    assert rb.receive_remote_file(root, DEV_A, DEV_B, "2026-12.jsonl", new) == "replaced"
    report = rb.update_cache(conn, root)
    assert report.mode == "full" and report.fallback_full
    assert report.digest == full_digest(root)


def test_receive_remote_file_never_touches_the_own_device_or_bad_names(tmp_path: Path) -> None:
    root = tmp_path / "events"
    with pytest.raises(ev.EventError) as own:
        rb.receive_remote_file(root, DEV_A, DEV_A, "2026-12.jsonl", b"")
    assert own.value.code == "E_PATH"
    with pytest.raises(ev.EventError):
        rb.receive_remote_file(root, DEV_A, DEV_B, "../2026-12.jsonl", b"")
    with pytest.raises(ev.EventError):
        rb.receive_remote_file(root, DEV_A, "d-bad", "2026-12.jsonl", b"")
    with pytest.raises(ev.EventError):
        rb.receive_remote_file(
            root, DEV_I, DEV_B, "2026-12.jsonl", b""
        )  # an import id is no own id
    assert not root.exists()
