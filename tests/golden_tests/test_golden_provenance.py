"""PROVENANCE.json and the frozen V18 fixture files: hashes and listing. No anki needed."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden"
PROVENANCE = GOLDEN_DIR / "PROVENANCE.json"


def _load() -> dict:
    return json.loads(PROVENANCE.read_bytes().replace(b"\r\n", b"\n").decode("utf-8"))


def test_provenance_lists_every_file_with_matching_sha256(regen: ModuleType) -> None:
    prov = _load()
    actual = {p.relative_to(ROOT).as_posix(): p for p in regen.provenance_files()}
    assert set(prov["files"]) == set(actual)
    assert "tests/fixtures/v18/v18-small.apkg" in actual
    for rel, entry in prov["files"].items():
        assert entry["sha256"] == regen.hash_for_provenance(actual[rel]), rel
        assert len(entry["sha256"]) == 64
