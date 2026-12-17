"""Live check against the oracle: regenerated golden equals the committed golden.

Runs only with `uv run --group oracle pytest -m oracle`. The exit check itself is
`scripts/regen_golden.py --check`; this test keeps the same comparison inside pytest.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import ModuleType

import pytest

# Must be set before anki is imported (same rule as tests/oracle/conftest.py).
os.environ.setdefault("ANKI_TEST_MODE", "1")

pytest.importorskip("anki.collection")

pytestmark = pytest.mark.oracle

ROOT = Path(__file__).resolve().parents[2]


def test_regenerated_golden_equals_committed(regen: ModuleType) -> None:
    oracle = regen.Oracle()
    files = regen.generate_all(oracle)
    assert sorted(files) == [
        "tests/golden/fsrs/defaults.json",
        "tests/golden/import/v18-small.json",
        "tests/golden/smoke/s4-result.json",
    ]
    for rel, data in files.items():
        committed = (ROOT / rel).read_bytes().replace(b"\r\n", b"\n")
        assert committed == data, rel


def test_fresh_v18_export_normalizes_to_the_committed_snapshot(
    regen: ModuleType, tmp_path: Path
) -> None:
    oracle = regen.Oracle()
    apkg = regen.build_fixture_collection(regen.Lab(oracle, tmp_path))
    fresh = regen.dump_json(regen.import_snapshot_document(apkg))
    committed = regen.IMPORT_SNAPSHOT_PATH.read_bytes().replace(b"\r\n", b"\n")
    assert fresh == committed
