"""Helpers of the validator scenarios (profile P): a fake GitHub with an operator repository.

The operator repository comes from ``sunreeview ops init-records-repo`` (real files). A learner
forks it, commits files on ``learner/<id>`` of the fork and opens a pull request, all through
the REST endpoints of the fake. The validator runs in process against the fake's ``api_base``.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from _fake_github import start_fake_github
from _relay_helpers import DEV, MONTH_FILE, NOW_S, lines, profile_dict

from sunreeview.store import contentrepo as cr
from sunreeview.validator.__main__ import main as validator_main
from sunreeview.validator.init_repo import init_records_repo

OPERATOR_ID = 100
REPO = "operator/records"
TOKEN_ENV = "SUNREEVIEW_TEST_VALIDATOR_TOKEN"
__all__ = ["DEV", "MONTH_FILE", "NOW_S", "lines", "profile_dict"]


def profile_bytes(learner_id: int, **kw: object) -> bytes:
    from sunreeview.store import profile as pf

    return pf.Profile.from_dict(profile_dict(learner_id, **kw)).to_bytes()


def roster_text(**status_by_id: str) -> str:
    roster = cr.Roster()
    for learner_id, status in status_by_id.items():
        roster = roster.with_status(
            int(learner_id), status, on=date(2026, 12, 20), enrolled=date(2026, 12, 17)
        )
    return roster.dumps()


@dataclass
class World:
    base: str
    state: object
    stop: object
    token: str
    skeleton: dict[str, bytes]
    log: list[str] = field(default_factory=list)

    def http(self, method: str, path: str, token: str, body: object = None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Accept", "application/vnd.github+json")
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            return exc.code, json.loads(raw) if raw else None

    def set_roster(self, **status_by_id: str) -> None:
        self.state.push_files(REPO, "main", {"roster.yml": roster_text(**status_by_id)})

    def open_pr(
        self,
        learner_id: int,
        files: dict[str, bytes | None],
        *,
        opener: int | None = None,
        branch: str | None = None,
    ) -> int:
        """Fork (once), commit ``files`` on the learner branch and open a pull request."""
        login = f"user{learner_id}"
        token = self.state.issue_user_token(learner_id)
        branch = branch or f"learner/{learner_id}"
        status, _ = self.http("POST", f"/repos/{REPO}/forks", token, {"default_branch_only": True})
        assert status in (200, 202), status
        fork = f"{login}/records"
        main_sha = self.state.branch_sha(fork, "main")
        if branch not in self.state.repo(fork).refs:
            status, _ = self.http(
                "POST",
                f"/repos/{fork}/git/refs",
                token,
                {"ref": f"refs/heads/{branch}", "sha": main_sha},
            )
            assert status == 201, status
        self.state.push_files(fork, branch, files, message=f"learner {learner_id}")
        opener_token = self.state.issue_user_token(opener or learner_id)
        status, pr = self.http(
            "POST",
            f"/repos/{REPO}/pulls",
            opener_token,
            {"title": f"records of {learner_id}", "head": f"{login}:{branch}", "base": "main"},
        )
        assert status == 201, (status, pr)
        return int(pr["number"])

    def sweep(self, monkeypatch) -> list[str]:
        monkeypatch.setenv(TOKEN_ENV, self.token)
        out: list[str] = []
        code = validator_main(
            [
                "--repo",
                REPO,
                "--api-base",
                self.base,
                "--token-env",
                TOKEN_ENV,
                "--once",
            ],
            now_ms=lambda: int(NOW_S * 1000),
            log=out.append,
        )
        assert code == 0, out
        self.log.extend(out)
        return out

    def pull(self, number: int):
        return self.state.repo(REPO).pulls[number]

    def main_files(self) -> dict[str, bytes]:
        return self.state.files_at(REPO, "main")


def make_world(tmp_path: Path, *, join_code: str | None = None, **roster: str) -> World:
    base, state, stop = start_fake_github(with_keys=False)
    state.add_user(OPERATOR_ID, "operator")
    for uid in (1001, 1002, 1003, 1004, 1005, 1006):
        state.add_user(uid, f"user{uid}")
    root = tmp_path / "skeleton"
    init_records_repo(root, records_repo=REPO, title="Scenario course", join_code=join_code)
    skeleton = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }
    skeleton["roster.yml"] = roster_text(**roster).encode()
    state.create_repo(OPERATOR_ID, "records", skeleton)
    return World(base, state, stop, state.issue_user_token(OPERATOR_ID), skeleton)


def event_files(learner_id: int, first_seq: int = 1, count: int = 2, *, prior: bytes = b""):
    """Files of a good submission: consent profile plus ``count`` review lines."""
    prefix = f"learners/{learner_id}"
    return {
        f"{prefix}/profile.json": profile_bytes(learner_id),
        f"{prefix}/events/{DEV}/{MONTH_FILE}": prior + lines(first_seq, count),
    }
