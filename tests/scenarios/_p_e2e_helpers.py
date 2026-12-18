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


# --- the end to end world: operator repo, learner apps, validator, dashboard --------------------

from collections.abc import Callable  # noqa: E402
from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402

from _fake_github import start_fake_github  # noqa: E402
from _relay_helpers import NOW_S  # noqa: E402
from _sync_client_helpers import CARD, DECK, T0, Clock, make_rev  # noqa: E402

from sunreeview.app.devflow import urllib_http  # noqa: E402
from sunreeview.app.sync import SyncManager  # noqa: E402
from sunreeview.app.syncstate import DeviceInfo  # noqa: E402
from sunreeview.stats.teacher import OpsReader  # noqa: E402
from sunreeview.store import cache as ca  # noqa: E402
from sunreeview.store import contentrepo as cr  # noqa: E402
from sunreeview.store import rebuild as rb  # noqa: E402
from sunreeview.store.eventlog import EventLogWriter, LocalLayout  # noqa: E402
from sunreeview.store.profile import CONSENT_ITEMS  # noqa: E402
from sunreeview.validator.__main__ import main as validator_main  # noqa: E402
from sunreeview.validator.init_repo import init_records_repo  # noqa: E402

__all__ = ["CARD", "DECK", "T0"]

OPERATOR = 100
OPERATOR_REPO = "operator/records"
TOKEN_ENV = "SUNREEVIEW_TEST_E2E_VALIDATOR_TOKEN"
TODAY = date(2026, 12, 17)
NOW_MS = 1_797_508_800_000  # 2026-12-17 12:00 UTC


def _roster(ids: list[int]) -> str:
    roster = cr.Roster()
    for learner_id in ids:
        roster = roster.with_status(
            learner_id, "active", on=date(2026, 12, 17), enrolled=date(2026, 12, 17)
        )
    return roster.dumps()


class Operator:
    """The operator: a public repo made by ``init_records_repo`` and a validator token."""

    def __init__(
        self,
        tmp_path: Path,
        listed: list[int],
        *,
        prepare: Callable[[Path], None] | None = None,
    ) -> None:
        self.base, self.state, self._stop = start_fake_github(with_keys=False)
        self.state.add_user(OPERATOR, "operator")
        root = tmp_path / "skeleton"
        init_records_repo(root, records_repo=OPERATOR_REPO, title="E2E course")
        if prepare is not None:
            prepare(root)  # a test changes the local folder like the operator would
        files = {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*"))
            if p.is_file()
        }
        files["roster.yml"] = _roster(listed).encode()
        self.state.create_repo(OPERATOR, "records", files)
        self.token = self.state.issue_user_token(OPERATOR)
        self.tmp = tmp_path

    def stop(self) -> None:
        self._stop()

    def sweep(self, monkeypatch) -> list[str]:
        """One run of the validator (the scheduled Actions job) against the fake."""
        monkeypatch.setenv(TOKEN_ENV, self.token)
        out: list[str] = []
        code = validator_main(
            ["--repo", OPERATOR_REPO, "--api-base", self.base, "--token-env", TOKEN_ENV, "--once"],
            now_ms=lambda: int(NOW_S * 1000),
            log=out.append,
        )
        assert code == 0, out
        return out

    def main_files(self) -> dict[str, bytes]:
        return self.state.files_at(OPERATOR_REPO, "main")

    def dashboard(self, name: str = "records") -> OpsReader:
        """The operator dashboard reading the merged main exported to a folder."""
        folder = self.state.materialize(OPERATOR_REPO, self.tmp / name)
        return OpsReader(folder, today=lambda: TODAY, now_ms=lambda: NOW_MS)


class PLearner:
    """One learner install: the real ``SyncManager`` (profile P) pointed at the fake GitHub."""

    def __init__(self, op: Operator, tmp_path: Path, uid: int, login: str, device: str) -> None:
        self.op, self.uid, self.login = op, uid, login
        self.op.state.add_user(uid, login)
        self.root = tmp_path / f"app-{login}"
        self.layout = LocalLayout.for_user(self.root, str(uid))
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        DeviceInfo(device_id=device).save(self.layout.data_dir / "device.json")
        self.device = device
        self.clock = Clock()
        self._ms = T0
        self.mgr = SyncManager(
            self.root,
            client_id=op.state.client_id,
            operator_repo=OPERATOR_REPO,
            api_base=op.base,
            github_base=op.base,
            http=urllib_http,
            now=self.clock.now,
            sleep=self.clock.sleep,
        )

    def _tick(self) -> int:
        self._ms += 1000
        return self._ms

    def login_and_consent(self) -> None:
        start = self.mgr.login_start()
        self.op.state.approve_device(start["user_code"], self.uid)
        self.clock.advance(start["interval"] + 1)
        assert self.mgr.login_poll()["status"] == "ok"
        assert self.mgr.grant_consent(list(CONSENT_ITEMS))["ok"]

    def study(self, count: int) -> None:
        with EventLogWriter(
            self.layout, self.device, clock=lambda: self._tick(), durable=False
        ) as writer:
            for _ in range(count):
                writer.append_new(lambda seq, ts: make_rev(seq, ts, 1))

    def sync(self) -> dict:
        return self.mgr.sync_now()

    def local_answers(self) -> int:
        """Reviews in this learner's own cache (the numbers the app itself would show)."""
        conn = ca.connect(self.layout.cache_path)
        try:
            rb.update_cache(conn, self.layout.events_root)
            return conn.execute("SELECT count(*) FROM events WHERE k = 'rev'").fetchone()[0]
        finally:
            conn.close()


def dashboard_answers(reader: OpsReader, learner_id: int) -> int:
    got = reader.learner(learner_id)
    assert got is not None and got["detail"] is not None, got
    return int(got["detail"]["totals"]["answers"])
