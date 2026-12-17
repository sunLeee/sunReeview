"""Scenarios F1-F3: the fake GitHub's repository endpoints, then E1-E4 (profile P end to end).

F1-F3 walk the documented REST contract with a plain HTTP client: fork, git data, pull request,
merge. The fake is the shared contract between the lanes, so these must pass first.
"""

from __future__ import annotations

import base64

import pytest
from _fake_github import start_fake_github
from _p_e2e_helpers import call, commit_files, fork_and_branch, open_pr, read_file

OP, ADA, BOB = 1, 31337, 4242
REPO = "op/records"


@pytest.fixture
def gh():
    base, state, stop = start_fake_github(with_keys=False)
    state.add_user(OP, "op")
    state.add_user(ADA, "ada")
    state.add_user(BOB, "bob")
    state.create_repo(OP, "records", {"README.md": "records\n", "learners.json": "[]\n"})
    tokens = {u: state.issue_user_token(u) for u in (OP, ADA, BOB)}
    try:
        yield base, state, tokens
    finally:
        stop()


def test_f1_fork_commit_pull_merge_and_second_pull_on_same_branch(gh):
    base, state, tok = gh
    state.fork_pending_polls = 2
    fork = call(base, tok[ADA], "POST", f"/repos/{REPO}/forks", {"default_branch_only": True})
    assert fork.status == 202 and fork.doc["full_name"] == "ada/records" and fork.doc["fork"]
    # The new fork is not ready yet: 404 twice, then 200.
    codes = [call(base, tok[ADA], "GET", "/repos/ada/records").status for _ in range(3)]
    assert codes == [404, 404, 200]

    fork_and_branch(base, tok[ADA], REPO, "ada", "learner/31337")  # fork again: same repo
    first = commit_files(
        base, tok[ADA], "ada/records", "learner/31337", {"learners/31337/events.jsonl": "a\n"}
    )
    assert first.status == 200
    pr = open_pr(base, tok[ADA], REPO, "ada", "learner/31337", "sync")
    assert pr.status == 201 and pr.doc["user"]["id"] == ADA
    assert pr.doc["head"]["repo"]["owner"]["id"] == ADA
    n = pr.doc["number"]

    files = call(base, tok[OP], "GET", f"/repos/{REPO}/pulls/{n}/files").doc
    assert [(f["filename"], f["status"], f["additions"]) for f in files] == [
        ("learners/31337/events.jsonl", "added", 1)
    ]
    head = pr.doc["head"]["sha"]
    listed = call(base, tok[OP], "GET", f"/repos/{REPO}/pulls?state=open&head=ada:learner/31337")
    assert [p["number"] for p in listed.doc] == [n]

    merged = call(
        base,
        tok[OP],
        "PUT",
        f"/repos/{REPO}/pulls/{n}/merge",
        {"merge_method": "merge", "sha": head},
    )
    assert merged.status == 200 and merged.doc["merged"]
    after = call(base, tok[OP], "GET", f"/repos/{REPO}/pulls/{n}").doc
    assert after["state"] == "closed" and after["merged"] and after["merge_commit_sha"]
    assert read_file(base, None, REPO, "learners/31337/events.jsonl", "main") == b"a\n"
    # A merge commit with the old main and the learner head as parents.
    commit = call(base, tok[OP], "GET", f"/repos/{REPO}/git/commits/{merged.doc['sha']}").doc
    assert len(commit["parents"]) == 2 and commit["parents"][1]["sha"] == head

    # VA-C35: no new commits means no new PR; a new commit on the same branch allows one.
    again = open_pr(base, tok[ADA], REPO, "ada", "learner/31337", "sync 2")
    assert again.status == 422 and "No commits between" in again.doc["errors"][0]["message"]
    commit_files(
        base, tok[ADA], "ada/records", "learner/31337", {"learners/31337/events.jsonl": "a\nb\n"}
    )
    second = open_pr(base, tok[ADA], REPO, "ada", "learner/31337", "sync 2")
    assert second.status == 201 and second.doc["number"] == n + 1
    files2 = call(base, tok[OP], "GET", f"/repos/{REPO}/pulls/{second.doc['number']}/files").doc
    assert [(f["filename"], f["status"]) for f in files2] == [
        ("learners/31337/events.jsonl", "modified")
    ]


def test_f2_refusals_labels_comments_failure_switches(gh):
    base, state, tok = gh
    full = fork_and_branch(base, tok[ADA], REPO, "ada", "learner/31337")
    ref = f"/repos/{full}/git/refs/heads/learner/31337"
    old_tip = call(base, tok[ADA], "GET", f"/repos/{full}/git/ref/heads/learner/31337").doc[
        "object"
    ]["sha"]
    commit_files(base, tok[ADA], full, "learner/31337", {"learners/31337/e.jsonl": "x\n"})
    # Non-fast-forward without force: 422. A stranger cannot write into the fork.
    assert call(base, tok[ADA], "PATCH", ref, {"sha": old_tip, "force": False}).status == 422
    assert call(base, tok[BOB], "POST", f"/repos/{full}/git/blobs", {"content": "x"}).status == 404
    assert call(base, None, "POST", f"/repos/{full}/git/blobs", {"content": "x"}).status == 401
    # blob round trip and base64 encoding
    blob = call(
        base,
        tok[ADA],
        "POST",
        f"/repos/{full}/git/blobs",
        {"content": base64.b64encode(b"\x00\x01").decode(), "encoding": "base64"},
    )
    got = call(base, tok[ADA], "GET", f"/repos/{full}/git/blobs/{blob.doc['sha']}").doc
    assert base64.b64decode(got["content"]) == b"\x00\x01"

    pr = open_pr(base, tok[ADA], REPO, "ada", "learner/31337", "sync").doc
    n = pr["number"]
    dup = open_pr(base, tok[ADA], REPO, "ada", "learner/31337", "again")
    assert dup.status == 422 and "already exists" in dup.doc["errors"][0]["message"]
    # Only the operator labels and merges; anybody signed in may comment.
    assert (
        call(base, tok[ADA], "POST", f"/repos/{REPO}/issues/{n}/labels", {"labels": ["x"]}).status
        == 403
    )
    labels = call(
        base, tok[OP], "POST", f"/repos/{REPO}/issues/{n}/labels", {"labels": ["rejected"]}
    )
    assert [x["name"] for x in labels.doc] == ["rejected"]
    note = call(base, tok[OP], "POST", f"/repos/{REPO}/issues/{n}/comments", {"body": "V01"})
    assert note.status == 201 and note.doc["user"]["id"] == OP
    assert call(base, tok[ADA], "GET", f"/repos/{REPO}/issues/{n}/comments").doc[0]["body"] == "V01"
    assert call(base, tok[ADA], "PUT", f"/repos/{REPO}/pulls/{n}/merge", {}).status == 403
    # A pinned sha that is not the head: 409, and the PR stays open.
    stale = call(base, tok[OP], "PUT", f"/repos/{REPO}/pulls/{n}/merge", {"sha": "0" * 40})
    assert stale.status == 409
    assert call(base, tok[OP], "GET", f"/repos/{REPO}/pulls/{n}").doc["state"] == "open"

    state.retry_after_s = 11
    state.fail["merge"] = "429"
    limited = call(base, tok[OP], "PUT", f"/repos/{REPO}/pulls/{n}/merge", {})
    assert limited.status == 429 and limited.headers["Retry-After"] == "11"
    del state.fail["merge"]
    state.fail_once["pulls"] = ["500"]
    assert call(base, tok[OP], "GET", f"/repos/{REPO}/pulls").status == 500
    assert call(base, tok[OP], "GET", f"/repos/{REPO}/pulls").status == 200


def test_f3_conflict_upstream_sync_and_materialize(gh, tmp_path):
    base, state, tok = gh
    full = fork_and_branch(base, tok[ADA], REPO, "ada", "learner/31337")
    commit_files(base, tok[ADA], full, "learner/31337", {"learners/31337/e.jsonl": "x\n"})
    n = open_pr(base, tok[ADA], REPO, "ada", "learner/31337", "sync").doc["number"]
    # The operator edits the same path on main: a three-way conflict, 405, PR stays open.
    state.push_files(REPO, "main", {"learners/31337/e.jsonl": "op\n"})
    res = call(base, tok[OP], "PUT", f"/repos/{REPO}/pulls/{n}/merge", {"merge_method": "merge"})
    assert (
        res.status == 405
        and call(base, tok[OP], "GET", f"/repos/{REPO}/pulls/{n}").doc["state"] == "open"
    )
    assert (
        call(
            base, tok[OP], "PUT", f"/repos/{REPO}/pulls/{n}/merge", {"merge_method": "squash"}
        ).status
        == 405
    )

    # merge-upstream fast-forwards the fork's main; a second call has nothing to do.
    kinds = [
        call(base, tok[ADA], "POST", f"/repos/{full}/merge-upstream", {"branch": "main"}).doc[
            "merge_type"
        ]
        for _ in range(2)
    ]
    assert kinds == ["fast-forward", "none"]
    assert state.branch_sha(full, "main") == state.branch_sha(REPO, "main")

    out = state.materialize(REPO, tmp_path / "records")
    assert (out / "README.md").read_text() == "records\n"
    assert (out / "learners" / "31337" / "e.jsonl").read_text() == "op\n"
