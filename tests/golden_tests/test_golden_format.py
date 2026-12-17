"""Format checks for tests/golden (plan 5.11 rules 1-7). No anki needed."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden"
GOLDEN_FILES = sorted(p for p in GOLDEN_DIR.rglob("*.json") if p.name != "PROVENANCE.json")


def _read_text(path: Path) -> str:
    """Read as UTF-8; CRLF is folded to LF so autocrlf checkouts (Windows) still pass."""
    data = path.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf"), f"{path.name}: BOM"
    return data.replace(b"\r\n", b"\n").decode("utf-8")


def _load(rel: str) -> dict[str, Any]:
    return json.loads(_read_text(GOLDEN_DIR / rel))


def test_every_golden_file_is_canonical_json(regen: ModuleType) -> None:
    assert GOLDEN_FILES
    for path in GOLDEN_FILES:
        text = _read_text(path)
        # Sorted keys, 2-space indent, UTF-8, final newline: re-dumping must be a no-op.
        assert regen.dump_json(json.loads(text)).decode("utf-8") == text, path.name


def test_fsrs_defaults_golden() -> None:
    expected = _load("fsrs/defaults.json")["expected"]
    params = expected["fsrs_params_6"]
    assert len(params) == 21
    assert all(isinstance(x, float) and x > 0 for x in params)
    assert expected["fsrs_params_5_len"] == 0
    assert expected["fsrs_params_4_len"] == 0
    assert expected["desired_retention"] == 0.9
    assert expected["card_desired_retention_after_fsrs_answer"] == 0.9
    assert 0 < expected["card_decay_after_fsrs_answer"] < 1


def test_s4_result_structure() -> None:
    doc = _load("smoke/s4-result.json")
    steps = doc["expected"]["steps"]
    assert steps["1_install"] == {"version": "26.11", "aqt_imported": False}
    assert steps["2_collection"]["decks"] == ["Default"]
    assert len(steps["2_collection"]["notetypes"]) == 6
    assert steps["2_collection"]["new_card"] == {"type": 0, "queue": 0, "ivl": 0}
    answers = steps["3_answer_card"]
    assert answers["transitions"][0]["button_labels"] == ["<1m", "<6m", "<10m", "4d"]
    assert answers["fuzz"]["ivls_after_good"] == [75] * 8
    assert answers["fuzz"]["negative_control"]["scattered"] is True
    export = steps["4_export_v18"]
    assert export["zip_entries"] == ["meta", "collection.anki21b", "collection.anki2", "media"]
    assert export["meta_hex"] == "0803"
    assert export["v18_col_ver"] == 18
    assert export["import"] == {"new": 6, "updated": 0, "duplicate": 0}
    assert export["import_scheduling_equal"] is True
    assert doc["expected"]["repeat_runs"] == {"count": 2, "byte_identical": True}
