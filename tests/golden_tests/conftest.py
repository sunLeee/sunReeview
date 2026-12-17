"""Fixtures for the golden tests. These run without anki installed.

The scripts under scripts/ are not a package, so they are loaded by path. regen_golden imports
anki lazily, which keeps these helpers importable on a plain `uv sync`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "v18"


def _load_script(name: str) -> ModuleType:
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def regen() -> ModuleType:
    return _load_script("regen_golden")


@pytest.fixture(scope="session")
def known_diffs() -> ModuleType:
    return _load_script("check_known_diffs")
