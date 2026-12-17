"""Oracle test configuration (anki==26.11, dev/test only).

ANKI_TEST_MODE=1 turns off Anki's interval fuzz. It must be set before anki is imported,
so this conftest sets it at import time (conftest files load before the test modules).
"""

from __future__ import annotations

import importlib.util
import os

import pytest

# Must run before any `import anki`. Do not override a value the caller set explicitly,
# so that a wrong value is caught by the fixture below instead of being hidden.
os.environ.setdefault("ANKI_TEST_MODE", "1")


def _oracle_selected(markexpr: str) -> bool:
    """True when -m explicitly selects the oracle marker (not the default "not oracle")."""
    expr = markexpr.strip()
    return "oracle" in expr and "not oracle" not in expr


def pytest_collection_modifyitems(config: pytest.Config) -> None:
    """Fail fast when `-m oracle` is requested but anki is not installed.

    Without this, the oracle modules are skipped and pytest exits with code 5 (no tests ran).
    A plain run (no -m) keeps the default behaviour and just skips them.
    """
    if _oracle_selected(config.getoption("markexpr") or "") and (
        importlib.util.find_spec("anki") is None
    ):
        raise pytest.UsageError(
            "anki is not installed, so oracle tests cannot run. "
            "Run: uv run --group oracle pytest -m oracle"
        )


@pytest.fixture(autouse=True)
def _require_anki_test_mode() -> None:
    """Fail when ANKI_TEST_MODE is not exactly "1"."""
    assert os.environ.get("ANKI_TEST_MODE") == "1", (
        "ANKI_TEST_MODE=1 is required for oracle tests (it disables interval fuzz)"
    )
