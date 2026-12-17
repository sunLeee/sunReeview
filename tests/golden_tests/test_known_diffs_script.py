"""Tests for scripts/check_known_diffs.py (plan 5.10 rules 1-4 and expiry)."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest

HEADER = (
    "| ID | 종류 | 원인 | 허용 범위 | 재현 테스트 | 추가한 Phase | 재검토 Phase |\n"
    "|---|---|---|---|---|---|---|\n"
)
ROOT = Path(__file__).resolve().parents[2]


def row(
    ident: str = "KD-001",
    kind: str = "FSRS 수치",
    cause: str = "f32 versus f64",
    allowed: str = "relative error 1e-3",
    test: str = "tests/repro/test_repro.py::test_within_range",
    added: str = "2",
    review: str = "3",
) -> str:
    return f"| {ident} | {kind} | {cause} | {allowed} | {test} | {added} | {review} |\n"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "tests" / "repro").mkdir(parents=True)
    (tmp_path / "tests" / "repro" / "test_repro.py").write_text(
        "def test_within_range():\n    pass\n", encoding="utf-8"
    )
    return tmp_path


def run(mod: ModuleType, repo: Path, body: str, phase: int = 2) -> list[str]:
    path = repo / "KNOWN_DIFFS.md"
    path.write_text("# Known diffs\n\n" + HEADER + body, encoding="utf-8")
    _, problems = mod.check_file(path, repo, phase, require_file=True)
    return problems


def test_a_valid_entry_passes(known_diffs: ModuleType, repo: Path) -> None:
    assert run(known_diffs, repo, row()) == []


def test_missing_file_is_zero_entries_unless_required(
    known_diffs: ModuleType, tmp_path: Path
) -> None:
    missing = tmp_path / "nope.md"
    assert known_diffs.check_file(missing, tmp_path, 1, require_file=False) == (0, [])
    count, problems = known_diffs.check_file(missing, tmp_path, 1, require_file=True)
    assert count == 0 and problems


def test_repository_state_has_no_violations(known_diffs: ModuleType) -> None:
    count, problems = known_diffs.check_file(
        known_diffs.DEFAULT_PATH, ROOT, known_diffs.CURRENT_PHASE, require_file=False
    )
    assert problems == []
    assert count <= known_diffs.MAX_ENTRIES


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"ident": "KD-1"}, "does not match KD-NNN"),
        ({"kind": "anything goes"}, "is not one of"),
        ({"cause": ""}, "원인 is empty"),
        ({"allowed": "small"}, "no number"),
        ({"test": ""}, "재현 테스트 is empty"),
        ({"test": "tests/repro/missing.py::test_x"}, "does not exist"),
        ({"test": "tests/repro/test_repro.py::test_other"}, "function not found"),
        ({"test": "../outside.py"}, "escapes the repository"),
        ({"added": "x"}, "must be integers"),
        ({"added": "3", "review": "2"}, "is before 추가한 Phase"),
        ({"added": "1", "review": "1"}, "expired"),
    ],
)
def test_each_rule_is_enforced(
    known_diffs: ModuleType, repo: Path, kwargs: dict[str, str], message: str
) -> None:
    problems = run(known_diffs, repo, row(**kwargs), phase=2)
    assert any(message in p for p in problems), problems


def test_duplicate_ids_are_rejected(known_diffs: ModuleType, repo: Path) -> None:
    problems = run(known_diffs, repo, row() + row())
    assert any("duplicate ID" in p for p in problems)


def test_entry_limit_is_twelve(known_diffs: ModuleType, repo: Path) -> None:
    twelve = "".join(row(ident=f"KD-{n:03d}") for n in range(1, 13))
    assert run(known_diffs, repo, twelve) == []
    thirteen = twelve + row(ident="KD-013")
    assert any("limit is 12" in p for p in run(known_diffs, repo, thirteen))


def test_every_allowed_kind_is_accepted(known_diffs: ModuleType, repo: Path) -> None:
    body = "".join(row(ident=f"KD-{i:03d}", kind=k) for i, k in enumerate(known_diffs.KINDS, 1))
    assert run(known_diffs, repo, body) == []


def test_table_without_the_required_header_is_reported(known_diffs: ModuleType, repo: Path) -> None:
    path = repo / "KNOWN_DIFFS.md"
    path.write_text("| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    _, problems = known_diffs.check_file(path, repo, 1, require_file=True)
    assert any("required header" in p for p in problems)


def test_wrong_column_count_is_reported(known_diffs: ModuleType, repo: Path) -> None:
    problems = run(known_diffs, repo, "| KD-001 | FSRS 수치 | only three |\n")
    assert any("expected 7 columns" in p for p in problems)


def test_main_exit_codes(known_diffs: ModuleType, repo: Path, capsys) -> None:  # noqa: ANN001
    path = repo / "KNOWN_DIFFS.md"
    path.write_text(HEADER + row(), encoding="utf-8")
    args = [str(path), "--root", str(repo), "--phase", "2"]
    assert known_diffs.main(args) == 0
    path.write_text(HEADER + row(allowed="small"), encoding="utf-8")
    assert known_diffs.main(args) == 1
    assert "FAILED" in capsys.readouterr().out
