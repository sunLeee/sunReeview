"""Scenarios V1 to V3 of the Actions validator (profile P): merge, reject, wait for the roster."""

from __future__ import annotations

import pytest
from _p_validator_helpers import DEV, MONTH_FILE, REPO, event_files, lines, make_world


@pytest.fixture
def world(tmp_path):
    w = make_world(tmp_path, **{"1001": "active", "1004": "active", "1005": "active"})
    yield w
    w.stop()


def labels(pr) -> list[str]:
    return sorted(pr.labels)


def codes_commented(pr) -> str:
    return "\n".join(c["body"] for c in pr.comments)


def test_v1_valid_pr_is_merged_once_with_pinned_sha(world, monkeypatch):
    number = world.open_pr(1001, event_files(1001))
    head = world.pull(number)
    out = world.sweep(monkeypatch)
    assert out == [f"pr #{number}: merged ({world.pull(number).merge_commit_sha[:12]})"]
    files = world.main_files()
    assert f"learners/1001/events/{DEV}/{MONTH_FILE}" in files
    assert files["learners/1001/profile.json"].startswith(b"{")
    assert world.pull(number).merged and head.state == "closed"
    assert world.state.count("merge") == 1
    tip = world.state.branch_sha(REPO)
    assert world.sweep(monkeypatch) == []  # nothing is open: the second run changes nothing
    assert world.state.branch_sha(REPO) == tip and world.state.count("merge") == 1


def test_v2_violations_are_rejected_with_codes_and_never_merged(world, monkeypatch):
    # another learner's folder, a workflow file, a forged author, an append-only break
    other = world.open_pr(1001, event_files(1002))
    flow = world.open_pr(1003, {".github/workflows/validate-records.yml": "on: push\n"})
    forged = world.open_pr(1005, event_files(1005), opener=1006)
    good = world.open_pr(1004, event_files(1004))
    world.sweep(monkeypatch)
    assert world.pull(good).merged
    # 1004 rewrites the merged file instead of appending
    bad = dict(event_files(1004))
    bad[f"learners/1004/events/{DEV}/{MONTH_FILE}"] = lines(1, 2).replace(b"1000", b"2000")
    broken = world.open_pr(1004, bad)
    before = world.state.branch_sha(REPO)
    world.sweep(monkeypatch)
    expect = {other: "E_AUTHOR", flow: "E_PATH", forged: "E_AUTHOR", broken: "E_APPEND"}
    for number, code in expect.items():
        pr = world.pull(number)
        assert not pr.merged and pr.state == "open"
        assert labels(pr) == ["rejected"]
        assert code in codes_commented(pr)
    assert world.state.branch_sha(REPO) == before
    seen = {n: len(world.pull(n).comments) for n in expect}
    world.sweep(monkeypatch)  # same state, same verdicts: no repeated comment
    assert {n: len(world.pull(n).comments) for n in expect} == seen
    assert world.state.branch_sha(REPO) == before


def test_v3_unlisted_learner_waits_then_merges_after_roster_add(world, monkeypatch):
    number = world.open_pr(1002, event_files(1002))
    out = world.sweep(monkeypatch)
    assert out == [f"pr #{number}: pending (learner is not on the roster)"]
    assert labels(world.pull(number)) == ["pending-approval"] and not world.pull(number).merged
    world.sweep(monkeypatch)
    assert len(world.pull(number).labels) == 1  # the label is added once
    world.set_roster(**{"1001": "active", "1002": "active"})
    world.sweep(monkeypatch)
    assert world.pull(number).merged
    assert "pending-approval" not in world.pull(number).labels
    assert "learners/1002/profile.json" in world.main_files()
