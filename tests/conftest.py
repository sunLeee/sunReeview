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


@pytest.fixture(autouse=True)
def _isolated_app_data_dir(tmp_path_factory: pytest.TempPathFactory, monkeypatch) -> None:
    """Keep a test that runs the ops CLI from writing the join code copy into the real profile."""
    monkeypatch.setenv("SUNREEVIEW_DATA_DIR", str(tmp_path_factory.mktemp("app-data")))
