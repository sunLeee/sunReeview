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


def test_repository_state_has_no_violations(known_diffs: ModuleType) -> None:
    count, problems = known_diffs.check_file(
        known_diffs.DEFAULT_PATH, ROOT, known_diffs.CURRENT_PHASE, require_file=False
    )
    assert problems == []
    assert count <= known_diffs.MAX_ENTRIES


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [({"test": "../outside.py"}, "escapes the repository")],
)
def test_each_rule_is_enforced(
    known_diffs: ModuleType, repo: Path, kwargs: dict[str, str], message: str
) -> None:
    problems = run(known_diffs, repo, row(**kwargs), phase=2)
    assert any(message in p for p in problems), problems
