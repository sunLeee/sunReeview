"""Spec tests for the incremental fold of the cache (contract 8.3 rule 5, 8.5 rule 6; T23).

The reference is ``_ref_fold.ref_fold``, a literal transcription of the 7.3 pseudocode that
shares no fold code with the cache. The cache side runs ``update_cache`` on files that grow in
random slices, so the incremental path is the one under test: new lines refold only the
register groups they touch. Random inputs use hypothesis with ``derandomize=True``.
"""

from __future__ import annotations

import dataclasses
import random
import tempfile
from pathlib import Path
from typing import Any

import pytest
from _cache_helpers import CARD, DECK, DEV_A, DEV_B, NOTE, SIB, T0, append, cfg, put, tag, undo
from _cache_helpers import rev as frev
from _fold_helpers import CARD2, NOTE2, event_sets, susp
from _ref_fold import ref_fold
from hypothesis import given, settings
from hypothesis import strategies as st

from sunreeview import events as ev
from sunreeview.ids import Aliases
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import incremental as inc
from sunreeview.store import rebuild as rb

HYP = settings(derandomize=True, database=None, max_examples=100, deadline=None)

ALIAS_CHOICES = (
    Aliases.empty(),
    Aliases(notes={NOTE2: NOTE}),
    Aliases(cards={SIB: CARD2}),
)


def _shift(e: Any) -> Any:
    """Move the small ``ts`` of the generator above the lower bound of 6.2."""
    return dataclasses.replace(e, ts=e.ts + T0)


def reference(root: Path, aliases: Aliases) -> tuple[fo.State, set[tuple[str, int]]]:
    """Parse the files and fold them with the literal pseudocode."""
    pairs = []
    for f in rb.list_event_files(root):
        for raw in f.path.read_bytes().split(b"\n")[:-1]:
            pairs.append((f.device, ev.parse_line(raw, device_id=f.device, strict=False)))
    return ref_fold(pairs, aliases)


def build_chunks(items: list[tuple[str, Any]], rng: random.Random) -> list[tuple[str, str, bytes]]:
    """Cut the event set into file slices that arrive one after another.

    Each device gets a main file and a ``.p2`` part. A conflicting duplicate and an exact
    duplicate of a device-A line go to a third file (the integrity case, T14). Slices of one
    file keep their order; the files arrive interleaved at random.
    """
    per_dev: dict[str, list[Any]] = {}
    for dev, e in items:
        per_dev.setdefault(dev, []).append(_shift(e))
    queues: list[list[tuple[str, str, bytes]]] = []
    for dev, events in sorted(per_dev.items()):
        cut = rng.randint(0, len(events))
        files = {"2026-12.jsonl": events[:cut], "2026-12.p2.jsonl": events[cut:]}
        if dev == DEV_A and len(events) >= 2 and rng.random() < 0.4:
            dup_conflict = dataclasses.replace(events[0], ts=events[0].ts + 7)
            files["2027-01.jsonl"] = [dup_conflict, events[1]]
        for name, evs in files.items():
            if not evs:
                continue
            lines = [ev.serialize_line(e, device_id=dev) for e in evs]
            pieces = rng.randint(1, min(3, len(lines)))
            cuts = sorted(rng.sample(range(1, len(lines)), pieces - 1)) if pieces > 1 else []
            bounds = [0, *cuts, len(lines)]
            queues.append(
                [
                    (dev, name, b"".join(lines[a:b]))
                    for a, b in zip(bounds, bounds[1:], strict=False)
                ]
            )
    out: list[tuple[str, str, bytes]] = []
    while any(queues):
        out.append(rng.choice([q for q in queues if q]).pop(0))
    return out


def run_arrivals(items: list[tuple[str, Any]], seed: int, root: Path) -> list[str]:
    """Let the files grow slice by slice, update the cache, and report every disagreement."""
    rng = random.Random(seed)
    conn = ca.connect()
    aliases = rng.choice(ALIAS_CHOICES)
    problems: list[str] = []
    steps = build_chunks(items, rng)
    for i, (dev, name, chunk) in enumerate(steps):
        path = root / dev / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab") as handle:
            handle.write(chunk)
        if rng.random() < 0.3 and i != len(steps) - 1:
            continue  # several slices arrive between two updates
        if rng.random() < 0.15:
            aliases = rng.choice(ALIAS_CHOICES)
        report = rb.update_cache(conn, root, aliases=aliases)
        state, poisoned = reference(root, aliases)
        if report.digest != fo.digest(state):
            problems.append(f"step {i}: digest differs from the pseudocode")
        if ca.digest_lines(conn) != fo.dump_lines(state):
            problems.append(f"step {i}: table dump differs from the pseudocode")
        forks = set(conn.execute("SELECT card, event, prev FROM forks"))
        if forks != {(f.card, f.event, f.prev) for f in state.forks}:
            problems.append(f"step {i}: forks differ from the pseudocode")
        integrity = {r for (r,) in conn.execute("SELECT ref FROM issues WHERE kind='integrity'")}
        if integrity != {f"{d}:{s}" for d, s in poisoned}:
            problems.append(f"step {i}: integrity errors differ from the pseudocode")
    return problems


@HYP
@given(items=event_sets(max_len=14), seed=st.integers(0, 2**31))
def test_T23_incremental_cache_equals_the_literal_pseudocode_in_100_random_arrivals(
    items: list[tuple[str, Any]], seed: int
) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        assert run_arrivals(items, seed, Path(tmp) / "events") == []


def _draw(rng: random.Random) -> list[tuple[str, Any]]:
    """A larger history made without hypothesis: three devices, many cards and undos."""
    cards = (CARD, SIB, CARD2)
    out: list[tuple[str, Any]] = []
    for dev in (DEV_A, DEV_B):
        ts = 0
        for seq in range(1, 41):
            ts += rng.randint(1, 3)
            card = rng.choice(cards)
            roll = rng.random()
            if roll < 0.6:
                out.append(
                    (
                        dev,
                        frev(
                            seq,
                            ts,
                            card=card,
                            did=rng.choice((DECK, "n5xk2r7tq3ab")),
                            fq=rng.choice(("new", "learn", "day", "review")),
                            lk=rng.choice((None, None, None, 1, 2)),
                            bs=rng.choice((None, ("t5d0e77b2",), ("t9f3a1c07",))),
                        ),
                    )
                )
            elif roll < 0.75:
                out.append((dev, susp(seq, ts, card, rng.random() < 0.5)))
            elif roll < 0.85:
                out.append((dev, cfg(seq, ts, "rollover", "all", rng.choice((3, 4, None)))))
            else:
                out.append(
                    (dev, undo(seq, ts, rng.randint(1, seq - 1)) if seq > 1 else tag(seq, ts))
                )
    return out


def test_T23_a_larger_history_in_random_slices_equals_the_pseudocode() -> None:
    rng = random.Random(2302)
    for trial in range(10):
        with tempfile.TemporaryDirectory() as tmp:
            assert run_arrivals(_draw(rng), trial, Path(tmp) / "events") == []


def test_T23_the_comparison_catches_a_broken_incremental_fold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fold of a group that drops its last line must show up as a disagreement."""
    real = fo.fold_group

    def broken(events: Any, *a: Any, **kw: Any) -> fo.State:
        events = list(events)
        return real(events[:-1] if len(events) > 1 else events, *a, **kw)

    monkeypatch.setattr(fo, "fold_group", broken)
    rng = random.Random(2303)
    found = 0
    for trial in range(10):
        with tempfile.TemporaryDirectory() as tmp:
            found += bool(run_arrivals(_draw(rng), trial, Path(tmp) / "events"))
    assert found >= 8


def test_T23_a_cache_that_skips_the_cancel_diff_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If a later undo does not refold the lines it cancels, the digests differ."""
    monkeypatch.setattr(inc, "_range_diff", lambda old, new: [])
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [frev(1, T0), frev(2, T0 + 1, card=CARD2)])
    conn = ca.connect()
    rb.update_cache(conn, root)
    append(root, DEV_A, "2026-12.jsonl", [undo(3, T0 + 2, 1)])
    report = rb.update_cache(conn, root)
    assert report.digest != rb.rebuild_digest(root)


# ---------------------------------------------------------------------------
# The cost of an update does not grow with the history (8.3 rule 5)
# ---------------------------------------------------------------------------


def _history(root: Path, answers: int) -> None:
    """``answers`` reviews of one card, then one review of another card, on one device."""
    events = [frev(i, T0 + i, did=DECK) for i in range(1, answers + 1)]
    put(root, DEV_A, "2026-12.jsonl", events)


def test_T23_an_update_refolds_only_the_touched_groups_not_the_history(tmp_path: Path) -> None:
    refolded = []
    for n in (20, 200):
        root = tmp_path / f"n{n}" / "events"
        _history(root, n)
        conn = ca.connect()
        rb.update_cache(conn, root)
        # One answer on another card of another note, in another deck and on another day.
        other = frev(n + 1, T0 + n + 1, card=CARD2, did="n5xk2r7tq3ab", day="2026-12-18")
        append(root, DEV_A, "2026-12.jsonl", [other])
        report = rb.update_cache(conn, root)
        assert report.mode == "incremental" and report.lines_read == 1
        refolded.append((report.groups_refolded, report.events_refolded))
        assert report.digest == rb.rebuild_digest(root)
    assert refolded[0] == refolded[1]  # the same work after 20 and after 200 old answers
    assert refolded[0][0] == 2 and refolded[0][1] == 2  # card group and counter group, 1 line each


def test_T23_an_update_never_calls_the_full_fold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "events"
    _history(root, 30)
    conn = ca.connect()
    rb.update_cache(conn, root)

    def refuse(*a: Any, **kw: Any) -> fo.State:
        raise AssertionError("the full fold ran on an incremental update")

    monkeypatch.setattr(fo, "fold", refuse)
    append(root, DEV_A, "2026-12.jsonl", [frev(31, T0 + 31)])
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental" and report.groups_refolded >= 2
    assert conn.execute("SELECT reps FROM cards WHERE card_key = ?", (CARD,)).fetchone() == (31,)


# ---------------------------------------------------------------------------
# Dependencies between groups
# ---------------------------------------------------------------------------


def test_a_sibling_bury_written_by_another_card_is_refolded_with_the_sibling(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [frev(1, T0, card=SIB)])
    conn = ca.connect()
    rb.update_cache(conn, root)
    # A rev on CARD buries SIB (a card with no line of its own in this update).
    append(root, DEV_A, "2026-12.jsonl", [frev(2, T0 + 1, bs=("t5d0e77b2",))])
    report = rb.update_cache(conn, root)
    assert conn.execute("SELECT bury_src FROM cards WHERE card_key = ?", (SIB,)).fetchone() == (
        "sched",
    )
    assert report.digest == rb.rebuild_digest(root)
    # An undo of that answer, in a later update, lifts the bury again.
    append(root, DEV_A, "2026-12.jsonl", [undo(3, T0 + 2, 2)])
    report = rb.update_cache(conn, root)
    assert conn.execute("SELECT bury_src FROM cards WHERE card_key = ?", (SIB,)).fetchone() == (
        None,
    )
    assert report.digest == rb.rebuild_digest(root)


def test_a_conflicting_line_that_arrives_later_removes_the_older_one_from_the_state(
    tmp_path: Path,
) -> None:
    root = tmp_path / "events"
    put(root, DEV_A, "2026-12.jsonl", [frev(1, T0, rating=3)])
    conn = ca.connect()
    rb.update_cache(conn, root)
    assert conn.execute("SELECT reps FROM cards").fetchone() == (1,)
    put(root, DEV_A, "2027-01.jsonl", [frev(1, T0 + 5, rating=1)])
    report = rb.update_cache(conn, root)
    assert report.integrity_errors == 1 and report.mode == "incremental"
    assert conn.execute("SELECT count(*) FROM cards").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM deck_day").fetchone() == (0,)
    assert report.digest == rb.rebuild_digest(root)


def test_an_undo_in_one_update_lifts_lines_of_other_cards_and_notes(tmp_path: Path) -> None:
    root = tmp_path / "events"
    lines = [
        frev(1, T0, card=CARD, lk=2),
        frev(2, T0 + 1, card=CARD2),
        tag(3, T0 + 2, NOTE2, True),
    ]
    put(root, DEV_A, "2026-12.jsonl", lines)
    conn = ca.connect()
    rb.update_cache(conn, root)
    assert conn.execute("SELECT count(*) FROM tags").fetchone() == (2,)
    append(
        root, DEV_A, "2026-12.jsonl", [undo(4, T0 + 9, 1), undo(5, T0 + 10, 2), undo(6, T0 + 11, 3)]
    )
    report = rb.update_cache(conn, root)
    assert report.mode == "incremental"
    assert conn.execute("SELECT count(*) FROM cards").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM tags").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM deck_day").fetchone() == (0,)
    assert report.digest == rb.rebuild_digest(root)
