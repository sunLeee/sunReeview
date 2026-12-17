#!/usr/bin/env python3
"""Check the allowed-difference list ``tests/oracle/KNOWN_DIFFS.md`` (plan 5.10 rules 1-4).

The list records every difference from Anki that is knowingly accepted. This script keeps it
honest and small. It does not decide which differences are acceptable; the spec fixes the
allowed kinds and the owner approves each entry.

File format: one Markdown table with exactly these columns (any text around it is ignored)::

    | ID | 종류 | 원인 | 허용 범위 | 재현 테스트 | 추가한 Phase | 재검토 Phase |
    |---|---|---|---|---|---|---|
    | KD-001 | FSRS 수치 | f32 대 f64 | 상대 오차 1e-3 | tests/oracle/test_x.py::test_y | 2 | 3 |

Rules checked:

1. ID is ``KD-NNN`` and unique. 종류 is one of the kinds the spec allows (see KINDS).
2. 허용 범위 contains a number. An entry without one is invalid.
3. 재현 테스트 names an existing file (and, after ``::``, an existing ``def`` in it). An entry
   without a reproduction test is invalid. That the test fails outside the range cannot be
   checked statically; review it when the entry is approved.
4. At most MAX_ENTRIES entries (12). Normalization rules count as entries.
5. Expiry: 재검토 Phase must be a number not below 추가한 Phase. An entry whose 재검토 Phase is
   below the current phase (``--phase``) is expired and must be reviewed or removed.

A missing file means zero entries and passes, because nothing is allowed yet. Pass
``--require-file`` to fail on a missing file. Exit code 0 means no violations.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "tests" / "oracle" / "KNOWN_DIFFS.md"
MAX_ENTRIES = 12
# Plan 5.10: four kinds, plus normalization rules (rule 5 counts them as entries).
KINDS = ("fuzz PRNG", "신규 카드 무작위 정렬", "id", "FSRS 수치", "정규화 규칙")
COLUMNS = ("ID", "종류", "원인", "허용 범위", "재현 테스트", "추가한 Phase", "재검토 Phase")
# Phase the project is in now. The owner raises it when a phase closes (or pass --phase).
CURRENT_PHASE = 1

_ID_RE = re.compile(r"^KD-\d{3}$")
_NUMBER_RE = re.compile(r"\d")


@dataclass(frozen=True)
class Entry:
    line: int
    cells: dict[str, str]


def _split_row(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [c.strip() for c in body.split("|")]


def parse_entries(text: str) -> tuple[list[Entry], list[str]]:
    """Parse the table. Returns (entries, problems found while parsing)."""
    problems: list[str] = []
    entries: list[Entry] = []
    header_seen = False
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.lstrip().startswith("|"):
            continue
        cells = _split_row(line)
        if not header_seen:
            if cells[: len(COLUMNS)] == list(COLUMNS):
                header_seen = True
                if len(cells) != len(COLUMNS):
                    problems.append(
                        f"line {number}: header must have exactly {len(COLUMNS)} columns"
                    )
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue  # separator row
        if len(cells) != len(COLUMNS):
            problems.append(f"line {number}: expected {len(COLUMNS)} columns, got {len(cells)}")
            continue
        entries.append(Entry(number, dict(zip(COLUMNS, cells, strict=True))))
    if text.strip() and not header_seen and "|" in text:
        problems.append("no table with the required header: | " + " | ".join(COLUMNS) + " |")
    return entries, problems


def _check_test_path(spec: str, root: Path) -> str | None:
    """Return a problem description, or None when the reproduction test exists."""
    if not spec or spec in ("-", "없음"):
        return "재현 테스트 is empty"
    path_part, _, name = spec.partition("::")
    path = (root / path_part).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return f"재현 테스트 path escapes the repository: {path_part}"
    if not path.is_file():
        return f"재현 테스트 file does not exist: {path_part}"
    if name:
        func = name.split("[", 1)[0].split("::")[-1]
        source = path.read_text(encoding="utf-8")
        if not re.search(rf"^\s*(async\s+)?def {re.escape(func)}\b", source, re.MULTILINE):
            return f"재현 테스트 function not found in {path_part}: {func}"
    return None


def check_entries(entries: list[Entry], root: Path, phase: int) -> list[str]:
    problems: list[str] = []
    if len(entries) > MAX_ENTRIES:
        problems.append(f"{len(entries)} entries, the limit is {MAX_ENTRIES}")
    seen: dict[str, int] = {}
    for entry in entries:
        c, where = entry.cells, f"line {entry.line}"
        ident = c["ID"]
        if not _ID_RE.match(ident):
            problems.append(f"{where}: ID {ident!r} does not match KD-NNN")
        elif ident in seen:
            problems.append(f"{where}: duplicate ID {ident} (first at line {seen[ident]})")
        else:
            seen[ident] = entry.line
        label = f"{where} ({ident})"
        if c["종류"] not in KINDS:
            problems.append(f"{label}: 종류 {c['종류']!r} is not one of {', '.join(KINDS)}")
        if not c["원인"]:
            problems.append(f"{label}: 원인 is empty")
        if not _NUMBER_RE.search(c["허용 범위"]):
            problems.append(f"{label}: 허용 범위 has no number (invalid entry)")
        test_problem = _check_test_path(c["재현 테스트"], root)
        if test_problem:
            problems.append(f"{label}: {test_problem} (invalid entry)")
        added, review = c["추가한 Phase"], c["재검토 Phase"]
        if not (added.isdecimal() and review.isdecimal()):
            problems.append(f"{label}: 추가한 Phase and 재검토 Phase must be integers")
            continue
        if int(review) < int(added):
            problems.append(f"{label}: 재검토 Phase {review} is before 추가한 Phase {added}")
        if int(review) < phase:
            problems.append(
                f"{label}: expired, 재검토 Phase {review} is below the current phase {phase}"
            )
    return problems


def check_file(path: Path, root: Path, phase: int, require_file: bool) -> tuple[int, list[str]]:
    """Return (entry count, problems)."""
    if not path.exists():
        if require_file:
            return 0, [f"{path} does not exist"]
        return 0, []
    text = path.read_text(encoding="utf-8")
    entries, problems = parse_entries(text)
    problems.extend(check_entries(entries, root, phase))
    return len(entries), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--phase", type=int, default=CURRENT_PHASE, help="current project phase")
    parser.add_argument("--require-file", action="store_true", help="fail when the file is missing")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root for test paths")
    args = parser.parse_args(argv)

    count, problems = check_file(args.path, args.root, args.phase, args.require_file)
    if not args.path.exists() and not args.require_file:
        print(f"check_known_diffs: {args.path} does not exist, 0 entries")
    if problems:
        print("check_known_diffs: FAILED")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"check_known_diffs: OK ({count} entries, limit {MAX_ENTRIES}, phase {args.phase})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
