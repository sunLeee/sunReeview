"""Format checks for tests/golden (plan 5.11 rules 1-7). No anki needed."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden"
GOLDEN_FILES = sorted(p for p in GOLDEN_DIR.rglob("*.json") if p.name != "PROVENANCE.json")
FORBIDDEN_KEYS = {
    "id",
    "cid",
    "nid",
    "mid",
    "did",
    "odid",
    "ntid",
    "guid",
    "mod",
    "crt",
    "usn",
    "mtime",
    "ctime",
}
STATUSES = {"확인", "불일치", "미확인"}
CONTRACT_IDS = [f"O{n:02d}" for n in range(1, 13)]


def _read_text(path: Path) -> str:
    """Read as UTF-8; CRLF is folded to LF so autocrlf checkouts (Windows) still pass."""
    data = path.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf"), f"{path.name}: BOM"
    return data.replace(b"\r\n", b"\n").decode("utf-8")


def _load(rel: str) -> dict[str, Any]:
    return json.loads(_read_text(GOLDEN_DIR / rel))


def _walk(value: Any):
    yield value
    if isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def _walk_keys(value: Any):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk_keys(v)


def test_expected_golden_files_exist() -> None:
    rels = {p.relative_to(GOLDEN_DIR).as_posix() for p in GOLDEN_FILES}
    assert {"smoke/s4-result.json", "fsrs/defaults.json", "import/v18-small.json"} <= rels


@pytest.mark.parametrize("path", GOLDEN_FILES, ids=lambda p: p.relative_to(GOLDEN_DIR).as_posix())
class TestGoldenFile:
    def test_canonical_json(self, path: Path, regen: ModuleType) -> None:
        text = _read_text(path)
        assert "\r" not in text
        data = json.loads(text)
        # Sorted keys, 2-space indent, UTF-8, final newline: re-dumping must be a no-op.
        assert regen.dump_json(data).decode("utf-8") == text

    def test_envelope(self, path: Path) -> None:
        doc = json.loads(_read_text(path))
        for key in ("golden_format", "area", "case", "oracle", "generator", "inputs", "expected"):
            assert key in doc, f"missing {key}"
        assert doc["golden_format"] == 1
        assert doc["area"] == path.parent.name
        assert doc["case"] == path.stem
        assert doc["oracle"] == {"package": "anki", "version": "26.11", "test_mode": "1"}
        assert doc["generator"] == "scripts/regen_golden.py"

    def test_floats_have_at_most_six_decimals(self, path: Path) -> None:
        doc = json.loads(_read_text(path))
        for value in _walk(doc):
            if isinstance(value, float):
                assert round(value, 6) == value, value

    def test_no_ids_or_times(self, path: Path) -> None:
        doc = json.loads(_read_text(path))
        assert not FORBIDDEN_KEYS & set(_walk_keys(doc))


def test_golden_total_size_under_limit() -> None:
    total = sum(p.stat().st_size for p in GOLDEN_DIR.rglob("*") if p.is_file())
    assert total <= 5 * 1024 * 1024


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


def test_s4_contract_items_are_consistent_with_their_evidence() -> None:
    expected = _load("smoke/s4-result.json")["expected"]
    items, evidence = expected["contract_items"], expected["contract_evidence"]
    assert list(items) == CONTRACT_IDS
    assert set(items.values()) <= STATUSES
    assert set(evidence) == set(CONTRACT_IDS)
    for item, status in items.items():
        assert evidence[item]["status"] == status
        checks = evidence[item]["checks"]
        if status == "확인":
            assert checks and all(checks.values()), item
        elif status == "불일치":
            assert checks and not all(checks.values()), item
        else:
            assert not checks, item
    # S4 produces the inputs of these five; they must have been decided (not left unknown).
    for item in ("O01", "O03", "O06", "O08", "O10"):
        assert items[item] in {"확인", "불일치"}


def test_s4_transitions_never_contain_unstable_fields() -> None:
    steps = _load("smoke/s4-result.json")["expected"]["steps"]
    transitions = steps["3_answer_card"]["transitions"] + steps["5_fsrs"]["transitions"]
    assert len(transitions) >= 10
    for t in transitions:
        assert "mod" not in t["changed_attrs"] and "usn" not in t["changed_attrs"]
        assert set(t["revlog"]) == {"ease", "ivl", "last_ivl", "factor", "kind"}


def test_import_snapshot_golden() -> None:
    expected = _load("import/v18-small.json")["expected"]
    assert expected["col_ver"] == 18
    assert len(expected["notes"]) == 4
    assert len(expected["cards"]) == 6
    cloze_ords = sorted(c["ord"] for c in expected["cards"] if c["notetype"] == "Cloze")
    assert cloze_ords == [0, 1]
    assert expected["decks"] == ["Default", "Fixture", "Fixture::Small"]
