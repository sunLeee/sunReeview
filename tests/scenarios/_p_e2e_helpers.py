"""Helpers for the profile P scenarios: a tiny REST client for the fake GitHub.

The client is test code only. It lets a scenario act as the operator, a learner or an
attacker against ``_fake_github`` without going through any lane's production code.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class Reply:
    status: int
    doc: object
    headers: dict[str, str]


def call(base: str, token: str | None, method: str, path: str, body: dict | None = None) -> Reply:
    """One REST call. Never raises on an HTTP error status."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    try:
        with urllib.request.urlopen(req) as resp:
            raw, status, headers = resp.read(), resp.status, dict(resp.headers)
    except urllib.error.HTTPError as err:
        raw, status, headers = err.read(), err.code, dict(err.headers)
    return Reply(status, json.loads(raw) if raw else None, headers)


def commit_files(
    base: str,
    token: str,
    repo: str,
    branch: str,
    files: dict[str, str | None],
    message: str = "learner sync",
) -> Reply:
    """Commit ``files`` on a branch as a client would: blob, tree, commit, ref update."""
    tip = call(base, token, "GET", f"/repos/{repo}/git/ref/heads/{branch}").doc["object"]["sha"]
    base_tree = call(base, token, "GET", f"/repos/{repo}/git/commits/{tip}").doc["tree"]["sha"]
    entries = []
    for path, text in files.items():
        if text is None:
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
            continue
        blob = call(base, token, "POST", f"/repos/{repo}/git/blobs", {"content": text})
        entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob.doc["sha"]})
    tree = call(
        base, token, "POST", f"/repos/{repo}/git/trees", {"base_tree": base_tree, "tree": entries}
    )
    made = call(
        base,
        token,
        "POST",
        f"/repos/{repo}/git/commits",
        {"message": message, "tree": tree.doc["sha"], "parents": [tip]},
    )
    return call(
        base,
        token,
        "PATCH",
        f"/repos/{repo}/git/refs/heads/{branch}",
        {"sha": made.doc["sha"], "force": False},
    )


def read_file(base: str, token: str | None, repo: str, path: str, ref: str) -> bytes | None:
    got = call(base, token, "GET", f"/repos/{repo}/contents/{path}?ref={ref}")
    if got.status != 404:
        assert got.status == 200, got
    return None if got.status == 404 else base64.b64decode(got.doc["content"])


def fork_and_branch(base: str, token: str, upstream: str, login: str, branch: str) -> str:
    """Fork ``upstream``, wait until it is ready and create ``branch`` from main."""
    fork = call(base, token, "POST", f"/repos/{upstream}/forks", {"default_branch_only": True})
    assert fork.status == 202, fork
    full = fork.doc["full_name"]
    for _ in range(10):
        if call(base, token, "GET", f"/repos/{full}").status == 200:
            break
    main = call(base, token, "GET", f"/repos/{full}/git/ref/heads/main").doc["object"]["sha"]
    made = call(
        base,
        token,
        "POST",
        f"/repos/{full}/git/refs",
        {"ref": f"refs/heads/{branch}", "sha": main},
    )
    assert made.status == 201, made
    return full


def open_pr(base: str, token: str, upstream: str, login: str, branch: str, title: str) -> Reply:
    return call(
        base,
        token,
        "POST",
        f"/repos/{upstream}/pulls",
        {"title": title, "head": f"{login}:{branch}", "base": "main"},
    )
