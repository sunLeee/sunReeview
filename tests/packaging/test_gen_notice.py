"""Tests for scripts/gen_notice.py and NOTICE.template."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_generation_is_deterministic(gen_notice) -> None:
    first, _ = gen_notice.generate(REPO_ROOT)
    second, _ = gen_notice.generate(REPO_ROOT)
    assert first == second
