"""Static checks of the workflow files (they cannot be run here, only read)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_only_the_best_effort_intel_mac_may_fail_the_packaging_job() -> None:
    """Plan 7.6 exempts Windows for exit checks 3 and 12 only, not for exit check 11."""
    job = _load("packaging.yml")["jobs"]["packaging"]
    experimental = {row["os"]: row["experimental"] for row in job["strategy"]["matrix"]["include"]}
    assert experimental["windows-latest"] is False
    assert experimental["macos-15-intel"] is True
    assert experimental["macos-latest"] is False and experimental["ubuntu-22.04"] is False


def test_windows_exemption_is_limited_to_the_writer_lock_step() -> None:
    steps = _load("packaging.yml")["jobs"]["packaging"]["steps"]
    exempt = [s["name"] for s in steps if "continue-on-error" in s]
    assert len(exempt) == 1 and "Writer lock" in exempt[0]


def test_bundle_is_built_in_its_own_environment_with_the_probe_enforced() -> None:
    steps = _load("packaging.yml")["jobs"]["packaging"]["steps"]
    build = next(s for s in steps if s.get("name", "").startswith("Build the onedir bundle"))
    command = " ".join(build["run"].split())
    assert "--use-current-env" not in command  # the job environment has the dev group
    assert "--probe" in command
    assert "--require-tzdata" in command and "--require-zstandard" in command


def test_ci_lints_the_packaging_folder() -> None:
    steps = _load("ci.yml")["jobs"]
    runs = [s.get("run", "") for job in steps.values() for s in job["steps"]]
    assert any("ruff check" in r and "packaging" in r for r in runs)
    assert any("ruff format --check" in r and "packaging" in r for r in runs)
