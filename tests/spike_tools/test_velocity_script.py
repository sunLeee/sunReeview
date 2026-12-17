"""Tests for scripts/velocity.py (exit check 16)."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "velocity.py"
PLAN = ROOT / "docs" / "design" / "anki-port-plan-v2.md"


def _load():
    spec = importlib.util.spec_from_file_location("velocity_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


velocity = _load()


def write(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def actual_file(tmp_path: Path, phase: int, days: float) -> Path:
    return write(
        tmp_path / "velocity.json",
        {"version": 1, "phases": {str(phase): {"actual_days": days}}},
    )


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=cwd,
    )


def compute(tmp_path: Path, phase: int, days: float):
    data = velocity.load_data(actual_file(tmp_path, phase, days))
    return velocity.compute(data, phase)


# --- plan days -------------------------------------------------------------------------------


def test_phase_one_plan_is_31_days():
    assert velocity.PLANNED_DAYS[1] == Decimal("31.0")


@pytest.mark.skipif(not PLAN.exists(), reason="design document not present")
def test_planned_days_match_plan_table_7_4_3():
    text = PLAN.read_text(encoding="utf-8")
    section = text.split("#### 7.4.3", 1)[1].split("#### 7.4.4", 1)[0]
    table = section.split("| Phase | S02 공수 R / P", 1)[1]
    found = {}
    for match in re.finditer(r"^\| (\d) \| .*\| ([\d.]+) / ([\d.]+) \|$", table, re.M):
        found[int(match.group(1))] = Decimal(match.group(2))  # profile R column
    assert found == velocity.PLANNED_DAYS


# --- verdict boundaries (the 1.25 and 1.5 thresholds are guesses, see the script) --------------


@pytest.mark.parametrize(
    ("days", "verdict"),
    [
        (31.0, velocity.VERDICT_KEEP),
        (20, velocity.VERDICT_KEEP),
        (38.75, velocity.VERDICT_KEEP),  # r == 1.25 exactly
        (38.76, velocity.VERDICT_REDUCE),  # just above 1.25
        (46.5, velocity.VERDICT_REDUCE),  # r == 1.5 exactly
        (46.51, velocity.VERDICT_REPLAN),  # just above 1.5
        (93.0, velocity.VERDICT_REPLAN),
    ],
)
def test_verdict_boundaries_for_phase_1(tmp_path, days, verdict):
    assert compute(tmp_path, 1, days).verdict == verdict


def test_ratio_is_actual_over_planned(tmp_path):
    result = compute(tmp_path, 1, 38.75)
    assert result.planned == Decimal("31.0")
    assert result.actual == Decimal("38.75")
    assert result.ratio == Decimal("1.25")


def test_other_phases_use_their_own_plan(tmp_path):
    result = compute(tmp_path, 2, 61.0)
    assert result.planned == Decimal("61.0")
    assert result.ratio == 1
    assert compute(tmp_path, 4, 60.1).verdict == velocity.VERDICT_REPLAN


# --- input handling ------------------------------------------------------------------------------


def test_entries_are_summed_per_lane(tmp_path):
    path = write(
        tmp_path / "velocity.json",
        {
            "version": 1,
            "phases": {
                "1": {
                    "entries": [
                        {"lane": "A", "date": "2026-12-20", "days": 1.5},
                        {"lane": "A", "date": "2026-12-21", "days": 0.5, "note": "x"},
                        {"lane": "E", "days": 3},
                    ]
                }
            },
        },
    )
    result = velocity.compute(velocity.load_data(path), 1)
    assert result.actual == Decimal("5.0")
    assert result.lane_days == {"A": Decimal("2.0"), "E": Decimal("3")}


def test_planned_days_override(tmp_path):
    path = write(
        tmp_path / "velocity.json",
        {"version": 1, "phases": {"1": {"actual_days": 10, "planned_days": 8}}},
    )
    result = velocity.compute(velocity.load_data(path), 1)
    assert result.planned == 8
    assert result.verdict == velocity.VERDICT_KEEP  # 10 / 8 == 1.25


@pytest.mark.parametrize(
    "block",
    [
        {},  # neither entries nor actual_days
        {"actual_days": 5, "entries": [{"lane": "A", "days": 5}]},  # both
        {"actual_days": 0},
        {"actual_days": -2},
        {"actual_days": "5"},
        {"actual_days": True},
        {"entries": []},
        {"entries": [{"lane": "A", "days": -1}]},
        {"entries": [{"lane": "", "days": 1}]},
        {"entries": [{"lane": "A", "days": "1"}]},
        {"entries": [{"lane": "A", "days": 1, "date": "20-12-2026"}]},
        {"entries": ["A"]},
        {"actual_days": 5, "planned_days": 0},
    ],
)
def test_bad_phase_blocks_are_rejected(tmp_path, block):
    path = write(tmp_path / "velocity.json", {"version": 1, "phases": {"1": block}})
    with pytest.raises(velocity.InputError):
        velocity.compute(velocity.load_data(path), 1)


def test_bad_files_are_rejected(tmp_path):
    with pytest.raises(velocity.InputError, match="없습니다"):
        velocity.load_data(tmp_path / "missing.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(velocity.InputError, match="JSON"):
        velocity.load_data(broken)
    for data in ([], {"phases": {}}, {"version": 2, "phases": {}}, {"version": 1}):
        with pytest.raises(velocity.InputError):
            velocity.load_data(write(tmp_path / "x.json", data))


def test_unknown_phase_or_missing_phase_block(tmp_path):
    data = velocity.load_data(actual_file(tmp_path, 1, 10))
    with pytest.raises(velocity.InputError, match="phases.2"):
        velocity.compute(data, 2)
    with pytest.raises(velocity.InputError, match="--phase"):
        velocity.compute(data, 7)


# --- command line --------------------------------------------------------------------------------


def test_cli_records_the_result_in_the_file(tmp_path):
    path = actual_file(tmp_path, 1, 40.0)
    proc = run_cli("--phase", "1", "--file", str(path))
    assert proc.returncode == 0, proc.stderr
    assert "r (실측 / 계획): 1.290" in proc.stdout
    assert velocity.VERDICT_REDUCE in proc.stdout
    assert "추측" in proc.stdout

    saved = json.loads(path.read_text(encoding="utf-8"))
    result = saved["phases"]["1"]["result"]
    assert result["planned_days"] == 31.0
    assert result["actual_days"] == 40.0
    assert result["ratio"] == 1.2903
    assert result["verdict"] == velocity.VERDICT_REDUCE
    assert saved["phases"]["1"]["actual_days"] == 40.0  # input is preserved

    # A second run overwrites the result and keeps the file valid.
    assert run_cli("--phase", "1", "--file", str(path)).returncode == 0


def test_cli_no_record_leaves_the_file_untouched(tmp_path):
    path = actual_file(tmp_path, 1, 31.0)
    before = path.read_bytes()
    proc = run_cli("--phase", "1", "--file", str(path), "--no-record")
    assert proc.returncode == 0, proc.stderr
    assert velocity.VERDICT_KEEP in proc.stdout
    assert path.read_bytes() == before


def test_cli_json_output(tmp_path):
    path = actual_file(tmp_path, 1, 50.0)
    proc = run_cli("--phase", "1", "--file", str(path), "--json", "--no-record")
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["phase"] == 1
    assert out["verdict"] == velocity.VERDICT_REPLAN
    assert out["thresholds"] == {"keep_max": 1.25, "replan_above": 1.5}


def test_cli_errors_exit_1(tmp_path):
    assert run_cli("--phase", "1", "--file", str(tmp_path / "none.json")).returncode == 1
    path = actual_file(tmp_path, 1, 10)
    proc = run_cli("--phase", "3", "--file", str(path))
    assert proc.returncode == 1
    assert "phases.3" in proc.stderr
    assert run_cli("--phase", "9", "--file", str(path)).returncode == 1


def write_ledger(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


LEDGER = """lane,date,days,phase,note
A,2026-12-20,10,1,schema
D,2026-12-21,12.5,1,
A,2027-01-05,40,2,other phase
"""


def test_default_input_is_the_ledger_of_the_plan():
    # Plan v2 section 7.12 rule 1: the owner writes the measured days in docs/plan/ledger.csv.
    assert velocity.DEFAULT_FILE == Path("docs/plan/ledger.csv")


def test_cli_default_file_is_the_ledger_relative_to_cwd(tmp_path):
    write_ledger(tmp_path / "docs" / "plan" / "ledger.csv", LEDGER)
    proc = run_cli("--phase", "1", "--no-record", cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "22.50" in proc.stdout  # 10 + 12.5, the phase 2 row is left out


def test_ledger_result_goes_beside_the_ledger_not_into_it(tmp_path):
    ledger = write_ledger(tmp_path / "plan" / "ledger.csv", LEDGER)
    proc = run_cli("--phase", "1", "--file", str(ledger))
    assert proc.returncode == 0, proc.stderr
    assert ledger.read_text(encoding="utf-8") == LEDGER  # the ledger is never rewritten
    record = json.loads((tmp_path / "plan" / "velocity.json").read_text(encoding="utf-8"))
    result = record["phases"]["1"]["result"]
    assert result["actual_days"] == 22.5
    assert result["planned_days"] == 31.0
    assert result["verdict"] == velocity.VERDICT_KEEP
    # a second phase is added to the same record file without losing the first
    assert run_cli("--phase", "2", "--file", str(ledger)).returncode == 0
    record = json.loads((tmp_path / "plan" / "velocity.json").read_text(encoding="utf-8"))
    assert set(record["phases"]) == {"1", "2"}
    assert record["phases"]["2"]["result"]["actual_days"] == 40.0


def test_ledger_without_a_phase_column_counts_every_row(tmp_path):
    ledger = write_ledger(
        tmp_path / "ledger.csv", "lane,date,days\nA,2026-12-20,2\nB,2026-12-21,3\n"
    )
    data = velocity.load_ledger(ledger, 1)
    assert velocity.compute(data, 1).actual == Decimal("5")


@pytest.mark.parametrize(
    "text",
    [
        "lane,date,days\n",  # header only: the empty template
        "lane,date\nA,2026-12-20\n",  # no days column
        "lane,date,days\nA,2026-12-20,many\n",
        "lane,date,days\nA,2026-12-20,-1\n",
        "lane,date,days\nA,20-12-2026,1\n",
        "lane,date,days\n,2026-12-20,1\n",
        "lane,date,days,phase\nA,2026-12-20,1,x\n",
    ],
)
def test_bad_ledgers_exit_1(tmp_path, text):
    ledger = write_ledger(tmp_path / "ledger.csv", text)
    proc = run_cli("--phase", "1", "--file", str(ledger), "--no-record")
    assert proc.returncode == 1
    assert proc.stderr.startswith("오류")


def test_missing_ledger_exits_1(tmp_path):
    assert run_cli("--phase", "1", "--file", str(tmp_path / "none.csv")).returncode == 1


def test_the_repository_ships_an_empty_ledger_template():
    ledger = ROOT / "docs" / "plan" / "ledger.csv"
    lines = ledger.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0].split(",")[:3] == ["lane", "date", "days"]
    assert len(lines) == 1  # no invented numbers: the owner fills it


def test_example_is_a_valid_ledger(tmp_path):
    proc = run_cli("--example")
    assert proc.returncode == 0
    path = tmp_path / "ledger.csv"
    path.write_text(proc.stdout, encoding="utf-8")
    result = velocity.compute(velocity.load_ledger(path, 1), 1)
    assert result.actual == Decimal("2.0")
    assert run_cli("--phase", "1", "--file", str(path), "--no-record").returncode == 0


def test_phase_is_required():
    assert run_cli().returncode == 2  # argparse usage error
