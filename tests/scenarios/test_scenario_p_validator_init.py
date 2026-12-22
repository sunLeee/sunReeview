"""Scenario V4: the skeleton of ``init-records-repo`` and the validator zipapp."""

from __future__ import annotations

import os
import subprocess
import sys

import yaml
from _p_validator_helpers import REPO, TOKEN_ENV, make_world

from sunreeview.cli import main as cli_main
from sunreeview.validator.init_repo import check_skeleton


def test_v4_skeleton_matches_contract_and_pyz_runs_without_sunreeview(tmp_path):
    folder = tmp_path / "records"
    assert cli_main(["ops", "init-records-repo", str(folder), "--records-repo", REPO]) == 0
    assert check_skeleton(folder) == []
    flow_text = (folder / ".github/workflows/validate-records.yml").read_text("utf-8")
    flow = yaml.safe_load(flow_text)
    triggers = flow.get("on", flow.get(True))
    assert triggers["schedule"][0]["cron"] and "workflow_dispatch" in triggers
    assert flow["permissions"] == {"contents": "write", "pull-requests": "write"}
    assert flow["concurrency"]["group"] and "pull_request_target" not in flow_text.replace(
        "Do not switch this workflow to pull_request_target", ""
    )
    assert "tools/validate.pyz" in flow_text
    readme = (folder / "README.md").read_text("utf-8")
    assert "공개" in readme and "roster.yml" in readme and "60일" in readme
    again = ["ops", "init-records-repo", str(folder), "--records-repo", REPO]
    assert cli_main(again) == 1  # not empty: refused

    pyz = folder / "tools" / "validate.pyz"
    # -S: no site-packages, so sunreeview of this environment cannot be imported.
    probe = subprocess.run(
        [sys.executable, "-S", "-I", "-c", "import sunreeview"], capture_output=True
    )
    assert probe.returncode != 0
    helped = subprocess.run(
        [sys.executable, "-S", "-I", str(pyz), "--help"], capture_output=True, text=True
    )
    assert helped.returncode == 0 and "--token-env" in helped.stdout

    world = make_world(tmp_path / "w")
    try:
        env = {"PYTHONPATH": "", TOKEN_ENV: world.token}
        if "SYSTEMROOT" in os.environ:  # Windows needs it to open any socket
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        cmd = [sys.executable, "-S", "-I", str(pyz), "--repo", REPO, "--api-base", world.base]
        done = subprocess.run(
            [*cmd, "--token-env", TOKEN_ENV, "--once"], capture_output=True, text=True, env=env
        )
        assert done.returncode == 0, done.stderr
        assert world.token not in done.stdout + done.stderr
    finally:
        world.stop()
