"""Scenario: the release workflow builds four targets and only drafts a release on a tag.

The workflow cannot run here, so this reads its YAML structure. PyYAML is not an app
dependency, so the test skips when it is missing (run with ``uv run --with pyyaml``).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"
PACKAGING_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "packaging.yml"


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _triggers(workflow: dict) -> dict:
    # YAML 1.1 reads the bare key `on` as the boolean True.
    return workflow.get("on", workflow.get(True))


def test_release_workflow_builds_four_targets_and_drafts_only_on_a_tag() -> None:
    """A tag builds, smoke-tests, checksums and drafts, with write access in one job only."""
    workflow = _load(WORKFLOW)
    raw = WORKFLOW.read_text(encoding="utf-8")

    triggers = _triggers(workflow)
    assert triggers["push"]["tags"] == ["v*"]
    assert "workflow_dispatch" in triggers

    # Least privilege: read-only by default, write only in the release job.
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    writers = [n for n, j in jobs.items() if "write" in (j.get("permissions") or {}).values()]
    assert writers == ["release"]
    assert jobs["release"]["permissions"] == {"contents": "write"}
    assert "refs/tags" in jobs["release"]["if"] or "tag" in jobs["release"]["if"]

    # The same four targets as the packaging workflow.
    targets = {entry["os"] for entry in jobs["bundle"]["strategy"]["matrix"]["include"]}
    assert targets == {"macos-latest", "macos-15-intel", "windows-latest", "ubuntu-22.04"}
    packaging = _load(PACKAGING_WORKFLOW)["jobs"]["packaging"]
    packaged = {entry["os"] for entry in packaging["strategy"]["matrix"]["include"]}
    assert targets == packaged

    # Order: test -> bundle -> checksums -> release. The suite must be green before any build.
    assert jobs["bundle"]["needs"] == "test"
    test_steps = " ".join(str(step.get("run", "")) for step in jobs["test"]["steps"])
    assert "uv sync --locked" in test_steps
    assert "ruff check" in test_steps and "ruff format --check" in test_steps
    assert "pytest" in test_steps

    # Order: bundle -> checksums -> release. Same build script as packaging.yml.
    assert jobs["checksums"]["needs"] == "bundle"
    assert jobs["release"]["needs"] == "checksums"
    assert "packaging/build.py" in raw and "--version" in raw and "SHA256SUMS" in raw

    release_steps = " ".join(str(step.get("run", "")) for step in jobs["release"]["steps"])
    assert "gh release create" in release_steps and "--draft" in release_steps

    # No repository secrets: the draft uses the job token only.
    assert "secrets." not in raw
    # GitHub-owned actions are pinned to a major tag, third-party ones to a full commit SHA.
    uses = [s["uses"] for j in jobs.values() for s in j["steps"] if "uses" in s]
    assert uses
    for item in uses:
        _, _, ref = item.partition("@")
        if item.startswith("actions/"):
            assert ref.startswith("v"), item
        else:
            assert re.fullmatch(r"[0-9a-f]{40}", ref), item


def test_expensive_workflows_skip_pull_requests_from_forks() -> None:
    """Oracle and packaging are costly; only same-repo PRs, pushes and manual runs start them."""
    for name, job in (("oracle", "oracle"), ("packaging", "packaging")):
        workflow = _load(REPO_ROOT / ".github" / "workflows" / f"{name}.yml")
        condition = workflow["jobs"][job]["if"]
        assert "github.event_name != 'pull_request'" in condition, name
        assert "github.event.pull_request.head.repo.full_name == github.repository" in condition


def test_workflows_fail_on_a_stale_lock_file() -> None:
    """Every sync checks uv.lock against pyproject.toml and later runs do not re-resolve."""
    for name in ("release", "packaging", "ci", "oracle"):
        raw = (REPO_ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
        assert "--frozen" not in raw, name
        commands = [ln.strip() for ln in raw.splitlines() if "uv " in ln]
        commands = [c for c in commands if not c.startswith("#")]
        for command in commands:
            if "uv sync" in command and "run:" in command:
                assert "--locked" in command, (name, command)
            # A plain `uv run` after the sync would re-lock and re-sync silently.
            if name in {"release", "packaging"} and "uv run" in command:
                assert "--no-sync" in command or "--no-project" in command, (name, command)


def test_docs_only_changes_do_not_start_the_heavy_matrices() -> None:
    """Packaging and oracle skip docs-only pushes and PRs; manual and tag runs stay complete."""
    for name in ("packaging", "oracle"):
        triggers = _triggers(_load(REPO_ROOT / ".github" / "workflows" / f"{name}.yml"))
        for event in ("push", "pull_request"):
            assert triggers[event]["paths-ignore"] == ["docs/**", "*.md"], (name, event)
        assert "workflow_dispatch" in triggers
    assert "paths-ignore" not in str(_triggers(_load(WORKFLOW)))
