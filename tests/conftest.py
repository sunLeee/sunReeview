"""Shared pytest configuration.

Everything under tests/oracle/ is marked ``oracle`` automatically. The default run excludes
that marker (see ``addopts`` in pyproject.toml); select it with ``-m oracle``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ORACLE_DIR = Path(__file__).parent / "oracle"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if ORACLE_DIR in Path(str(item.path)).parents:
            item.add_marker(pytest.mark.oracle)
