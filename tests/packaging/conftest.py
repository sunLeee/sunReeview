"""Helpers shared by the packaging tests: load the stand-alone scripts as modules."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"


def load_script(name: str) -> ModuleType:
    """Import ``scripts/<name>.py`` without making ``scripts`` a package."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def check_licenses() -> ModuleType:
    return load_script("check_licenses")


@pytest.fixture(scope="session")
def gen_notice() -> ModuleType:
    load_script("check_licenses")
    return load_script("gen_notice")


@pytest.fixture(scope="session")
def check_dist() -> ModuleType:
    return load_script("check_dist")
