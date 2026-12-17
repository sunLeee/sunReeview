"""Local verification of a records folder (contract 8.4, 8.5).

``verify(records, level)`` runs the levels up to ``level``:

* **L0 structure**: paths and file names, case collisions, part numbers without a hole, UTF-8,
  LF only, no BOM, line size, file size. Codes ``E_PATH``, ``E_SCHEMA``, ``E_SIZE``.
* **L1 events**: every line against the schema, ``seq`` continuity across months and parts,
  ``ts`` strictly increasing and inside its bounds, duplicate keys, undo targets exist.
  Codes ``E_SEQ``, ``E_TS``, ``E_SCHEMA`` (``E_FORMAT`` for a newer event ``v``).
* **L2 rebuild equivalence**: the digest of a full rebuild equals the digest of a second full
  rebuild, the fold gives the same digest whatever the order of its input, and the digest of
  an incremental cache equals the digest of the full rebuild (``E_CACHE``). The incremental
  cache is built in a scratch folder by letting the files grow in random slices (fixed
  seeds), so a default run exercises the incremental path. When a cache file is given it is
  compared too. With ``repair=True`` a bad cache file is thrown away and rebuilt.
* **L3 scheduler replay (optional)**: the consecutive ``rev`` lines of one device are replayed
  by a scheduler callable and compared with ``after``. Warnings only (``W_REPLAY``). The
  scheduler is not part of this code base yet, so without a ``replay`` callable L3 reports
  that it was skipped. The tolerance is not fixed by the contract (13, O09); the default is an
  exact comparison of the six-decimal values.

The exit code is 0 when no level found an error and 1 otherwise. Warnings never change it.

Only the standard library is used.
"""

from __future__ import annotations

import random
import sqlite3
import tempfile
import time
from bisect import bisect_left
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sunreeview.events import (
    DEFAULT_LIMITS,
    After,
    Cfg,
    Event,
    EventError,
    Limits,
    Ovr,
    Rev,
    Undo,
    UnknownEvent,
    check_ts_bounds,
    parse_line,
    parse_part_file_name,
    sort_key,
    split_lines,
    validate_device_stream,
)
from sunreeview.ids import ANY_DEVICE_ID_RE, Aliases, event_id
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store.contentrepo import find_case_collisions
from sunreeview.store.lines import parse_stored_line
from sunreeview.store.rebuild import AppUpdateNeeded, list_event_files, update_cache

__all__ = [
    "LEVELS",
    "Finding",
    "VerifyReport",
    "parse_level",
    "verify",
]

LEVELS = ("L0", "L1", "L2", "L3")

ReplayFn = Callable[[After | None, Rev], After]
"""``replay(previous_after, rev)`` returns the ``after`` the scheduler computes for ``rev``."""

_PARAM_KEYS = frozenset({"fsrs_params", "fsrs", "dr"})
"""``cfg`` keys that change what a scheduler computes (L3 skips the answer after a change)."""

_SHUFFLE_SEED = 20261217


@dataclass(frozen=True, slots=True)
class Finding:
    """One result line of a verify run."""

    level: str
    code: str
    detail: str
    path: str | None = None
    line: int | None = None
    severity: str = "error"
    """``error`` makes the run fail. ``warning`` is only reported."""

    def format(self) -> str:
        where = ""
        if self.path is not None:
            where = self.path + (f":{self.line}" if self.line is not None else "") + ": "
        label = self.code if self.severity == "error" else f"{self.code} (warning)"
        return f"{self.level} {label} {where}{self.detail}"


@dataclass(slots=True)
class VerifyReport:
    """All findings of a run, plus counters for the levels that ran."""

    level: str
    findings: list[Finding] = field(default_factory=list)
    info: dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def exit_code(self) -> int:
        return 0 if self.ok else 1

    def codes(self, level: str | None = None) -> set[str]:
        return {f.code for f in self.errors if level is None or f.level == level}

    def add(self, finding: Finding) -> None:
        self.findings.append(finding)


def parse_level(text: str) -> str:
    """Return the canonical level name (``l1`` and ``L1`` both give ``L1``)."""
    name = text.strip().upper()
    if name not in LEVELS:
        raise ValueError(f"unknown verify level {text!r}; use one of {', '.join(LEVELS)}")
    return name


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def verify(
    records: Path,
    level: str = "L1",
    *,
    cache_path: Path | None = None,
    repair: bool = False,
    limits: Limits = DEFAULT_LIMITS,
    aliases: Aliases | None = None,
    deck_cards: Iterable[str] = (),
    today: str | None = None,
    now_ms: int | None = None,
    replay: ReplayFn | None = None,
    tolerance: float = 0.0,
) -> VerifyReport:
    """Run the verify levels up to ``level`` on the records folder ``records``.

    ``records`` is the folder that holds ``events/<device id>/...`` (``records/`` of the
    local layout, 9.1). ``now_ms`` is the receipt time for the ``ts`` upper bound (the wall
    clock by default). ``cache_path`` names the cache file L2 compares against.
    """
    top = LEVELS.index(parse_level(level))
    report = VerifyReport(level=LEVELS[top])
    records = Path(records)
    if not records.is_dir():
        report.add(Finding("L0", "E_PATH", "records folder does not exist", str(records)))
        return report
    events_root = records / "events"
    if not events_root.is_dir():
        report.info["note"] = "no events folder: nothing to verify"
        return report

    files = _verify_l0(events_root, report, limits)
    if top >= 1:
        _verify_l1(events_root, files, report, limits, _now_ms() if now_ms is None else now_ms)
    if top >= 2:
        _verify_l2(
            events_root,
            report,
            cache_path=cache_path,
            repair=repair,
            limits=limits,
            aliases=aliases,
            deck_cards=list(deck_cards),
            today=today,
        )
    if top >= 3:
        _verify_l3(events_root, report, limits, aliases, replay, tolerance)
    return report


# ---------------------------------------------------------------------------
# L0: structure
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _File:
    device: str
    name: str
    path: Path
    rel: str


def _line_problem(raw: bytes, limits: Limits) -> tuple[str, str] | None:
    """Format problems of one line without its LF: size, BOM, CR, UTF-8, empty line."""
    if len(raw) + 1 > limits.line_bytes:
        return "E_SIZE", f"line is longer than {limits.line_bytes} bytes"
    if raw == b"":
        return "E_SCHEMA", "empty line"
    if raw.startswith(b"\xef\xbb\xbf"):
        return "E_SCHEMA", "line starts with a BOM"
    if b"\r" in raw:
        return "E_SCHEMA", "line contains CR (LF only)"
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return "E_SCHEMA", "line is not valid UTF-8"
    return None


def _verify_l0(events_root: Path, report: VerifyReport, limits: Limits) -> list[_File]:
    files: list[_File] = []
    dir_rels: list[str] = []
    file_rels: list[str] = []
    truncated = 0

    def bad(code: str, detail: str, rel: str, line: int | None = None) -> None:
        report.add(Finding("L0", code, detail, rel, line))

    for dev_dir in sorted(events_root.iterdir(), key=lambda p: p.name):
        rel_dev = f"events/{dev_dir.name}"
        dir_rels.append(rel_dev)
        if dev_dir.is_symlink():
            bad("E_PATH", "symbolic link", rel_dev)
            continue
        if not dev_dir.is_dir():
            bad("E_PATH", "events/ may only hold device folders", rel_dev)
            continue
        if ANY_DEVICE_ID_RE.fullmatch(dev_dir.name) is None:
            bad("E_PATH", "folder name is not a device id", rel_dev)
            continue
        parts: dict[tuple[int, int], list[int]] = {}
        for entry in sorted(dev_dir.iterdir(), key=lambda p: p.name):
            rel = f"{rel_dev}/{entry.name}"
            file_rels.append(rel)
            if entry.is_symlink():
                bad("E_PATH", "symbolic link", rel)
                continue
            if not entry.is_file():
                bad("E_PATH", "not a regular file", rel)
                continue
            try:
                name = parse_part_file_name(entry.name)
            except EventError:
                bad("E_PATH", "not an event file name (YYYY-MM[.pN].jsonl)", rel)
                continue
            parts.setdefault((name.year, name.month), []).append(name.part)
            files.append(_File(dev_dir.name, entry.name, entry, rel))
        for (year, month), numbers in sorted(parts.items()):
            numbers.sort()
            if numbers != list(range(1, len(numbers) + 1)):
                bad("E_PATH", f"part numbers of {year:04d}-{month:02d} have a hole", rel_dev)

    # Folders and files are checked apart: a file below a folder is not a collision.
    for group in (dir_rels, file_rels):
        for a, b in find_case_collisions(group):
            bad("E_PATH", f"names differ only in case or form: {a} and {b}", b)

    for f in files:
        data = f.path.read_bytes()
        if len(data) >= limits.part_bytes + limits.line_bytes:
            bad("E_SIZE", f"file has {len(data)} bytes; the limit is {limits.part_bytes}", f.rel)
        lines, tail = split_lines(data)
        if tail:
            truncated += 1  # a truncated last line is ignored, not an error (6.1 rule 6)
        for number, raw in enumerate(lines, start=1):
            problem = _line_problem(raw, limits)
            if problem is not None:
                bad(problem[0], problem[1], f.rel, number)
    report.info["files"] = len(files)
    report.info["truncated_tails"] = truncated
    return files


# ---------------------------------------------------------------------------
# L1: events
# ---------------------------------------------------------------------------


def _verify_l1(
    events_root: Path, files: list[_File], report: VerifyReport, limits: Limits, now_ms: int
) -> None:
    by_device: dict[str, list[tuple[_File, int, Event | UnknownEvent]]] = {}
    broken: set[str] = set()
    for f in files:
        lines, _ = split_lines(f.path.read_bytes())
        for number, raw in enumerate(lines, start=1):
            if _line_problem(raw, limits) is not None:
                broken.add(f.device)  # already reported by L0
                continue
            try:
                event = parse_line(raw, device_id=f.device, strict=True, limits=limits)
            except EventError as exc:
                broken.add(f.device)
                report.add(Finding("L1", exc.code, exc.detail, f.rel, number))
                continue
            by_device.setdefault(f.device, []).append((f, number, event))

    # Stream rules per device. A device with an unreadable line has holes; do not pile up
    # false E_SEQ findings on top of the line errors already reported.
    reach: dict[str, list[int]] = {}  # sorted seqs of the rev and ovr lines per device
    for dev, items in sorted(by_device.items()):
        for _f, _n, event in items:
            if event.k in ("rev", "ovr"):
                reach.setdefault(dev, []).append(event.seq)
        reach.get(dev, []).sort()
        if dev in broken:
            continue
        stream = [event for _f, _n, event in items]
        for f, number, event in items:
            try:
                check_ts_bounds(event.ts, now_ms, limits)
            except EventError as exc:
                report.add(
                    Finding("L1", exc.code, f"seq {event.seq}: ts {exc.detail}", f.rel, number)
                )
        try:
            validate_device_stream(stream, dev, limits=limits)
        except EventError as exc:
            if exc.code == "E_TS" and exc.field == "ts" and not exc.detail.startswith("seq "):
                continue  # a bound error, reported above with its line
            where = _locate(items, exc)
            report.add(Finding("L1", exc.code, exc.detail, where[0], where[1]))

    for _dev, items in sorted(by_device.items()):
        for f, number, event in items:
            if isinstance(event, Undo) and event.td is not None:
                hi = event.to if event.to is not None else event.tgt
                # The range comes from the line (up to 2^53): ask a sorted list, never loop.
                seqs = reach.get(event.td, [])
                at = bisect_left(seqs, event.tgt)
                if at >= len(seqs) or seqs[at] > hi:
                    report.add(
                        Finding(
                            "L1",
                            "E_SCHEMA",
                            f"undo target {event.td}:{event.tgt} does not exist",
                            f.rel,
                            number,
                        )
                    )
    report.info["events"] = sum(len(v) for v in by_device.values())


def _locate(
    items: list[tuple[_File, int, Event | UnknownEvent]], exc: EventError
) -> tuple[str | None, int | None]:
    """Find the file and line of the first stream error from its message ``seq N``."""
    detail = exc.detail
    seq: int | None = None
    if detail.startswith("seq "):
        try:
            seq = int(detail.split()[1].rstrip(":"))
        except ValueError:
            seq = None
    elif exc.field == "seq" and detail.startswith("expected"):
        try:
            seq = int(detail.rsplit(" ", 1)[1])
        except ValueError:
            seq = None
    if seq is not None:
        for f, number, event in items:
            if event.seq == seq:
                return f.rel, number
    if items:
        return items[0][0].rel, None
    return None, None


# ---------------------------------------------------------------------------
# L2: rebuild equivalence
# ---------------------------------------------------------------------------


def _load_pairs(conn: sqlite3.Connection, limits: Limits) -> list[tuple[str, Event | UnknownEvent]]:
    return [
        (dev, parse_stored_line(body.encode("utf-8"), dev, limits))
        for dev, body in conn.execute("SELECT device, body FROM events ORDER BY ts, device, seq")
    ]


_INCREMENTAL_ROUNDS = 3


def _simulate_incremental(
    events_root: Path,
    want: str,
    aliases: Aliases,
    deck_cards: list[str],
    limits: Limits,
) -> list[str]:
    """Let the files grow in a scratch folder and check the incremental path (8.4, L2).

    Each round cuts every event file at random line ends (a seed fixed per round), updates a
    cache after each of two partial states and after the full files, and compares the last
    digest with the full rebuild ``want``. A file that is cut to zero lines is absent in that
    state. The incremental path must also never need the full-rebuild fallback here, because
    the files only grow.
    """
    files = [(f.device, f.name, f.path.read_bytes()) for f in list_event_files(events_root)]
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="sunreeview-l2-") as tmp:
        for round_no in range(_INCREMENTAL_ROUNDS):
            rng = random.Random(_SHUFFLE_SEED + round_no)
            root = Path(tmp) / f"round{round_no}"
            sizes: list[tuple[int, int]] = []
            ends: list[list[int]] = []
            for _dev, _name, data in files:
                offsets = [i + 1 for i, b in enumerate(data) if b == 0x0A]
                ends.append([0, *offsets])
                first = rng.randint(0, len(offsets))
                sizes.append((first, rng.randint(first, len(offsets))))
            conn = ca.connect()
            try:
                last = None
                for stage in (0, 1, 2):
                    for (dev, name, data), cut, bound in zip(files, sizes, ends, strict=True):
                        take = len(data) if stage == 2 else bound[cut[stage]]
                        if take == 0:
                            continue
                        path = root / dev / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(data[:take])
                    last = update_cache(
                        conn, root, aliases=aliases, deck_cards=deck_cards, limits=limits
                    )
                    if last.fallback_full:
                        problems.append(
                            f"the incremental update fell back to a full rebuild (round {round_no})"
                        )
            except AppUpdateNeeded:
                return problems  # reported by the full rebuilds
            finally:
                conn.close()
            if last is None or last.digest != want:
                problems.append(
                    f"the incremental cache digest differs from the full rebuild (round {round_no})"
                )
    return problems


def _verify_l2(
    events_root: Path,
    report: VerifyReport,
    *,
    cache_path: Path | None,
    repair: bool,
    limits: Limits,
    aliases: Aliases | None,
    deck_cards: list[str],
    today: str | None,
) -> None:
    def bad(detail: str, path: str | None = None) -> None:
        report.add(Finding("L2", "E_CACHE", detail, path))

    alias_table = Aliases.empty() if aliases is None else aliases
    first = ca.connect()
    second = ca.connect()
    try:
        r1 = update_cache(
            first, events_root, aliases=alias_table, deck_cards=deck_cards, full=True, limits=limits
        )
        r2 = update_cache(
            second,
            events_root,
            aliases=alias_table,
            deck_cards=deck_cards,
            full=True,
            limits=limits,
        )
        pairs = _load_pairs(first, limits)
        # The unchanged-cache path must not change the digest either.
        r3 = update_cache(first, events_root, aliases=alias_table, deck_cards=deck_cards)
    except AppUpdateNeeded as exc:
        report.add(Finding("L2", "E_FORMAT", str(exc)))
        return
    finally:
        first.close()
        second.close()
    report.info["digest"] = r1.digest
    if r1.digest != r2.digest or r3.digest != r1.digest:
        bad("two rebuilds from the same files give different digests")
    for problem in _simulate_incremental(events_root, r1.digest, alias_table, deck_cards, limits):
        bad(problem)

    # Fold consistency: the input order must not matter (7.4, 8.5 rule 1 and 6).
    state = fo.fold(pairs, alias_table)
    if fo.digest(state) != r1.digest:
        bad("the digest of the cache tables differs from the digest of the fold")
    shuffled = list(pairs)
    random.Random(_SHUFFLE_SEED).shuffle(shuffled)
    for name, order in (("reversed", pairs[::-1]), ("shuffled", shuffled)):
        if fo.digest(fo.fold(order, alias_table)) != r1.digest:
            bad(f"folding the events {name} gives a different digest")

    for ids, what in (
        (state.integrity_errors, "same (device, seq) with different content, both lines left out"),
        (state.double_undos, "second undo of the same target"),
        (state.dangling_undos, "undo target not in the log"),
        (state.invalid_undos, "undo of a line that cannot be undone"),
    ):
        for ref in ids:
            report.add(Finding("L2", "W_FOLD", f"{ref}: {what}", severity="warning"))
    report.info["forks"] = len(state.forks)
    report.info["unknown_skipped"] = state.unknown_skipped

    if cache_path is not None:
        _check_cache_file(
            Path(cache_path),
            events_root,
            report,
            r1.digest,
            state,
            repair=repair,
            limits=limits,
            aliases=alias_table,
            deck_cards=deck_cards,
            today=today,
        )


def _check_cache_file(
    path: Path,
    events_root: Path,
    report: VerifyReport,
    want: str,
    state: fo.State,
    *,
    repair: bool,
    limits: Limits,
    aliases: Aliases,
    deck_cards: list[str],
    today: str | None,
) -> None:
    """Compare an existing cache file with the full rebuild (8.4, L2). It is not modified
    unless ``repair`` is set and the cache is wrong."""

    def bad(detail: str) -> None:
        report.add(Finding("L2", "E_CACHE", detail, path.name))

    if not path.is_file():
        report.info["cache"] = "no cache file"
        return
    problem: str | None = None
    src: sqlite3.Connection | None
    try:
        src = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        src = None
    mem = ca.connect()
    try:
        if src is None:
            problem = "cache file cannot be opened"
        else:
            try:
                src.backup(mem)
            except sqlite3.Error as exc:
                problem = f"cache file is damaged: {exc}"
        if problem is None:
            try:
                problem = _compare_cache(
                    mem, events_root, want, state, limits, aliases, deck_cards, today
                )
            except AppUpdateNeeded as exc:
                problem = str(exc)
            except sqlite3.Error as exc:
                problem = f"cache file is damaged: {exc}"
    finally:
        mem.close()
        if src is not None:
            src.close()
    if problem is None:
        report.info["cache"] = "ok"
        return
    bad(problem)
    if repair:
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        conn = ca.connect(path)
        try:
            rebuilt = update_cache(
                conn, events_root, aliases=aliases, deck_cards=deck_cards, full=True, limits=limits
            )
        finally:
            conn.close()
        report.info["cache"] = f"rebuilt (digest {rebuilt.digest[:12]})"


def _compare_cache(
    mem: sqlite3.Connection,
    events_root: Path,
    want: str,
    state: fo.State,
    limits: Limits,
    aliases: Aliases,
    deck_cards: list[str],
    today: str | None,
) -> str | None:
    stored = ca.get_meta(mem, "digest")
    if stored is not None and ca.cache_digest(mem) != stored:
        return "the cache tables do not match the digest the cache stored"
    rows = mem.execute("SELECT count(*) FROM events").fetchone()[0]
    claimed = mem.execute("SELECT coalesce(sum(lines), 0) FROM files").fetchone()[0]
    if rows != claimed:
        return f"the events table has {rows} rows but the files table counts {claimed} lines"
    update_cache(mem, events_root, aliases=aliases, deck_cards=deck_cards, limits=limits)
    if ca.cache_digest(mem) != want:
        return "the incremental cache digest differs from the full rebuild"
    day = today if today is not None else time.strftime("%Y-%m-%d", time.gmtime())
    if ca.today_dump(mem, day) != ca.state_today_dump(state, day):
        return f"the cache values for today ({day}) differ from the fold"
    return None


# ---------------------------------------------------------------------------
# L3: scheduler replay (optional, warnings only)
# ---------------------------------------------------------------------------


def _after_values(after: After) -> dict[str, Any]:
    return fo._after_obj(after) or {}


def _close(a: After, b: After, tolerance: float) -> bool:
    x, y = _after_values(a), _after_values(b)
    if x.keys() != y.keys():
        return False
    for key, left in x.items():
        right = y[key]
        if isinstance(left, float) or isinstance(right, float):
            if left is None or right is None:
                return False
            if abs(float(left) - float(right)) > tolerance + 5e-7:
                return False
        elif left != right:
            return False
    return True


def _verify_l3(
    events_root: Path,
    report: VerifyReport,
    limits: Limits,
    aliases: Aliases | None,
    replay: ReplayFn | None,
    tolerance: float,
) -> None:
    if replay is None:
        report.info["l3"] = "skipped: no scheduler available"
        return
    alias_table = Aliases.empty() if aliases is None else aliases
    conn = ca.connect()
    try:
        update_cache(conn, events_root, aliases=alias_table, full=True, limits=limits)
        pairs = _load_pairs(conn, limits)
    except AppUpdateNeeded:
        return  # L2 already reported it
    finally:
        conn.close()
    state = fo.fold(pairs, alias_table)
    ordered = sorted(
        (
            (dev, e)
            for dev, e in pairs
            if isinstance(e, Rev | Ovr | Cfg) and _is_effective(state, dev, e)
        ),
        key=lambda p: sort_key(p[1], p[0]),
    )
    param_changes = [
        sort_key(e, dev) for dev, e in ordered if isinstance(e, Cfg) and e.key in _PARAM_KEYS
    ]
    writers: dict[str, set[str]] = {}
    for dev, e in ordered:
        if isinstance(e, Rev) and e.after is not None:
            writers.setdefault(alias_table.resolve_card(e.card), set()).add(dev)
        elif isinstance(e, Ovr) and e.op == "sched":
            writers.setdefault(alias_table.resolve_card(e.tgt), set()).add(dev)

    compared = mismatched = skipped_devices = skipped_params = 0
    previous: dict[str, tuple[After, tuple[int, bytes, int]]] = {}
    for dev, e in ordered:
        if isinstance(e, Rev) and e.after is not None and e.sched != "import":
            card = alias_table.resolve_card(e.card)
            key = sort_key(e, dev)
            before = previous.get(card)
            if len(writers.get(card, ())) > 1:
                skipped_devices += 1
            elif before is not None and any(before[1] < p < key for p in param_changes):
                skipped_params += 1
            else:
                compared += 1
                got = replay(None if before is None else before[0], e)
                if not _close(got, e.after, tolerance):
                    mismatched += 1
                    report.add(
                        Finding(
                            "L3",
                            "W_REPLAY",
                            f"{event_id(dev, e.seq)}: replayed after differs from the line",
                            severity="warning",
                        )
                    )
        if isinstance(e, Rev) and e.after is not None:
            previous[alias_table.resolve_card(e.card)] = (e.after, sort_key(e, dev))
        elif isinstance(e, Ovr) and e.op == "sched" and e.after is not None:
            previous[alias_table.resolve_card(e.tgt)] = (e.after, sort_key(e, dev))
    report.info["l3"] = {
        "compared": compared,
        "mismatched": mismatched,
        "skipped_two_devices": skipped_devices,
        "skipped_after_param_change": skipped_params,
    }


def _is_effective(state: fo.State, dev: str, event: Event | UnknownEvent) -> bool:
    if isinstance(event, Cfg):
        return True
    return not fo.is_cancelled(state, dev, event.seq)
