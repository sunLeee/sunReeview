"""Helpers of the profile P client scenarios: a learner install and a test verifier.

The learner side is the real ``SyncManager`` (default transport: fork and pull request) over real
HTTP on 127.0.0.1 against ``_fake_github``. The verifier plays the operator's Actions workflow:
it reads the open pull requests as data and labels, comments and merges through the REST API
with the operator's token. It is test code and checks only a few rules of V01-V16.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from _fake_github import FakeGitHubState
from _p_e2e_helpers import call, read_file
from _sync_client_helpers import DEV_A, T0, Clock, make_rev

from sunreeview import events as ev
from sunreeview.app.syncstate import DeviceInfo, SyncState
from sunreeview.store.eventlog import EventLogWriter, LocalLayout
from sunreeview.store.profile import CONSENT_ITEMS

OP, ADA = 1, 31337
REPO = "op/records"
BRANCH = f"learner/{ADA}"


class Verifier:
    """The operator's workflow in one function: ``sweep`` once, like one ``schedule`` run."""

    def __init__(self, base: str, token: str, *, min_consent: str = "2026-12-a") -> None:
        self.base, self.token = base, token
        self.min_consent = min_consent
        self.roster: set[int] | None = None  # None: everybody is allowed
        self.merged: list[int] = []

    def _call(self, method: str, path: str, body: dict | None = None):
        return call(self.base, self.token, method, path, body)

    def problems(self, pr: dict[str, Any]) -> list[str]:
        uid = pr["user"]["id"]
        head = pr["head"]
        codes: list[str] = []
        if head["repo"]["owner"]["id"] != uid:
            codes.append("E_AUTHOR")
        n = pr["number"]
        for item in self._call("GET", f"/repos/{REPO}/pulls/{n}/files").doc:
            path = item["filename"]
            prefix = f"learners/{uid}/"
            if not path.startswith(prefix):
                codes.append("E_PATH")
                continue
            data = read_file(self.base, self.token, head["repo"]["full_name"], path, head["ref"])
            before = read_file(self.base, self.token, REPO, path, "main")
            if path.endswith(".jsonl"):
                dev = path.split("/")[3]
                if before is not None and not (data or b"").startswith(before):
                    codes.append("E_APPEND")
                for raw in (data or b"").split(b"\n")[:-1]:
                    try:
                        ev.parse_line(raw, device_id=dev)
                    except ev.EventError:
                        codes.append("E_SCHEMA")
                        break
            elif path.endswith("profile.json"):
                version = json.loads(data or b"{}").get("consent", {}).get("version", "")
                if version < self.min_consent:
                    codes.append("E_CONSENT")
        return list(dict.fromkeys(codes))

    def sweep(self) -> None:
        listing = self._call("GET", f"/repos/{REPO}/pulls?state=open").doc
        for item in listing:
            n = item["number"]
            pr = self._call("GET", f"/repos/{REPO}/pulls/{n}").doc
            labels = {lab["name"] for lab in pr["labels"]}
            if self.roster is not None and pr["user"]["id"] not in self.roster:
                if "pending-approval" not in labels:
                    self._call(
                        "POST", f"/repos/{REPO}/issues/{n}/labels", {"labels": ["pending-approval"]}
                    )
                continue
            codes = self.problems(pr)
            if codes:
                if "rejected" not in labels:
                    self._call("POST", f"/repos/{REPO}/issues/{n}/labels", {"labels": ["rejected"]})
                self._call(
                    "POST",
                    f"/repos/{REPO}/issues/{n}/comments",
                    {"body": "rejected: " + " ".join(codes)},
                )
                continue
            for stale in labels & {"rejected", "pending-approval"}:
                self._call("DELETE", f"/repos/{REPO}/issues/{n}/labels/{stale}")
            done = self._call(
                "PUT",
                f"/repos/{REPO}/pulls/{n}/merge",
                {"merge_method": "merge", "sha": pr["head"]["sha"]},
            )
            assert done.status == 200, done
            self.merged.append(n)


class PLearner:
    """One learner install on a data folder: the study code and the real ``SyncManager``."""

    def __init__(self, tmp_path: Path, base: str, state: FakeGitHubState) -> None:
        from sunreeview.app.sync import SyncManager

        self.state, self.base = state, base
        self.layout = LocalLayout.for_user(tmp_path, str(ADA))
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        DeviceInfo(device_id=DEV_A).save(self.layout.data_dir / "device.json")
        self.clock = Clock()
        self._ms = T0
        self.mgr = SyncManager(
            tmp_path,
            client_id=state.client_id,
            operator_repo=REPO,
            api_base=base,
            github_base=base,
            now=self.clock.now,
            sleep=self.clock.sleep,
        )

    @property
    def device(self) -> str:
        info = DeviceInfo.load(self.layout.data_dir / "device.json")
        assert info.device_id is not None
        return info.device_id

    def _tick(self) -> int:
        self._ms += 1000
        return self._ms

    def study(self, *ivls: int) -> None:
        with EventLogWriter(self.layout, self.device, clock=self._tick, durable=False) as w:
            for ivl in ivls:
                w.append_new(lambda seq, ts, ivl=ivl: make_rev(seq, ts, ivl))

    def login(self) -> None:
        start = self.mgr.login_start()
        assert start["ok"]
        self.state.approve_device(start["user_code"], ADA)
        self.clock.advance(start["interval"])
        poll = self.mgr.login_poll()
        assert poll["status"] == "ok" and poll["github_id"] == ADA, poll

    def consent(self) -> None:
        assert self.mgr.grant_consent(list(CONSENT_ITEMS))["ok"]

    def local(self) -> bytes:
        folder = self.layout.events_dir(self.device)
        return b"".join(p.read_bytes() for p in sorted(folder.glob("*.jsonl")))

    def local_name(self) -> str:
        return sorted(p.name for p in self.layout.events_dir(self.device).glob("*.jsonl"))[0]

    def offsets(self) -> dict[str, int]:
        sstate = SyncState.load(self.layout.sync_state_path)
        return {p: o.size for p, o in sstate.files.items()}

    def remote_file(self, repo: str, ref: str) -> bytes | None:
        path = f"learners/{ADA}/events/{self.device}/{self.local_name()}"
        return read_file(self.base, None, repo, path, ref)
