"""Tests of the profile P spike items (scripts/spike_github/s_pr.py) against a fake GitHub.

Two scenarios only: the whole ``all --run`` flow on the fake of ``tests/scenarios`` (fork, Git Data
API, pull requests, merge, ruleset, Contents API, workflow dispatch with the real validator), and
the proof that no item runner or ``setup-check`` acts without the safety guards. Nothing here
reaches a real GitHub host: the fake is 127.0.0.1 and conftest.py blocks every other address.
"""

from __future__ import annotations

import io
import json
import os
import re
import stat
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_spike_report
from scripts.spike_github import __main__ as cli
from scripts.spike_github import core, s_pr

# The spike tool is for the owner's macOS: its guard refuses on Windows (2026-12-17 decision),
# so no item can run there. test_core.py pins that refusal.
pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="needs POSIX file modes; the spike tool refuses on Windows"
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "scenarios"))

from _fake_github import start_fake_github  # noqa: E402
from _p_e2e_helpers import call, commit_files  # noqa: E402

NOW = 1_800_000_000.0
OPS_ID, LEARNER_ID = 100, 2001
REPO = "spike-ops/sunreeview-spike"
CLIENT_ID = "Ov23liFakeSpike0001"
ACTIONS_TOKEN_ENV = "SPIKE_TEST_ACTIONS_TOKEN"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A fake GitHub with the OPS repository, a 0700 SPIKE_DIR and the OPS token file."""
    base, state, stop = start_fake_github(with_keys=False)
    state.oauth_app = True
    state.client_id = CLIENT_ID
    state.add_user(OPS_ID, "spike-ops")
    state.add_user(LEARNER_ID, "spike-learner")
    state.create_repo(OPS_ID, "sunreeview-spike", {"README.md": b"synthetic spike repository\n"})
    spike_dir = tmp_path / "spike"
    spike_dir.mkdir(mode=0o700)
    spike_dir.chmod(0o700)
    ops_token = state.issue_user_token(OPS_ID, prefix="gho_", scopes="repo,workflow")
    ops_file = tmp_path / "ops-token"
    ops_file.write_text(ops_token + "\n", encoding="utf-8")
    ops_file.chmod(0o600)

    # The "workflow job": the real validator, run with the token of the Actions run.
    from sunreeview.validator.__main__ import main as validator_main

    actions_token = state.issue_user_token(OPS_ID)
    monkeypatch.setenv(ACTIONS_TOKEN_ENV, actions_token)

    def runner(_state, full_name: str) -> None:
        code = validator_main(
            [
                "--repo",
                full_name,
                "--api-base",
                base,
                "--token-env",
                ACTIONS_TOKEN_ENV,
                "--once",
            ],
            now_ms=lambda: int(NOW * 1000),
            log=lambda _m: None,
        )
        assert code == 0

    state.workflow_runner = runner

    def approve_pending(_seconds: float) -> None:  # the learner types the code in the browser
        for device in list(state.devices.values()):
            if device.approved_user is None:
                device.approved_user = LEARNER_ID

    env = {"SPIKE_DIR": str(spike_dir), "SPIKE_CONFIRM_TEMPORARY": "yes", "SPIKE_REPO": REPO}
    try:
        yield {
            "base": base,
            "state": state,
            "spike_dir": spike_dir,
            "ops_file": ops_file,
            "env": env,
            "sleep": approve_pending,
            "tokens": (ops_token, actions_token),
        }
    finally:
        stop()


def _cli(world, argv, *, env=None):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(
        argv,
        environ=env or world["env"],
        now=lambda: NOW,
        sleep=world["sleep"],
        stdout=out,
        stderr=err,
    )
    return code, out.getvalue(), err.getvalue()


def _common(world):
    return [
        "--api-base",
        world["base"],
        "--client-id",
        CLIENT_ID,
        "--ops-login",
        "spike-ops",
        "--learner-login",
        "spike-learner",
        "--secret-file",
        f"ops-token={world['ops_file']}",
    ]


def _blank_report(text: str) -> str:
    """The report with every result, alternative and evidence field back at its placeholder."""
    blank = "- 결과: 미확인\n- 대안: (불일치일 때만 적습니다)\n- 증거: (아직 없음)\n\n"
    pattern = re.compile(r"^- 결과:.*?(?=^#{2,3} )", re.MULTILINE | re.DOTALL)
    return pattern.sub(blank, text)


def test_all_runs_the_profile_p_items_to_the_end_on_a_fake_github(world, tmp_path):
    state = world["state"]
    # Before anything runs: the check lists what is missing, and sends only reads.
    code, out, _ = _cli(world, ["setup-check", "--run", *_common(world)])
    assert code == cli.EXIT_NOT_CONFIRMED
    assert "workflow" in out and "LEARNER" in out
    assert not [m for m, _n in state.requests if m != "GET"]

    code, out, err = _cli(world, ["all", "--run", *_common(world)])
    # K3 has no schedule run to read on a fake, so it stays 미확인 and the exit code is 1.
    assert code == cli.EXIT_NOT_CONFIRMED, out + err
    assert "enter the code" in err  # the device flow code is shown for the browser
    for item in ("s8", "k2", "k1", "k3"):
        record = json.loads((world["spike_dir"] / "evidence" / f"{item}.json").read_text("utf-8"))
        bad = [s["name"] for s in record["steps"] if s["ok"] is False]
        if item == "k3":
            assert not bad and record["verdict_suggestion"] == core.UNCONFIRMED
        else:
            assert not bad and record["verdict_suggestion"] == core.CONFIRMED, (item, bad)
    # No secret in any evidence file, and the learner token file is private.
    for token in world["tokens"]:
        for path in (world["spike_dir"] / "evidence").iterdir():
            assert token not in path.read_text("utf-8")
    store = world["spike_dir"] / s_pr.LEARNER_STORE
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    # What the fake saw: forks of the learner, a merged validator PR, the ruleset, the dispatch.
    fork = "spike-learner/sunreeview-spike"
    assert state.repo(fork).parent == REPO
    pulls = state.pulls(REPO)
    assert any(p.merged and p.head_ref == "spike-k1b" for p in pulls)  # merged by the validator
    assert state.repo(REPO).rulesets and state.repo(REPO).runs
    assert state.branch_sha(fork, "learner/2001") is not None

    # The report fills a copy of the P report; the checker knows its kind and its six items.
    copy = tmp_path / "github-contract-p.md"
    copy.write_text(
        _blank_report((ROOT / "docs" / "spike" / "github-contract-p.md").read_text("utf-8"))
    )
    code, out, err = _cli(
        world,
        ["report", "--evidence-dir", str(world["spike_dir"] / "evidence"), "--write", str(copy)],
    )
    assert code == 0, out + err
    text = copy.read_text("utf-8")
    checked = check_spike_report.check_text(text, copy)
    assert checked.kind == "github-contract-p"
    assert set(checked.items) == {"S1", "S8", "S12", "K1", "K2", "K3"}
    assert "결과(제안): 확인" in text and "S1: " not in out  # S1 and S12 are not tool items

    # With everything in place the preparation check has nothing left to report.
    code, out, _ = _cli(world, ["setup-check", "--run", *_common(world)])
    assert code == cli.EXIT_OK, out


def test_no_item_runs_without_the_guards(world, tmp_path):
    state = world["state"]
    spike = world["spike_dir"]
    base_cfg = core.load_config(
        world["env"],
        api_base=world["base"],
        client_id=CLIENT_ID,
        secret_file=[f"ops-token={world['ops_file']}"],
        dry_run=False,
    )
    assert core.check_safety(base_cfg) == []
    loose = tmp_path / "loose"
    loose.mkdir(mode=0o755)
    loose.chmod(0o755)
    inside = ROOT / "not-a-secret"
    bad_configs = {
        "no confirmation": replace(base_cfg, confirm_temporary=False),
        "project repo": replace(base_cfg, repo="sunLeee/sunReeview"),
        "name rule": replace(base_cfg, repo="spike-ops/other-repo"),
        "spike dir mode": replace(base_cfg, spike_dir=loose),
        "spike dir unset": replace(base_cfg, spike_dir=None),
        "foreign host": replace(base_cfg, api_base="http://127.0.0.1.evil.example"),
        "mixed bases": replace(base_cfg, web_base=core.DEFAULT_WEB_BASE),
        "secret file in the repository": replace(
            base_cfg, secrets={"ops-token": core.SecretSource(file=inside)}
        ),
    }
    runners = (s_pr.run_s8, s_pr.run_k2, s_pr.run_k1, s_pr.run_k3, s_pr.run_setup_check)
    for label, cfg in bad_configs.items():
        ctx = core.RunContext(cfg=cfg, environ=world["env"], now=lambda: NOW, sleep=lambda s: None)
        for runner in runners:
            with pytest.raises(core.SafetyError):
                runner(cfg, ctx)
        assert state.requests == [], label
    assert not os.listdir(spike)  # nothing was written either

    # The command line refuses before any request, and a token argument is never accepted.
    env = {k: v for k, v in world["env"].items() if k != "SPIKE_CONFIRM_TEMPORARY"}
    for item in ("s8", "k2", "k1", "k3", "all", "setup-check"):
        code, _, err = _cli(world, [item, "--run", *_common(world)], env=env)
        assert code == cli.EXIT_REFUSED and "SPIKE_CONFIRM_TEMPORARY" in err, item
    code, out, _ = _cli(world, ["setup-check", *_common(world)])
    assert code == cli.EXIT_OK and "No request is sent" in out
    code, _, err = _cli(world, ["s8", "--run", "--learner-token", "x"])
    assert code == cli.EXIT_REFUSED and "secrets are never passed" in err
    assert state.requests == []


def test_an_old_fork_of_another_repository_is_never_written_to(world, tmp_path):
    state = world["state"]
    other = state.create_repo(OPS_ID, "elsewhere", {"README.md": b"x\n"})
    mine = state.create_repo(LEARNER_ID, "sunreeview-spike", {"README.md": b"x\n"})
    state.repo(mine).parent = other  # a fork of something else, under the same name
    token_file = tmp_path / "learner-token"
    token_file.write_text(
        state.issue_user_token(LEARNER_ID, prefix="gho_") + "\n", encoding="utf-8"
    )
    token_file.chmod(0o600)
    before = dict(state.repo(mine).refs)
    code, out, _ = _cli(
        world, ["s8", "--run", *_common(world), "--secret-file", f"learner-token={token_file}"]
    )
    assert code == cli.EXIT_NOT_CONFIRMED, out
    record = json.loads((world["spike_dir"] / "evidence" / "s8.json").read_text("utf-8"))
    assert "not a fork of the operator repository" in json.dumps(record)
    assert state.repo(mine).refs == before
    assert not [m for m, _n in state.requests if m in ("PATCH", "DELETE")]


def test_a_stale_fork_gets_its_branch_at_the_fork_tip_then_merge_upstream(world, tmp_path):
    state = world["state"]
    state.stale_fork_refuses_ref = True
    learner_token = state.issue_user_token(LEARNER_ID, prefix="gho_")
    fork = "spike-learner/sunreeview-spike"
    assert call(world["base"], learner_token, "POST", f"/repos/{REPO}/forks", {}).status == 202
    # The operator moves main on after the fork was made (roster file, merged PR).
    ahead = commit_files(
        world["base"], world["tokens"][0], REPO, "main", {"roster.yml": "learner\n"}
    )
    assert ahead.status == 200
    assert state.branch_sha(fork) != state.branch_sha(REPO)
    token_file = tmp_path / "learner-token"
    token_file.write_text(learner_token + "\n", encoding="utf-8")
    token_file.chmod(0o600)
    code, out, err = _cli(
        world, ["k2", "--run", *_common(world), "--secret-file", f"learner-token={token_file}"]
    )
    record = json.loads((world["spike_dir"] / "evidence" / "k2.json").read_text("utf-8"))
    bad = [step["name"] for step in record["steps"] if step["ok"] is False]
    assert not bad, (bad, record["steps"][-3:])
    assert state.files_at(fork, "spike-k2")["roster.yml"] == b"learner\n"


def test_refresh_probe_is_opt_in_and_keeps_only_status_and_error_code(world, tmp_path):
    state = world["state"]
    learner_token = state.issue_user_token(LEARNER_ID, prefix="gho_")
    token_file = tmp_path / "learner-token"
    token_file.write_text(learner_token + "\n", encoding="utf-8")
    token_file.chmod(0o600)
    argv = ["s8", "--run", *_common(world), "--secret-file", f"learner-token={token_file}"]
    evidence = world["spike_dir"] / "evidence" / "s8.json"

    _cli(world, argv)
    assert "refresh grant" not in evidence.read_text("utf-8")  # off unless asked for

    _cli(world, [*argv, "--s8-probe-refresh"])
    text = evidence.read_text("utf-8")
    step = next(s for s in json.loads(text)["steps"] if "refresh grant" in s["name"])
    assert step["request"]["status"] == 200
    assert step["observed"]["error_code"] == "bad_refresh_token"
    assert step["observed"]["has_access_token"] is False
    assert s_pr.REFRESH_PROBE_VALUE not in text and learner_token not in text
