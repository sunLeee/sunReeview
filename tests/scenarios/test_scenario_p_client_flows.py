"""Scenarios P1 to P5 of the learner app in profile P (contract 9.4, 10.1, 11.5).

Real files in ``tmp_path``, the real ``SyncManager`` with ``ForkPrTransport`` and a verifier that
plays the operator's workflow, all against the local fake GitHub over real HTTP.
"""

from __future__ import annotations

import pytest
from _fake_github import start_fake_github
from _p_client_helpers import ADA, BRANCH, OP, REPO, PLearner, Verifier
from _p_e2e_helpers import call, commit_files

from sunreeview.app import sync as sync_mod


@pytest.fixture
def world(tmp_path):
    base, state, stop = start_fake_github(with_keys=False)
    state.add_user(OP, "op")
    state.add_user(ADA, "ada")
    state.create_repo(OP, "records", {"README.md": "records\n"})
    op_token = state.issue_user_token(OP)
    try:
        yield base, state, PLearner(tmp_path, base, state), Verifier(base, op_token)
    finally:
        stop()


def test_p1_first_sync_makes_fork_branch_pr_then_merge_acks_and_next_sync_opens_new_pr(world):
    base, state, me, verifier = world
    me.login()
    me.study(1, 2)
    me.consent()
    first = me.mgr.sync_now()
    assert first["ok"] and first["committed"] and first["fork_created"] and first["sent_lines"] == 2
    assert [p.number for p in state.pulls(REPO)] == [1]
    # The fork branch has the bytes. main does not. Nothing is acknowledged before the merge.
    assert me.remote_file("ada/records", BRANCH) == me.local()
    assert me.remote_file(REPO, "main") is None
    assert me.offsets() == {}
    status = me.mgr.sync_status()
    assert status["pr_pending"] and status["pr_number"] == 1 and status["unsent_lines"] == 2

    verifier.sweep()
    assert me.remote_file(REPO, "main") == me.local()
    me.study(3)
    second = me.mgr.sync_now()
    assert second["ok"] and second["merged_pr"] == 1 and second["sent_lines"] == 1
    assert second["resync"] == "recreated"  # merge-upstream has no learner branch upstream
    assert [p.number for p in state.pulls(REPO)] == [1, 2]  # a merged PR is over: a new one
    assert me.offsets()[f"events/{me.device}/{me.local_name()}"] == len(me.local()) - len(
        me.local().split(b"\n")[2] + b"\n"
    )
    verifier.sweep()
    third = me.mgr.sync_now()
    assert third["ok"] and third["sent_lines"] == 0 and third["merged_pr"] == 2
    status = me.mgr.sync_status()
    assert status["pr_merged"] and not status["pr_pending"] and status["merged_prs"] == 2
    assert status["unsent_lines"] == 0 and len(state.pulls(REPO)) == 2
    assert me.remote_file(REPO, "main") == me.local()
    assert me.local().count(b"\n") == 3


def test_p2_open_pr_is_updated_by_the_next_push(world):
    base, state, me, verifier = world
    me.login()
    me.study(1)
    me.consent()
    assert me.mgr.sync_now()["ok"]
    me.study(2, 3)
    again = me.mgr.sync_now()
    assert again["ok"] and again["sent_lines"] == 2
    assert [p.number for p in state.pulls(REPO)] == [1]  # no new PR
    assert me.remote_file("ada/records", BRANCH) == me.local()
    nothing = me.mgr.sync_now()  # idempotent: no commit, no PR
    assert nothing["ok"] and not nothing["committed"] and len(state.pulls(REPO)) == 1
    n_commits = state.count("commits")
    assert me.mgr.sync_now()["ok"] and state.count("commits") == n_commits
    verifier.sweep()
    assert me.remote_file(REPO, "main") == me.local()


def test_p3_rejection_is_shown_and_fixed_forward_by_a_new_commit(world, monkeypatch):
    base, state, me, verifier = world
    verifier.min_consent = "2026-12-b"  # the operator asks for a newer consent text
    me.login()
    me.study(1)
    me.consent()
    assert me.mgr.sync_now()["ok"]
    verifier.sweep()
    assert state.pulls(REPO)[0].labels == ["rejected"]
    assert me.mgr.sync_now()["ok"]
    status = me.mgr.sync_status()
    assert status["rejected"] and status["reject_codes"] == ["E_CONSENT"] and status["pr_pending"]

    # The app is updated to the newer consent text. The learner agrees again: a forward commit.
    monkeypatch.setattr(sync_mod, "CONSENT_VERSION", "2026-12-b")
    assert me.mgr.grant_consent(list(sync_mod.pf.CONSENT_ITEMS))["ok"]
    fixed = me.mgr.sync_now()
    assert fixed["ok"] and fixed["profile_sent"] and len(state.pulls(REPO)) == 1
    verifier.sweep()
    pr = state.pulls(REPO)[0]
    assert pr.merged and pr.labels == []
    final = me.mgr.sync_now()
    assert final["ok"] and me.mgr.sync_status()["reject_codes"] == []
    assert me.mgr.sync_status()["pr_merged"]


def test_p4_deleted_fork_is_made_again_and_stale_branch_is_reset(world):
    base, state, me, verifier = world
    me.login()
    me.study(1, 2)
    me.consent()
    assert me.mgr.sync_now()["ok"]
    verifier.sweep()
    # The learner deletes the fork, then studies more. Local files are the source of truth.
    del state.gh.repos["ada/records"]
    me.study(3)
    redone = me.mgr.sync_now()
    assert redone["ok"] and redone["fork_created"] and redone["merged_pr"] == 1
    assert redone["sent_lines"] == 1  # only the tail that main does not have
    assert me.remote_file("ada/records", BRANCH) == me.local()
    assert [p.number for p in state.pulls(REPO)] == [1, 2]
    verifier.sweep()

    # A commit that main never got (another device, a lost merge) is left on the branch after
    # the merge: the branch is moved back to main and the own file is written again.
    stray = commit_files(
        base, state.issue_user_token(ADA), "ada/records", BRANCH, {f"learners/{ADA}/stray.txt": "x"}
    )
    assert stray.status == 200
    me.study(4)
    reset = me.mgr.sync_now()
    assert reset["ok"] and reset["merged_pr"] == 2 and reset["resync"] == "recreated"
    assert me.remote_file("ada/records", BRANCH) == me.local()
    assert (
        call(base, None, "GET", f"/repos/ada/records/contents/learners/{ADA}/stray.txt").status
        == 404
    )
    verifier.sweep()
    assert me.remote_file(REPO, "main") == me.local() and me.local().count(b"\n") == 4


def test_p6_first_sync_from_a_stale_fork_still_reaches_a_pr(world):
    base, state, me, verifier = world
    state.stale_fork_refuses_ref = True
    # The fork is made, then the operator moves main on (a roster file, a merged PR).
    forked = call(base, state.issue_user_token(ADA), "POST", f"/repos/{REPO}/forks", {})
    assert forked.status == 202
    ahead = commit_files(base, state.issue_user_token(OP), REPO, "main", {"roster.yml": "ada\n"})
    assert ahead.status == 200
    assert state.branch_sha("ada/records") != state.branch_sha(REPO)
    me.login()
    me.study(1, 2)
    me.consent()
    first = me.mgr.sync_now()
    assert first["ok"] and first["committed"] and first["sent_lines"] == 2
    assert [p.number for p in state.pulls(REPO)] == [1]
    assert me.remote_file("ada/records", BRANCH) == me.local()
    # The branch was caught up with the operator's main by merge-upstream.
    assert state.files_at("ada/records", BRANCH)["roster.yml"] == b"ada\n"
    verifier.sweep()
    assert me.remote_file(REPO, "main") == me.local()


def test_p5_no_request_reaches_github_before_consent(world):
    base, state, me, verifier = world
    me.login()  # the device flow and GET /user are the only calls
    me.study(1, 2)
    seen = list(state.requests)
    assert me.mgr.sync_now()["skipped"] == "no_consent"
    text = me.mgr.consent_text()
    assert (
        text["public_warning"]["ko"].startswith("공개 경고")
        and text["preview"]["unsent_lines"] == 2
    )
    assert "PUBLIC" in text["public_warning"]["en"] and text["sample_line"]
    assert me.mgr.sync_status()["state"] == "K0"
    assert list(state.requests) == seen and "ada/records" not in state.gh.repos
    me.consent()  # a consent alone sends nothing either
    assert list(state.requests) == seen and state.pulls(REPO) == []


def test_p7_secondary_rate_limit_waits_and_retries_and_never_asks_for_a_new_login(world):
    base, state, me, verifier = world
    me.login()
    me.study(1, 2)
    me.consent()
    state.fail_once["*"] = ["403rl", "403rl"]  # a whole class syncs at the same moment
    slept = len(me.clock.sleeps)
    done = me.mgr.sync_now()
    assert done["ok"] and done["committed"] and not done["relogin_required"]
    assert me.clock.sleeps[slept : slept + 2] == [float(state.retry_after_s)] * 2
    assert me.remote_file("ada/records", BRANCH) == me.local()

    # A limit that does not lift ends in E_BUSY (not E_AUTH): the lines stay local and are kept.
    me.study(3)
    state.fail["*"] = "403rl"
    stuck = me.mgr.sync_now()
    assert not stuck["ok"] and stuck["error"]["code"] == "E_BUSY" and not stuck["relogin_required"]
    state.fail.pop("*")
    assert me.mgr.sync_now()["ok"] and me.remote_file("ada/records", BRANCH) == me.local()


def test_p8_a_repo_that_is_not_the_fork_and_a_fork_that_never_gets_ready_are_refused(world):
    base, state, me, verifier = world
    me.login()
    me.study(1)
    me.consent()
    # The learner already owns a repo with the fork's name that is not a fork of the operator's.
    state.create_repo(ADA, "records", {"README.md": "mine\n"})
    clash = me.mgr.sync_now()
    assert not clash["ok"] and clash["error"]["code"] == "E_FORK_CONFLICT"
    assert state.pulls(REPO) == [] and me.offsets() == {}

    # With the clash gone, a fork that stays "not found" is given up after a bounded wait.
    del state.gh.repos["ada/records"]
    state.fork_pending_polls = 10_000
    slept = len(me.clock.sleeps)
    late = me.mgr.sync_now()
    assert not late["ok"] and late["error"]["code"] == "E_FORK_TIMEOUT"
    assert len(me.clock.sleeps) - slept >= 2 and state.pulls(REPO) == []
