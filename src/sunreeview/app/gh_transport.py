"""Direct transport of the learner app: the learner's own fork and a pull request (contract 11.5).

There is no server. The app talks to the GitHub REST API with the learner's OAuth App token
(scope ``public_repo``) and does the following:

1. fork the public records repository of the operator (``default_branch_only``) and wait until
   the fork is ready,
2. make the branch ``learner/<GitHub numeric id>`` at the tip of the operator's ``main``,
3. commit the changed files with the Git Data API (blob, tree with ``base_tree``, commit, ref
   update with ``force=false``). A repository is never cloned and ``git`` is never run,
4. open a pull request towards ``main`` when none is open. An open one is updated by the push,
5. read the state of the pull request (merged, labels ``rejected`` and ``pending-approval``,
   the ``E_*`` codes in the comments of the verifier).

Every URL is built from the injected ``api_base``, so a test can point it at a local fake.
The token is only put in the ``Authorization`` header. It is never logged, never part of an
exception message and never written to a file here.

ASSUMPTION(S8) marks what is not verified against real GitHub; all of it is in this module:

* S8-a: ``public_repo`` is enough for fork, branch, commit and PR (contract 11.5).
* S8-b: the fork gets the name of the operator repository and answers ``GET`` with ``fork``
  true and ``parent.full_name`` when it is ready, and the default branch exists by then.
* S8-c: ``GET /repos/{o}/{r}/git/commits/{sha}`` gives ``tree.sha`` (needed for ``base_tree``).
* S8-d: a ref update that is not a fast-forward answers 422 (or 409) with ``force=false``.
* S8-e: ``POST /repos/{fork}/merge-upstream`` with the learner branch may be refused. Then the
  branch is moved to the tip of ``main`` (fast-forward after a merge commit), or deleted and
  made again. Own files are overwritten by the next commit (VA-C35).
* S8-h: a fork that is behind the operator's ``main`` answers 422 "Reference update failed" when a
  branch is made at the operator's sha. The branch is then made at the tip of the fork's own
  ``main`` and caught up with merge-upstream (S8-e). The operator's sha is still tried first: it
  is one call and gives the exact tip when the fork is current. Always starting at the fork tip
  would add a call and a merge commit to every first sync, and would rely on merge-upstream.
* S8-f: the head filter of ``GET /pulls`` is ``<fork owner login>:<branch>``.
* S8-g: the verifier writes its codes (``E_SEQ``, ...) into comments of the pull request.

Only the standard library is used.
"""

from __future__ import annotations

import base64
import json
import random
import re
import time
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sunreeview.app.devflow import (
    Http,
    HttpResponse,
    NetworkError,
    ReloginRequired,
    urllib_http,
)

__all__ = [
    "GITHUB_API_BASE",
    "FolderView",
    "ForkGone",
    "ForkPrTransport",
    "RemoteState",
    "TransportAbort",
]

GITHUB_API_BASE = "https://api.github.com"
API_VERSION = "2022-11-28"
MAX_RETRIES = 5
RETRY_AFTER_CAP_S = 300.0
FORK_WAIT_TRIES = 30
FORK_WAIT_S = 2.0
COMMIT_TRIES = 4
REF_READ_TRIES = 3
REF_READ_WAIT_S = 1.0
LABEL_REJECTED = "rejected"
LABEL_PENDING = "pending-approval"
CODE_RE = re.compile(r"\bE_[A-Z][A-Z0-9_]*\b")
ALL_CODES = frozenset(
    "E_AUTH E_ROSTER E_ERASED E_PATH E_AUTHOR E_SCHEMA E_SEQ E_TS E_SIZE E_APPEND"
    " E_CONSENT E_FORMAT E_SYNC_OFF E_STALE E_BUSY".split()
)
"""The rejection codes of contract 11.3. A comment may name only these."""


class TransportAbort(Exception):
    """Stop with an error dict (``code``, ``detail``, more). It ends up in ``result['error']``."""

    def __init__(self, error: dict[str, Any]) -> None:
        super().__init__(str(error.get("code")))
        self.error = error


class ForkGone(Exception):
    """The fork or its learner branch is missing. The caller makes it again and tries again."""


def _err(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"code": code, "detail": detail, **extra}


@dataclass(slots=True)
class FolderView:
    """The files of the learner folder at one ref. Keys are paths below ``learners/<id>/``."""

    files: dict[str, bytes] = field(default_factory=dict)


@dataclass(slots=True)
class RemoteState:
    """What ``get_state`` read: the branch of the fork, ``main`` of the operator and the PR."""

    branch: FolderView
    main: FolderView
    pr: dict[str, Any] | None
    ahead: bool
    """The branch holds bytes that ``main`` does not have."""


TokenProvider = Callable[..., str]
"""``provider(rejected=None) -> access token``. ``rejected`` is a token GitHub answered 401 to."""


class ForkPrTransport:
    """The fork and pull request transport (see the module docstring)."""

    kind = "pr"

    def __init__(
        self,
        api_base: str,
        operator_repo: str,
        token_provider: TokenProvider,
        http: Http | None = None,
        *,
        on_relogin: Callable[[], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        base_branch: str | None = None,
    ) -> None:
        owner, _, name = operator_repo.partition("/")
        if not owner or not name or "/" in name:
            raise ValueError("operator_repo must look like 'owner/name'")
        self._api = api_base.rstrip("/")
        self._op = operator_repo
        self._op_name = name
        self._token = token_provider
        self._http: Http = http if http is not None else urllib_http
        self._on_relogin = on_relogin
        self._sleep = sleep
        self._rng = random.Random()
        self._base_branch = base_branch
        self._me: tuple[int, str] | None = None
        self._fork: str | None = None
        self._blobs: dict[str, bytes] = {}
        self._open_pr: dict[str, Any] | None = None
        self._ahead = False

    # ------------------------------------------------------------------ HTTP

    def _request(
        self, method: str, path: str, body: Any = None, *, accept: str | None = None
    ) -> HttpResponse:
        """One call with the 401 rule: refresh the token once, a second 401 ends the login."""
        token = self._token()
        response = self._send(method, path, token, body, accept)
        if response.status == 401:
            token = self._token(rejected=token)
            response = self._send(method, path, token, body, accept)
            if response.status == 401:
                if self._on_relogin is not None:
                    self._on_relogin()
                raise ReloginRequired
        return response

    def _send(
        self, method: str, path: str, token: str, body: Any, accept: str | None
    ) -> HttpResponse:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": accept or "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "sunreeview",
        }
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        return self._http(method, self._api + path, headers, data)

    @staticmethod
    def _is_throttle(response: HttpResponse) -> bool:
        if response.status == 429 or response.status >= 500:
            return True
        if response.status == 403:
            if "retry-after" in response.headers:
                return True
            if response.headers.get("x-ratelimit-remaining") == "0":
                return True
            return "rate limit" in _message(response).lower()
        return False

    def _delay(self, attempt: int, response: HttpResponse | None) -> float:
        if response is not None:
            wait = response.headers.get("retry-after", "").strip()
            if wait.isdigit():
                return min(float(wait), RETRY_AFTER_CAP_S)
        return float(2**attempt) * self._rng.uniform(0.5, 1.5)

    def _call(
        self, method: str, path: str, body: Any = None, *, accept: str | None = None
    ) -> HttpResponse:
        """``_request`` with the retry rule: 429, rate-limit 403, 5xx and no answer wait."""
        response: HttpResponse | None = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = self._request(method, path, body, accept=accept)
            except NetworkError:
                response = None
            if response is not None and not self._is_throttle(response):
                return response
            if attempt < MAX_RETRIES:
                self._sleep(self._delay(attempt, response))
        status = response.status if response is not None else None
        raise TransportAbort(
            _err("E_BUSY", "GitHub did not answer; the lines stay local", status=status)
        )

    @staticmethod
    def _fail(response: HttpResponse, what: str) -> TransportAbort:
        """A 4xx answer that the caller does not handle: a permanent error with its status."""
        code = "E_AUTH" if response.status in (401, 403) else f"HTTP_{response.status}"
        return TransportAbort(
            _err(code, f"{what}: {_message(response)}"[:300], status=response.status)
        )

    # ------------------------------------------------------------------ identity and repos

    def whoami(self) -> tuple[int, str]:
        """``GET /user``: the numeric id and the login of the token's owner."""
        if self._me is not None:
            return self._me
        response = self._call("GET", "/user")
        data = _json(response)
        if response.status != 200 or not isinstance(data.get("id"), int):
            raise self._fail(response, "user")
        login = data.get("login")
        self._me = (int(data["id"]), login if isinstance(login, str) else f"user-{data['id']}")
        return self._me

    def forget_identity(self) -> None:
        """A new login may be another account: forget the cached id, login and fork name."""
        self._me = None
        self._fork = None
        self._open_pr = None

    @property
    def learner_id(self) -> int:
        return self.whoami()[0]

    @property
    def branch(self) -> str:
        return f"learner/{self.learner_id}"

    @property
    def folder(self) -> str:
        return f"learners/{self.learner_id}"

    def fork_name(self) -> str:
        if self._fork is None:
            self._fork = f"{self.whoami()[1]}/{self._op_name}"
        return self._fork

    def default_branch(self) -> str:
        if self._base_branch is None:
            response = self._call("GET", f"/repos/{self._op}")
            data = _json(response)
            if response.status != 200:
                raise self._fail(response, "operator repository")
            name = data.get("default_branch")
            self._base_branch = name if isinstance(name, str) and name else "main"
        return self._base_branch

    def main_tip(self) -> str:
        response = self._call("GET", f"/repos/{self._op}/git/ref/heads/{_q(self.default_branch())}")
        sha = _ref_sha(response)
        if sha is None:
            raise self._fail(response, "main ref")
        return sha

    # ------------------------------------------------------------------ fork and branch

    def ensure_fork(self) -> bool:
        """Make the fork when it is missing and wait until it is ready. True when made now."""
        requested = False
        for _ in range(FORK_WAIT_TRIES):
            fork = self.fork_name()
            response = self._call("GET", f"/repos/{fork}")
            if response.status == 200:
                data = _json(response)
                parent = data.get("parent")
                parent_name = parent.get("full_name") if isinstance(parent, dict) else None
                if data.get("fork") is not True or str(parent_name).lower() != self._op.lower():
                    raise TransportAbort(
                        _err("E_FORK_CONFLICT", f"{fork} exists and is not a fork of {self._op}")
                    )
                ref = self._call("GET", f"/repos/{fork}/git/ref/heads/{_q(self.default_branch())}")
                if ref.status == 200:
                    return requested
            elif response.status == 404:
                if not requested:
                    made = self._call(
                        "POST", f"/repos/{self._op}/forks", {"default_branch_only": True}
                    )
                    if made.status not in (200, 201, 202):
                        raise self._fail(made, "fork")
                    requested = True
            else:
                raise self._fail(response, "fork")
            self._sleep(FORK_WAIT_S)
        raise TransportAbort(_err("E_FORK_TIMEOUT", "the fork was not ready in time"))

    def _branch_ref(self) -> str | None:
        response = self._call("GET", f"/repos/{self.fork_name()}/git/ref/heads/{_q(self.branch)}")
        if response.status == 404:
            return None
        sha = _ref_sha(response)
        if sha is None:
            raise self._fail(response, "branch ref")
        return sha

    def _branch_ref_settled(self) -> str | None:
        """Read the branch ref, waiting a little when it is missing.

        Real GitHub answered 404 for a ref read right after the ref was created (spike K1).
        Without the wait a branch made a moment ago would look like a deleted fork.
        """
        tip = self._branch_ref()
        for _ in range(REF_READ_TRIES):
            if tip is not None:
                break
            self._sleep(REF_READ_WAIT_S)
            tip = self._branch_ref()
        return tip

    def ensure_branch(self) -> bool:
        """Make ``learner/<id>`` at the tip of ``main`` when it is missing. True when made."""
        if self._branch_ref() is not None:
            return False
        self._create_branch(self.main_tip())
        return True

    def _create_branch(self, sha: str, *, catch_up: bool = True) -> None:
        """Make the branch at ``sha``. On a stale fork (422) start from the fork's own tip."""
        fork = self.fork_name()
        response = self._call(
            "POST", f"/repos/{fork}/git/refs", {"ref": f"refs/heads/{self.branch}", "sha": sha}
        )
        if response.status == 201:
            return
        if response.status != 422:
            raise self._fail(response, "create branch")
        if self._branch_ref() is not None:
            return  # made by another device in the meantime
        if not catch_up:
            raise self._fail(response, "create branch")
        # ASSUMPTION(S8-h): a fork that is behind the operator's ``main`` refuses a ref made at
        # the operator's sha (422 "Reference update failed", seen on real GitHub). Start at the
        # fork's own tip, then let merge-upstream (or the recovery path) catch up.
        tip_response = self._call("GET", f"/repos/{fork}/git/ref/heads/{_q(self.default_branch())}")
        fork_tip = _ref_sha(tip_response)
        if fork_tip is None:
            raise self._fail(tip_response, "fork main ref")
        retry = self._call(
            "POST", f"/repos/{fork}/git/refs", {"ref": f"refs/heads/{self.branch}", "sha": fork_tip}
        )
        if retry.status != 201 and not (retry.status == 422 and self._branch_ref() is not None):
            raise self._fail(retry, "create branch")
        self.resync_after_merge()

    # ------------------------------------------------------------------ reading (contents API)

    def _contents(self, repo: str, path: str, ref: str, accept: str | None = None) -> HttpResponse:
        query = urllib.parse.urlencode({"ref": ref})
        return self._call("GET", f"/repos/{repo}/contents/{_q(path)}?{query}", accept=accept)

    def _read_dir(self, repo: str, path: str, ref: str) -> list[dict[str, Any]]:
        response = self._contents(repo, path, ref)
        if response.status == 404:
            return []
        if response.status != 200:
            raise self._fail(response, "contents")
        try:
            data = response.json()
        except ValueError:
            return []
        return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []

    def _read_file(self, repo: str, path: str, ref: str, blob_sha: object) -> bytes | None:
        if isinstance(blob_sha, str) and blob_sha in self._blobs:
            return self._blobs[blob_sha]
        response = self._contents(repo, path, ref)
        if response.status == 404:
            return None
        if response.status != 200:
            raise self._fail(response, "contents")
        data = _json(response)
        content = data.get("content")
        if (
            data.get("encoding") == "base64"
            and isinstance(content, str)
            and (content or data.get("size") == 0)
        ):
            raw = base64.b64decode(content)
        else:
            # A file above 1 MB comes without content; ask for the raw bytes.
            big = self._contents(repo, path, ref, accept="application/vnd.github.raw+json")
            if big.status != 200:
                raise self._fail(big, "contents")
            raw = big.body
        sha = data.get("sha")
        if isinstance(sha, str):
            self._blobs[sha] = raw
        return raw

    def read_folder(self, repo: str, ref: str) -> FolderView:
        """Read ``learners/<id>/`` at ``ref``: ``profile.json`` and ``events/<device>/*.jsonl``."""
        view = FolderView()
        top = self._read_dir(repo, self.folder, ref)
        for entry in top:
            if entry.get("type") == "file" and entry.get("name") == "profile.json":
                raw = self._read_file(repo, f"{self.folder}/profile.json", ref, entry.get("sha"))
                if raw is not None:
                    view.files["profile.json"] = raw
        if not any(e.get("type") == "dir" and e.get("name") == "events" for e in top):
            return view
        for dev in self._read_dir(repo, f"{self.folder}/events", ref):
            if dev.get("type") != "dir" or not isinstance(dev.get("name"), str):
                continue
            for entry in self._read_dir(repo, f"{self.folder}/events/{dev['name']}", ref):
                name = entry.get("name")
                if entry.get("type") != "file" or not isinstance(name, str):
                    continue
                if not name.endswith(".jsonl"):
                    continue
                rel = f"events/{dev['name']}/{name}"
                raw = self._read_file(repo, f"{self.folder}/{rel}", ref, entry.get("sha"))
                if raw is not None:
                    view.files[rel] = raw
        return view

    # ------------------------------------------------------------------ pull requests

    def _pr_status(self, pr: dict[str, Any]) -> dict[str, Any]:
        labels = [
            str(lab["name"])
            for lab in pr.get("labels") or []
            if isinstance(lab, dict) and isinstance(lab.get("name"), str)
        ]
        merged = pr.get("merged") is True or bool(pr.get("merged_at"))
        head = pr.get("head")
        number = int(pr["number"])
        state = "merged" if merged else ("open" if pr.get("state") == "open" else "closed")
        status: dict[str, Any] = {
            "number": number,
            "state": state,
            "labels": labels,
            "codes": [],
            "head_sha": head.get("sha") if isinstance(head, dict) else None,
            "mergeable": pr.get("mergeable"),
            "url": pr.get("html_url") if isinstance(pr.get("html_url"), str) else None,
        }
        if state == "open" and LABEL_REJECTED in labels:
            status["codes"] = self._reject_codes(number)
        return status

    def _reject_codes(self, number: int) -> list[str]:
        """The ``E_*`` codes of the newest comment of the verifier (ASSUMPTION(S8-g))."""
        response = self._call("GET", f"/repos/{self._op}/issues/{number}/comments")
        if response.status != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        mine = self.whoami()[0]
        for comment in reversed(data if isinstance(data, list) else []):
            if not isinstance(comment, dict) or not isinstance(comment.get("body"), str):
                continue
            user = comment.get("user")
            if isinstance(user, dict) and user.get("id") == mine:
                continue  # a comment of the learner is not the verifier
            codes = [c for c in dict.fromkeys(CODE_RE.findall(comment["body"])) if c in ALL_CODES]
            if codes:
                return codes
        return []

    def merged_status(self, number: int) -> dict[str, Any] | None:
        """State of one PR: merged or not, the labels, the rejection codes."""
        response = self._call("GET", f"/repos/{self._op}/pulls/{number}")
        if response.status == 404:
            return None
        data = _json(response)
        if response.status != 200 or "number" not in data:
            raise self._fail(response, "pull request")
        return self._pr_status(data)

    def find_open_pr(self) -> dict[str, Any] | None:
        head = urllib.parse.quote(f"{self.whoami()[1]}:{self.branch}", safe=":/")
        response = self._call("GET", f"/repos/{self._op}/pulls?state=open&head={head}")
        if response.status != 200:
            raise self._fail(response, "pull request list")
        try:
            data = response.json()
        except ValueError:
            return None
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict) and "number" in item:
                # The list may lack ``mergeable``: ask for the full object.
                return self.merged_status(int(item["number"])) or self._pr_status(item)
        return None

    def open_or_update_pr(self) -> dict[str, Any] | None:
        """An open PR is already updated by the push. Without one, open a new PR to ``main``."""
        existing = self.find_open_pr()
        if existing is not None:
            return existing
        login = self.whoami()[1]
        body = {
            "title": f"Learning records of {login}",
            "head": f"{login}:{self.branch}",
            "base": self.default_branch(),
            "body": f"Automatic submission of the learning records. Only {self.folder}/ changes.",
            "maintainer_can_modify": False,
        }
        response = self._call("POST", f"/repos/{self._op}/pulls", body)
        if response.status == 201:
            return self._pr_status(_json(response))
        if response.status == 422:
            again = self.find_open_pr()
            if again is not None:
                return again
            if "no commits between" in _message(response).lower():
                return None  # nothing to merge
        raise self._fail(response, "open pull request")

    # ------------------------------------------------------------------ prepare and state

    def prepare(self, hint: dict[str, Any] | None, res: dict[str, Any]) -> dict[str, Any] | None:
        """Fork, branch and the state of the PR of the last run. Returns the PR status."""
        if self.ensure_fork():
            res["fork_created"] = True
        fresh = self.ensure_branch()
        status: dict[str, Any] | None = None
        number = hint.get("number") if hint is not None else None
        if isinstance(number, int) and hint is not None and hint.get("state") != "merged":
            status = self.merged_status(number)
        if status is None or status["state"] == "closed":
            status = self.find_open_pr() or status
        if status is not None and status["state"] == "merged" and not fresh:
            res["resync"] = self.resync_after_merge()
        elif status is not None and status["state"] == "open" and status.get("mergeable") is False:
            # A merge conflict: only the operator touching our folder makes one.
            res["resync"] = self.resync_after_merge(recreate_only=True)
            res["conflict"] = True
        self._open_pr = status if status is not None and status["state"] == "open" else None
        return status

    def get_state(self) -> RemoteState:
        """The files of the learner folder on the fork branch and on ``main``, and the PR."""
        branch = self.read_folder(self.fork_name(), self.branch)
        main = self.read_folder(self._op, self.default_branch())
        ahead = any(main.files.get(path) != data for path, data in branch.files.items())
        self._ahead = ahead
        return RemoteState(branch, main, self._open_pr, ahead)

    # ------------------------------------------------------------------ writing (Git Data API)

    def commit_files(self, files: Mapping[str, bytes], message: str) -> str:
        """One commit with the given files (paths below ``learners/<id>/``), ``force=false``.

        When the ref update is refused (not a fast-forward) the tip is read again and the same
        files are put on top of it. Only the files of the caller are written, so the files of
        other devices at the new tip stay as they are (9.5 rule 2).
        """
        fork = self.fork_name()
        login = self.whoami()[1]
        blobs: dict[str, str] = {}
        for rel, data in sorted(files.items()):
            response = self._call(
                "POST",
                f"/repos/{fork}/git/blobs",
                {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"},
            )
            sha = _json(response).get("sha")
            if response.status == 404:
                raise ForkGone
            if response.status != 201 or not isinstance(sha, str):
                raise self._fail(response, "blob")
            blobs[rel] = sha
        email = f"{self.learner_id}+{login}@users.noreply.github.com"
        author = {"name": login, "email": email}
        for _ in range(COMMIT_TRIES):
            tip = self._branch_ref_settled()
            if tip is None:
                raise ForkGone
            response = self._call("GET", f"/repos/{fork}/git/commits/{tip}")
            tree = _json(response).get("tree")
            tree_sha = tree.get("sha") if isinstance(tree, dict) else None
            if response.status == 404:
                raise ForkGone
            if response.status != 200 or not isinstance(tree_sha, str):
                raise self._fail(response, "commit")
            entries = [
                {"path": f"{self.folder}/{rel}", "mode": "100644", "type": "blob", "sha": sha}
                for rel, sha in sorted(blobs.items())
            ]
            response = self._call(
                "POST", f"/repos/{fork}/git/trees", {"base_tree": tree_sha, "tree": entries}
            )
            new_tree = _json(response).get("sha")
            if response.status != 201 or not isinstance(new_tree, str):
                raise self._fail(response, "tree")
            response = self._call(
                "POST",
                f"/repos/{fork}/git/commits",
                {
                    "message": message,
                    "tree": new_tree,
                    "parents": [tip],
                    "author": author,
                    "committer": author,
                },
            )
            commit = _json(response).get("sha")
            if response.status != 201 or not isinstance(commit, str):
                raise self._fail(response, "commit")
            response = self._call(
                "PATCH",
                f"/repos/{fork}/git/refs/heads/{_q(self.branch)}",
                {"sha": commit, "force": False},
            )
            if response.status == 200:
                self._ahead = True
                return commit
            if response.status not in (409, 422):  # ASSUMPTION(S8-d)
                raise self._fail(response, "update ref")
        raise TransportAbort(_err("E_STALE", "the branch kept moving; try again later"))

    def resync_after_merge(self, *, recreate_only: bool = False) -> str:
        """Bring the learner branch back to ``main`` after a merge (VA-C35, ASSUMPTION(S8-e))."""
        fork = self.fork_name()
        if not recreate_only:
            response = self._call("POST", f"/repos/{fork}/merge-upstream", {"branch": self.branch})
            if response.status == 200:
                return "merge-upstream"
        tip = self.main_tip()
        response = self._call(
            "PATCH",
            f"/repos/{fork}/git/refs/heads/{_q(self.branch)}",
            {"sha": tip, "force": False},
        )
        if response.status == 200:
            return "recreated"
        if response.status == 404:
            self._create_branch(tip, catch_up=False)
            return "recreated"
        # Not a fast-forward (the branch holds commits that main lacks): move it by force.
        # Only this recreate path uses force=true; the commits of a sync never do.
        response = self._call(
            "PATCH",
            f"/repos/{fork}/git/refs/heads/{_q(self.branch)}",
            {"sha": tip, "force": True},
        )
        if response.status != 200:
            raise self._fail(response, "reset branch")
        return "recreated"

    def finish(self) -> dict[str, Any] | None:
        """After the push: open a PR when the branch is ahead of ``main`` and none is open."""
        if self._open_pr is not None:
            refreshed = self.merged_status(int(self._open_pr["number"]))
            self._open_pr = refreshed if refreshed and refreshed["state"] == "open" else None
        if self._open_pr is None and self._ahead:
            self._open_pr = self.open_or_update_pr()
        return self._open_pr

    def open_issue(self, title: str, body: str) -> None:
        """Ask the operator by an issue (the erasure request, ASSUMPTION(S8))."""
        response = self._call("POST", f"/repos/{self._op}/issues", {"title": title, "body": body})
        if response.status != 201:
            raise self._fail(response, "issue")


def _q(path: str) -> str:
    return urllib.parse.quote(path, safe="/")


def _json(response: HttpResponse) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _message(response: HttpResponse) -> str:
    msg = _json(response).get("message")
    return msg if isinstance(msg, str) else f"http {response.status}"


def _ref_sha(response: HttpResponse) -> str | None:
    if response.status != 200:
        return None
    obj = _json(response).get("object")
    sha = obj.get("sha") if isinstance(obj, dict) else None
    return sha if isinstance(sha, str) else None
