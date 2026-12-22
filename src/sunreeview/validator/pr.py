"""The validator of pull requests (contract 11.5, rules V01-V16 of 11.2).

One sweep reads the open pull requests of the records repository through the REST API and
decides each one. The pull request is data only: its files are read as bytes and checked.
No code of the branch is run. Everything is read from the state at one ``main`` commit, so
the answer does not change while the sweep runs.

Decision per pull request, in this order:

1. author: ``user.id`` and ``head.repo.owner.id`` are the same number (V02, AP-m1);
2. paths and modes: only ``learners/<id>/profile.json`` and event part files (V01, V03);
3. roster: ``paused`` and ``erased`` are rejected, a missing entry waits (V12). When the
   course is ``open`` a missing entry is enrolled if ``join.json`` carries a valid signature
   of the join code (V17); the roster commit on ``main`` comes before the merge;
4. content: append-only against ``main`` (V06) and then the rules of ``relay.validate``
   (V04, V05, V07-V11, V13, V14);
5. merge with ``merge_method=merge`` and ``sha`` set to the validated head (409: next sweep).

A sweep is idempotent. Labels are only added when absent. A comment is only written when
no comment with the same text exists. The merge is pinned to the head sha.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sunreeview.relay.validate import Rejection, validate_submission
from sunreeview.store import contentrepo as cr
from sunreeview.validator import join
from sunreeview.validator.github_api import GitHubAPI, GitHubError

LABEL_PENDING = "pending-approval"
LABEL_REJECTED = "rejected"
MARKER = "sunreeview-validator"
MAX_PR_FILES = 3_000
# One submission touches at most about two years of month files per device (plus profile.json
# and join.json). A pull request far above this is refused before any file is read: a sweep
# would otherwise spend about two contents calls per path of a pull request that stays open.
PR_FILES_PER_DEVICE = 24
DETAIL_MAX_CHARS = 200
ALLOWED_STATUS = frozenset({"added", "modified"})
ENROLL_MISSING_TEXT = "가입 코드가 없습니다. 앱의 동기화 화면에서 가입 코드를 입력해 주세요."
ENROLL_WRONG_TEXT = "가입 코드가 맞지 않습니다. 선생님께 코드를 다시 확인해 주세요."
ENROLL_CLOSED_TEXT = "지금은 새 학습자를 받지 않습니다. 선생님께 문의해 주세요."


@dataclass(slots=True)
class Outcome:
    number: int
    status: str  # merged | pending | rejected | retry | skipped | error
    codes: list[str] = field(default_factory=list)
    detail: str = ""

    def line(self) -> str:
        codes = f" {','.join(self.codes)}" if self.codes else ""
        detail = f" ({self.detail})" if self.detail else ""
        return f"pr #{self.number}: {self.status}{codes}{detail}"


@dataclass(frozen=True, slots=True)
class Violation:
    code: str
    detail: str
    path: str | None = None
    line: int | None = None

    def text(self) -> str:
        """One comment line. Path and detail may quote submitted data: code spans only."""
        where = f"{self.path}:{self.line}" if self.path and self.line else self.path or ""
        parts = [self.code]
        if where:
            parts.append(_code_span(where))
        return f"{' '.join(parts)}: {_code_span(self.detail)}"


@dataclass(frozen=True, slots=True)
class Decision:
    """What ``Validator._decide`` found. No violation and no hold means merge."""

    violations: list[Violation]
    learner_id: int
    hold: bool = False
    enroll: bool = False
    """The learner is not on the roster and the join code was right: add the entry first."""


def _refuse(learner_id: int, *violations: Violation) -> Decision:
    return Decision(list(violations), learner_id)


class MainFolder:
    """``learners/<id>/`` of ``main`` at one commit, read through the contents API."""

    def __init__(self, api: GitHubAPI, repo: str, ref: str, learner_id: int) -> None:
        self.api, self.repo, self.ref, self.learner_id = api, repo, ref, learner_id
        self._sizes: dict[str, int] | None = None
        self._cache: dict[str, bytes | None] = {}

    def _full(self, rel: str) -> str:
        return f"learners/{self.learner_id}/{rel}"

    def sizes(self) -> dict[str, int]:
        if self._sizes is None:
            found: dict[str, int] = {}
            stack = [""]
            while stack:
                rel_dir = stack.pop()
                entries = self.api.list_dir(self.repo, self._full(rel_dir).rstrip("/"), self.ref)
                for entry in entries or []:
                    rel = f"{rel_dir}{entry.get('name')}"
                    if entry.get("type") == "dir":
                        stack.append(rel + "/")
                    elif entry.get("type") == "file":
                        found[rel] = int(entry.get("size", 0))
            self._sizes = found
        return self._sizes

    def read(self, rel: str) -> bytes | None:
        if rel not in self._cache:
            kind, data = self.api.read_file(self.repo, self._full(rel), self.ref)
            self._cache[rel] = data if kind == "file" else None
        return self._cache[rel]


class Validator:
    def __init__(
        self,
        api: GitHubAPI,
        repo: str,
        *,
        base: str = "main",
        now_ms: Callable[[], int] | None = None,
        log: Callable[[str], None] = print,
    ) -> None:
        self.api, self.repo, self.base = api, repo, base
        self.now_ms = now_ms or (lambda: int(time.time() * 1000))
        self.log = log

    # -- sweep ------------------------------------------------------------

    def run_once(self) -> list[Outcome]:
        listed = self.api.pages(f"/repos/{self.repo}/pulls?state=open&base={self.base}")
        outcomes: list[Outcome] = []
        for item in sorted(listed, key=lambda p: int(p["number"])):
            number = int(item["number"])
            try:
                outcome = self.handle(number)
            except GitHubError as exc:
                outcome = Outcome(number, "error", detail=str(exc))
            self.log(outcome.line())
            outcomes.append(outcome)
        return outcomes

    # -- one pull request -------------------------------------------------

    def handle(self, number: int) -> Outcome:
        _, pr = self.api.get(f"/repos/{self.repo}/pulls/{number}")
        if pr.get("state") != "open":
            return Outcome(number, "skipped", detail="not open")
        head_sha = str(pr["head"]["sha"])
        _, ref = self.api.get(f"/repos/{self.repo}/git/ref/heads/{self.base}")
        base_sha = str(ref["object"]["sha"])
        if self._already_rejected(number, pr, head_sha, base_sha):
            return Outcome(number, "skipped", detail="rejected already at this head and main")
        try:
            course = self._course(base_sha)
            roster = self._roster(base_sha)
        except Rejection as exc:
            return Outcome(number, "error", detail=exc.detail)

        decision = self._decide(pr, head_sha, base_sha, course, roster)
        if decision.violations:
            self._mark(
                number, pr, LABEL_REJECTED, LABEL_PENDING, (head_sha, base_sha), decision.violations
            )
            return Outcome(number, "rejected", sorted({v.code for v in decision.violations}))
        if decision.hold:
            self._mark(number, pr, LABEL_PENDING, LABEL_REJECTED, (head_sha, base_sha), None)
            return Outcome(number, "pending", detail="learner is not on the roster")
        if decision.enroll:
            try:
                self._enroll(decision.learner_id)
            except cr.RepoFormatError as exc:
                return Outcome(number, "error", detail=f"roster.yml: {exc.detail}")
        return self._merge(number, pr, (head_sha, base_sha), decision.learner_id)

    def _already_rejected(
        self, number: int, pr: dict[str, Any], head_sha: str, base_sha: str
    ) -> bool:
        """True when this head was rejected against this ``main`` and the comment says so.

        A rejected pull request stays open until the learner pushes again, so without this a
        large junk pull request would cost the same API calls on every sweep. A new head or a
        new ``main`` (roster, course or an earlier merge may change the verdict) is checked
        again. ``E_STALE`` is never skipped: it may only mean that GitHub had not computed
        the merge state yet.
        """
        if LABEL_REJECTED not in {str(lab.get("name")) for lab in pr.get("labels") or []}:
            return False
        marker = _marker(head_sha, base_sha)
        comments = self.api.pages(f"/repos/{self.repo}/issues/{number}/comments")
        return any(
            str(c.get("body", "")).startswith(marker) and "E_STALE" not in str(c.get("body", ""))
            for c in comments
        )

    def _enroll(self, learner_id: int) -> None:
        """Add the learner to ``roster.yml`` on the base branch (V17), before the merge.

        The newest ``roster.yml`` is read again, so an entry another sweep or the operator just
        made is kept. The write names the blob it replaces: a change in between is a 409 and
        the next sweep starts again. ``GITHUB_TOKEN`` of the workflow is enough, no secret.
        """
        _, raw = self.api.read_file(self.repo, "roster.yml", self.base)
        if raw is None:
            raise cr.RepoFormatError("roster.yml is missing on main")
        today = datetime.fromtimestamp(self.now_ms() / 1000, UTC).date()
        try:
            new = cr.roster_text_with_learner(raw, learner_id, today)
        except cr.RepoFormatError:
            if cr.Roster.loads(raw).get(learner_id) is not None:
                return  # listed meanwhile: nothing to add
            raise
        self.api.put_file(
            self.repo,
            "roster.yml",
            new,
            blob_sha=_blob_sha(raw),
            message=f"Enroll learner {learner_id}",
            branch=self.base,
        )

    def _course(self, ref: str) -> cr.Course:
        kind, raw = self.api.read_file(self.repo, "course.json", ref)
        if raw is None:
            raise Rejection("E_BUSY", "course.json is missing on main")
        try:
            return cr.Course.loads(raw)
        except cr.RepoFormatError as exc:
            raise Rejection("E_BUSY", f"course.json is not valid: {exc.detail}") from None

    def _roster(self, ref: str) -> cr.Roster:
        kind, raw = self.api.read_file(self.repo, "roster.yml", ref)
        if raw is None:
            raise Rejection("E_BUSY", "roster.yml is missing on main")
        try:
            return cr.Roster.loads(raw)
        except cr.RepoFormatError as exc:
            raise Rejection("E_BUSY", f"roster.yml is not valid: {exc.detail}") from None

    def _decide(
        self, pr: dict[str, Any], head_sha: str, base_sha: str, course: cr.Course, roster: cr.Roster
    ) -> Decision:
        author = pr.get("user") or {}
        head_repo = pr["head"].get("repo") or {}
        uid = author.get("id")
        owner = (head_repo.get("owner") or {}).get("id")
        if (
            not isinstance(uid, int)
            or isinstance(uid, bool)
            or uid <= 0
            or author.get("login") == "ghost"
            or owner != uid
        ):
            return _refuse(
                0, Violation("E_AUTHOR", "the author is not the owner of the head repository")
            )

        # -- paths and modes (V01, V02, V03) ----------------------------------
        file_cap = min(MAX_PR_FILES, course.limits.devices * PR_FILES_PER_DEVICE + 2)
        announced = pr.get("changed_files")
        too_many = Violation("E_SIZE", f"the pull request changes more than {file_cap} files")
        if isinstance(announced, int) and announced > file_cap:
            return _refuse(uid, too_many)  # no file listing, no contents call
        files = self.api.pages(f"/repos/{self.repo}/pulls/{pr['number']}/files")
        if len(files) > file_cap:
            return _refuse(uid, too_many)
        problems: list[Violation] = []
        paths: list[str] = []
        join_path = f"learners/{uid}/{join.JOIN_FILE}"
        has_join = False
        for item in files:
            name = str(item.get("filename"))
            status = item.get("status")
            if status not in ALLOWED_STATUS:
                problems.append(Violation("E_PATH", f"change {status!r} is not allowed", name))
                continue
            if cr.JOIN_PATH_RE.fullmatch(name):
                if name == join_path:
                    has_join = True
                else:
                    problems.append(Violation("E_AUTHOR", "the folder is not the author's", name))
                continue
            try:
                cr.check_learner_change(name, cr.LEARNER_FILE_MODE, author_id=uid)
            except cr.RepoPathError as exc:
                problems.append(Violation(exc.code, exc.detail, name))
                continue
            paths.append(name)
        try:
            cr.check_no_case_collisions(paths)
        except cr.RepoPathError as exc:
            problems.append(Violation("E_PATH", exc.detail))
        if problems:
            return Decision(problems, uid)
        if not paths:
            return _refuse(uid, Violation("E_PATH", "the pull request changes no learner file"))

        # -- roster (V12) and the join code (V17) ------------------------------
        head_full = str(head_repo["full_name"])
        decision = cr.roster_decision(roster, course.enrollment_mode, uid)
        enroll = False
        join_raw: bytes | None = None
        if has_join:
            kind, join_raw = self.api.read_file(head_full, join_path, head_sha)
            if kind != "file":
                join_raw = None
        if decision.action == "enroll":
            wrong = _join_violation(course, uid, join_raw)
            if wrong is not None:
                return _refuse(uid, wrong)
            enroll = True
        elif decision.action == "reject":
            if decision.code == "E_ERASED":
                return _refuse(uid, Violation("E_ERASED", "the learner is erased"))
            if has_join and roster.get(uid) is None and course.enrollment_mode == "closed":
                return _refuse(uid, Violation("E_ENROLL_CLOSED", ENROLL_CLOSED_TEXT))
            return _refuse(uid, Violation(decision.code or "E_ROSTER", "not allowed"))
        elif has_join and join.parse_join_file(join_raw or b"") is None:
            return _refuse(uid, Violation("E_SCHEMA", "join.json has the wrong shape", join_path))
        hold = decision.action == "hold"

        # -- content (V04-V11, V13, V14) ---------------------------------------
        prefix = f"learners/{uid}/"
        entries: list[dict[str, Any]] = []
        profile_text: str | None = None
        head_bytes: dict[str, bytes] = {}
        for name in paths:
            kind, data = self.api.read_file(head_full, name, head_sha)
            if kind != "file" or data is None:
                problems.append(Violation("E_PATH", f"the file is a {kind}, not a file", name))
                continue
            head_bytes[name] = data
            rel = name[len(prefix) :]
            if rel == "profile.json":
                try:
                    profile_text = data.decode("utf-8")
                except UnicodeDecodeError:
                    problems.append(Violation("E_SCHEMA", "not valid UTF-8", name))
                continue
            _, old = self.api.read_file(self.repo, name, base_sha)
            old = old or b""
            if not data.startswith(old):
                problems.append(Violation("E_APPEND", "the file is not an append of main", name))
                continue
            if len(data) == len(old):
                problems.append(Violation("E_SCHEMA", "the file has no new bytes", name))
                continue
            try:
                tail = data[len(old) :].decode("utf-8")
            except UnicodeDecodeError:
                problems.append(Violation("E_SCHEMA", "appended bytes are not valid UTF-8", name))
                continue
            entries.append(
                {
                    "path": rel,
                    "base": {"size": len(old), "sha256": hashlib.sha256(old).hexdigest()},
                    "append": tail,
                }
            )
        if problems:
            return Decision(problems, uid)
        body = {"format_version": 1, "files": entries, "profile": profile_text}
        folder = MainFolder(self.api, self.repo, base_sha, uid)
        try:
            plan = validate_submission(
                uid,
                body,
                folder,
                course,
                course.limits.to_event_limits(),
                now_ms=self.now_ms(),
                hold=hold,
            )
        except Rejection as exc:
            return _refuse(uid, Violation(exc.code, exc.detail, _full(uid, exc.path), exc.line))
        canonical = plan.writes.get("profile.json")
        if canonical is not None and canonical != head_bytes.get(f"{prefix}profile.json"):
            return _refuse(
                uid,
                Violation(
                    "E_SCHEMA", "profile.json is not in canonical form", f"{prefix}profile.json"
                ),
            )
        return Decision([], uid, hold=hold, enroll=enroll)

    # -- labels, comments, merge ----------------------------------------------

    def _mark(
        self,
        number: int,
        pr: dict[str, Any],
        want: str,
        drop: str,
        shas: tuple[str, str],
        violations: list[Violation] | None,
    ) -> None:
        have = {str(lab.get("name")) for lab in pr.get("labels") or []}
        if want not in have:
            self.api.request(
                "POST", f"/repos/{self.repo}/issues/{number}/labels", {"labels": [want]}
            )
        if drop in have:
            self.api.request(
                "DELETE", f"/repos/{self.repo}/issues/{number}/labels/{drop}", ok=(404,)
            )
        if violations is None:
            return
        body = _comment_body(*shas, violations)
        comments = self.api.pages(f"/repos/{self.repo}/issues/{number}/comments")
        # The marker line holds the shas: the same text for a newer main is not posted again.
        if any(_after_marker(str(c.get("body", ""))) == _after_marker(body) for c in comments):
            return
        self.api.request("POST", f"/repos/{self.repo}/issues/{number}/comments", {"body": body})

    def _merge(
        self, number: int, pr: dict[str, Any], shas: tuple[str, str], learner_id: int
    ) -> Outcome:
        head_sha = shas[0]
        have = {str(lab.get("name")) for lab in pr.get("labels") or []}
        for stale in (LABEL_REJECTED, LABEL_PENDING):
            if stale in have:
                self.api.request(
                    "DELETE", f"/repos/{self.repo}/issues/{number}/labels/{stale}", ok=(404,)
                )
        status, data = self.api.request(
            "PUT",
            f"/repos/{self.repo}/pulls/{number}/merge",
            {
                "merge_method": "merge",
                "sha": head_sha,
                "commit_title": f"Merge records of learner {learner_id} (#{number})",
            },
            ok=(405, 409),
        )
        if status == 409:
            return Outcome(number, "retry", detail="head changed; validate again next sweep")
        if status == 405:
            # ASSUMPTION(S8): 405 means a merge conflict or a not-yet-computed mergeable state.
            violation = Violation("E_STALE", "the pull request cannot be merged now")
            self._mark(number, pr, LABEL_REJECTED, LABEL_PENDING, shas, [violation])
            return Outcome(number, "rejected", ["E_STALE"], "not mergeable")
        if not isinstance(data, dict) or data.get("merged") is not True:
            return Outcome(number, "error", detail="merge answer has no merged=true")
        return Outcome(number, "merged", detail=str(data.get("sha", ""))[:12])


def _blob_sha(raw: bytes) -> str:
    """The git blob id of ``raw`` (the contents API wants it to replace a file)."""
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()


def _join_violation(course: cr.Course, uid: int, raw: bytes | None) -> Violation | None:
    """V17: ``None`` when ``join.json`` is signed for this id with the course's join code.

    The text says only that the code is missing or wrong. It never repeats the signature,
    the public key or any part of the code.
    """
    if raw is None:
        return Violation("E_ENROLL_CODE", ENROLL_MISSING_TEXT)
    sig = join.parse_join_file(raw)
    if sig is None or course.join_public_key is None:
        return Violation("E_ENROLL_CODE", ENROLL_WRONG_TEXT)
    if not join.verify_join(course.join_public_key, uid, sig):
        return Violation("E_ENROLL_CODE", ENROLL_WRONG_TEXT)
    return None


def _full(uid: int, rel: str | None) -> str | None:
    return None if rel is None else f"learners/{uid}/{rel}"


def _code_span(text: str) -> str:
    """``text`` as one inline code span. GitHub makes no mention or link inside a span.

    Backticks and control characters are replaced, and the text is cut, so quoted data of a
    submission cannot close the span or add lines to the comment.
    """
    clean = "".join(" " if ord(c) < 32 or c in "`\x7f\u2028\u2029" else c for c in text)
    if len(clean) > DETAIL_MAX_CHARS:
        clean = clean[:DETAIL_MAX_CHARS] + "..."
    return f"`{clean}`"


def _marker(head_sha: str, base_sha: str) -> str:
    return f"<!-- {MARKER} head={head_sha[:12]} base={base_sha[:12]} -->"


def _after_marker(body: str) -> str:
    return body.partition("\n")[2].strip()


def _comment_body(head_sha: str, base_sha: str, violations: list[Violation]) -> str:
    codes = " ".join(sorted({v.code for v in violations}))
    lines = [
        _marker(head_sha, base_sha),
        f"검증기가 이 PR을 거부했습니다. 코드: {codes}",
        "",
    ]
    lines.extend(f"- {v.text()}" for v in violations)
    lines += ["", "고친 commit 을 같은 브랜치에 push 하면 다음 검증에서 다시 봅니다."]
    return "\n".join(lines)
