"""PROVENANCE.json and the frozen V18 fixture files: hashes and listing. No anki needed."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "v18"
PROVENANCE = GOLDEN_DIR / "PROVENANCE.json"


def _load() -> dict:
    return json.loads(PROVENANCE.read_bytes().replace(b"\r\n", b"\n").decode("utf-8"))


def test_provenance_fields() -> None:
    prov = _load()
    assert prov["provenance_format"] == 1
    assert prov["oracle"]["package"] == "anki"
    assert prov["oracle"]["version"] == "26.11"
    assert prov["oracle"]["test_mode"] == "1"
    assert prov["commands"] and all(c.startswith("uv run") for c in prov["commands"])
    assert any("regen_golden.py" in c for c in prov["commands"])
    assert len(prov["normalization"]) >= 5
    # Time and platform appear once, here, and nowhere in the golden files.
    parsed = dt.datetime.strptime(prov["generated_at"], "%Y-%m-%dT%H:%M:%SZ")
    assert parsed.year >= 2026
    assert {"platform", "machine", "python"} <= set(prov["generated_on"])
    assert prov["generated_on"]["python"].count(".") == 2
    assert len(prov["base_commit"]) in (0, 40)


def test_provenance_lists_every_file_with_matching_sha256(regen: ModuleType) -> None:
    prov = _load()
    actual = {p.relative_to(ROOT).as_posix(): p for p in regen.provenance_files()}
    assert set(prov["files"]) == set(actual)
    assert "tests/fixtures/v18/v18-small.apkg" in actual
    for rel, entry in prov["files"].items():
        assert entry["sha256"] == regen.hash_for_provenance(actual[rel]), rel
        assert len(entry["sha256"]) == 64


def test_frozen_fixture_is_marked_frozen() -> None:
    entry = _load()["files"]["tests/fixtures/v18/v18-small.apkg"]
    assert entry["frozen"] is True
    assert entry["byte_reproducible"] is False


def test_regen_golden_check_helper_reports_no_problems(regen: ModuleType) -> None:
    assert regen.check_provenance() == []


def test_golden_files_carry_no_platform_data() -> None:
    needles = ("macOS", "Linux", "Windows", "arm64", "x86_64", "darwin")
    for path in GOLDEN_DIR.rglob("*.json"):
        if path == PROVENANCE:
            continue
        text = path.read_text(encoding="utf-8")
        assert not [n for n in needles if n in text], path.name
