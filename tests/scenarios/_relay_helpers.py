"""Helpers of the relay scenarios (R1-R5): a local bare origin, an operator clone, a relay app.

Everything is real except the identity check: ``FakeAuthenticator`` maps the token ``t-<id>``
to the id. The origin is a local bare git repository, the relay talks to it through its path.
Clocks are passed in, nothing reads the wall clock.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from _consent_helpers import AT1, MIN_CONSENT, T0, review
from starlette.testclient import TestClient

from sunreeview import events as ev
from sunreeview.relay.app import create_app
from sunreeview.relay.auth import AuthError
from sunreeview.relay.repo import RecordsClone
from sunreeview.store import contentrepo as cr
from sunreeview.store import profile as pf

DEV = "d-aaaaaaaaaaaa"
DEV2 = "d-bbbbbbbbbbbb"
MONTH_FILE = "2026-12.jsonl"
NOW_S = (T0 + 3_600_000) / 1000
_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "operator",
    "GIT_AUTHOR_EMAIL": "op@example.org",
    "GIT_COMMITTER_NAME": "operator",
    "GIT_COMMITTER_EMAIL": "op@example.org",
}


def git(cwd: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **_GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise AssertionError(f"git {args} failed: {proc.stderr}")
    return proc.stdout.strip()


class FakeAuthenticator:
    """The token ``t-<id>`` belongs to learner ``<id>``. Anything else is bad."""

    def authenticate(self, token: str) -> int:
        if token.startswith("t-") and token[2:].isdigit():
            return int(token[2:])
        raise AuthError("bad token")


def course_json(mode: str = "pending", merge_interval_s: int = 1) -> str:
    return cr.Course(
        course_id="c7q2m4x5ab3k",
        title="Scenario course",
        transport="relay",
        relay_url="https://relay.example.org",
        records_repo=None,
        deck_repos=(),
        enrollment_mode=mode,
        v_max=1,
        min_app="0.1.0",
        min_consent=MIN_CONSENT,
        stale_days=7,
        merge_interval_s=merge_interval_s,
    ).dumps()


def roster_text(**status_by_id: str) -> str:
    """``roster_text(**{"1001": "active"})`` -> roster.yml text."""
    roster = cr.Roster()
    for learner_id, status in status_by_id.items():
        roster = roster.with_status(
            int(learner_id), status, on=date(2026, 12, 20), enrolled=date(2026, 12, 17)
        )
    return roster.dumps()


@dataclass
class Operator:
    """The operator's working clone of the records repository."""

    work: Path

    def write(self, rel: str, text: str, message: str) -> None:
        target = self.work / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        git(self.work, "add", "--", rel)
        git(self.work, "commit", "-q", "-m", message)

    def set_roster(self, **status_by_id: str) -> None:
        git(self.work, "pull", "-q", "--no-rebase", "--no-edit", "origin", "main")
        self.write("roster.yml", roster_text(**status_by_id), "Update roster")
        git(self.work, "push", "-q", "origin", "main")

    def push_commit(self, name: str) -> None:
        """Move origin/main with an unrelated commit."""
        git(self.work, "pull", "-q", "--no-rebase", "--no-edit", "origin", "main")
        self.write(f"notes/{name}.txt", name, f"Note {name}")
        git(self.work, "push", "-q", "origin", "main")


def make_origin(
    tmp_path: Path, *, mode: str = "pending", interval: int = 1, **roster: str
) -> tuple[Path, Operator]:
    """A bare origin with ``main`` holding course.json, roster.yml and .gitattributes."""
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    work = tmp_path / "operator"
    git(tmp_path, "clone", "-q", str(bare), str(work))
    git(work, "checkout", "-q", "-b", "main")
    op = Operator(work)
    op.write(".gitattributes", "* -text\nlearners/**/*.jsonl merge=binary\n", "Attributes")
    op.write("course.json", course_json(mode, interval), "Course")
    op.write("roster.yml", roster_text(**roster), "Roster")
    git(work, "push", "-q", "origin", "main")
    return bare, op


class RacingClone(RecordsClone):
    """A clone whose first push is preceded by an operator commit (main moved meanwhile)."""

    before_push = None

    def push(self, branches: list[str]) -> str:
        hook, self.before_push = self.before_push, None
        if hook is not None:
            hook()
        return super().push(branches)


@dataclass
class Relay:
    bare: Path
    operator: Operator
    repo: RecordsClone
    client: TestClient
    tmp_path: Path
    clock: list[float] = field(default_factory=lambda: [NOW_S])

    @property
    def service(self):
        return self.client.app.state.service

    def branch_tip(self, learner_id: int) -> str:
        return git(
            self.repo.clone_dir, "rev-parse", "-q", "--verify", f"learner/{learner_id}", check=False
        )

    def origin_file(self, rel: str, ref: str = "main") -> bytes | None:
        proc = subprocess.run(
            ["git", "show", f"{ref}:{rel}"], cwd=self.bare, capture_output=True, check=False
        )
        return proc.stdout if proc.returncode == 0 else None

    def origin_ref(self, ref: str) -> str:
        return git(self.bare, "rev-parse", "-q", "--verify", ref, check=False)

    def post(
        self,
        learner_id: int,
        files: list[dict],
        profile: object = None,
        *,
        token: str | None = None,
    ):
        body = {"format_version": 1, "files": files, "profile": profile}
        headers = {"Authorization": f"Bearer {token or f't-{learner_id}'}"}
        return self.client.post("/v1/sync", json=body, headers=headers)

    def get(self, learner_id: int, url: str, **params):
        return self.client.get(
            url, params=params, headers={"Authorization": f"Bearer t-{learner_id}"}
        )


def make_relay(
    tmp_path: Path,
    *,
    mode: str = "pending",
    interval: int = 1,
    clone_cls=RecordsClone,
    **roster: str,
) -> Relay:
    bare, op = make_origin(tmp_path, mode=mode, interval=interval, **roster)
    repo = clone_cls(str(bare), tmp_path / "relay-clone")
    repo.ensure_clone()
    clock = [NOW_S]
    app = create_app(
        repo,
        FakeAuthenticator(),
        now=lambda: clock[0],
        min_interval_s=0.0,
        data_dir=tmp_path / "relay-data",
    )
    return Relay(bare, op, repo, TestClient(app), tmp_path, clock)


# -- request bodies ---------------------------------------------------------


def lines(first_seq: int, count: int, *, ts0: int = T0) -> bytes:
    """``count`` valid review lines of device DEV, seq from ``first_seq``."""
    out = b""
    for seq in range(first_seq, first_seq + count):
        out += ev.serialize_line(review(seq, ts0 + seq * 1000), device_id=DEV)
    return out


def file_entry(base: bytes, append: bytes, *, device: str = DEV, name: str = MONTH_FILE) -> dict:
    return {
        "path": f"events/{device}/{name}",
        "base": {"size": len(base), "sha256": hashlib.sha256(base).hexdigest()},
        "append": append.decode("utf-8"),
    }


def profile_dict(learner_id: int, *, off: bool = False) -> dict:
    """The profile of a learner who consented (rev 1), or who then switched sync off (rev 2)."""
    p = pf.grant_consent(learner_id, "octocat", AT1, version=MIN_CONSENT)
    if off:
        p = pf.turn_sync_off(p, "2026-12-18T08:00:00Z", min_consent=MIN_CONSENT)
    return p.to_dict()
