"""A fake GitHub on 127.0.0.1 for scenario tests (standard library only).

Public entry point::

    base_url, state, stop = start_fake_github()

``base_url`` is ``http://127.0.0.1:<port>`` and serves both the api.github.com paths and the
github.com login paths. ``state`` is a ``FakeGitHubState`` (see below). ``stop()`` shuts the
server down and removes the temporary key directory.

Endpoints:

* ``POST /login/device/code``           form: client_id
* ``POST /login/oauth/access_token``    form: client_id, grant_type (device_code or refresh_token)
* ``GET  /user``                        Bearer user token
* ``POST /applications/{client_id}/token``  Basic client_id:secret, JSON {"access_token"}
* ``POST /app/installations/{id}/access_tokens``  Bearer app JWT (RS256, checked with openssl)

Failure switches: ``state.fail[endpoint] = "500" | "429" | "403rl"``, where endpoint is one of
``device_code``, ``access_token``, ``user``, ``token_check``, ``installation_token`` or ``*``
for all. ``state.retry_after_s`` is sent with 429. Clear a switch with ``state.fail.pop(...)``.
Token expiry: ``state.expire_token(token)``.

Profile P (git data, forks, pull requests) is served from an in-memory model, see ``_Repo``:

* ``POST /repos/{o}/{r}/forks``, ``GET /repos/{o}/{r}``, ``POST /repos/{o}/{r}/merge-upstream``
* ``git/ref/heads/{b}``, ``git/refs`` (POST), ``git/refs/heads/{b}`` (PATCH, ``force=false``)
* ``git/blobs``, ``git/trees`` (``base_tree``), ``git/commits`` (POST, and GET by sha)
* ``GET contents/{path}?ref=`` (base64; ``Accept: application/vnd.github.raw`` gives bytes)
* ``pulls`` (POST, list, single, ``/files``), ``issues/{n}/labels``, ``issues/{n}/comments``
* ``PUT pulls/{n}/merge`` (``merge_method=merge`` only, ``sha`` pinned, real merge commit)

Spike additions (docs/spike/github-contract-p.md, used by tests/spike_github): ``GET /rate_limit``,
``PUT contents/{path}`` (create or update a file on a branch), ``DELETE git/refs/heads/{b}``,
``POST``/``GET rulesets`` (a ruleset with ``non_fast_forward`` or ``deletion`` protects the default
branch), ``GET actions/permissions/workflow``, ``GET actions/workflows/{file}``,
``POST actions/workflows/{file}/dispatches`` (204; ``state.workflow_runner(state, repo)`` runs in a
thread and the run ends after ``state.run_polls`` reads) and ``GET actions/runs``. With
``state.oauth_app = True`` the device flow gives a ``gho_`` token with ``scope=public_repo`` and
no refresh token, and ``GET /user`` shows ``x-oauth-scopes``. Every REST answer carries
``x-ratelimit-*`` headers.

Test helpers: ``state.create_repo``, ``state.files_at``, ``state.materialize``,
``state.fork_pending_polls`` (a new fork answers 404 for that many ``GET /repos/{o}/{r}``),
``state.fail_once[endpoint] = [mode, ...]`` (one failure per request, then normal).
Repo endpoint names for ``state.fail``: forks, repo, ref, blobs, trees, commits, refs, ref_update,
contents, pulls, pull, pull_files, labels, comments, merge, merge_upstream.
Git objects live in one store shared by all repos (a fork network); refs are per repo.
A write without push rights is answered 404 or 403 (ASSUMPTION(S8)). All of this is
ASSUMPTION(S7, S8, S9, S10, S11) data:
the shapes follow docs/spike/github-contract.md and are not checked against real GitHub.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import subprocess
import tempfile
import threading
import time
import urllib.parse
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# --- git and repository model (profile P) ----------------------------------------------------

FILE_MODE = "100644"
TREE_MODE = "040000"
_MAX_INLINE_CONTENT = 1_000_000  # larger files: encoding "none" in the JSON media type
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


class _ApiError(Exception):
    def __init__(self, status: int, message: str, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.doc = {"message": message, **(extra or {})}


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _git_sha(kind: str, payload: bytes) -> str:
    return hashlib.sha1(f"{kind} {len(payload)}\0".encode() + payload).hexdigest()  # noqa: S324


@dataclass
class _Pull:
    number: int
    title: str
    body: str
    user_id: int
    head_repo: str  # full name of the repo that holds the head branch
    head_ref: str
    base_ref: str
    created_at: str
    state: str = "open"
    merged: bool = False
    merged_at: str | None = None
    closed_at: str | None = None
    merge_commit_sha: str | None = None
    frozen_head: str | None = None  # head sha at merge or close time
    frozen_base: str | None = None
    labels: list[str] = field(default_factory=list)
    comments: list[dict] = field(default_factory=list)
    updated_at: str = ""


@dataclass
class _Repo:
    id: int
    owner_id: int
    name: str
    public: bool = True
    default_branch: str = "main"
    parent: str | None = None  # full name of the upstream, for forks
    refs: dict[str, str] = field(default_factory=dict)  # branch -> commit sha
    pulls: dict[int, _Pull] = field(default_factory=dict)
    next_number: int = 1
    pending_polls: int = 0
    collaborators: set[int] = field(default_factory=set)
    rulesets: list[dict] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)
    created_at: str = field(default_factory=_iso)


@dataclass
class _Hub:
    """Objects (shared by all repos, like a fork network), repos and id counters."""

    users: dict[int, str] = field(default_factory=dict)
    objects: dict[str, tuple] = field(default_factory=dict)  # sha -> (kind, payload)
    repos: dict[str, _Repo] = field(default_factory=dict)  # lower-case full name -> repo
    next_id: int = 1000
    clock: float = 1_800_000_000.0

    # --- objects ------------------------------------------------------------------
    def put_blob(self, data: bytes) -> str:
        sha = _git_sha("blob", data)
        self.objects[sha] = ("blob", data)
        return sha

    def put_tree(self, entries: dict[str, tuple[str, str, str]]) -> str:
        """``entries``: name -> (mode, type, sha). Hashed in git's binary tree format."""
        raw = b""
        for name in sorted(entries, key=lambda n: n + "/" if entries[n][1] == "tree" else n):
            mode, _kind, sha = entries[name]
            raw += mode.lstrip("0").encode() + b" " + name.encode() + b"\0" + bytes.fromhex(sha)
        sha = _git_sha("tree", raw)
        self.objects[sha] = ("tree", dict(entries))
        return sha

    def put_commit(self, tree: str, parents: list[str], message: str, who: dict) -> str:
        lines = [f"tree {tree}"] + [f"parent {p}" for p in parents]
        stamp = f"{who['name']} <{who['email']}> {int(self.clock)} +0000"
        lines += [f"author {stamp}", f"committer {stamp}", "", message]
        sha = _git_sha("commit", "\n".join(lines).encode())
        self.objects[sha] = (
            "commit",
            {"tree": tree, "parents": list(parents), "message": message, "who": who},
        )
        return sha

    def tick(self) -> float:
        self.clock += 1
        return self.clock

    def kind(self, sha: str) -> str | None:
        obj = self.objects.get(sha)
        return obj[0] if obj else None

    def flatten(self, tree_sha: str, prefix: str = "") -> dict[str, tuple[str, str]]:
        """path -> (mode, blob sha) for every file under the tree."""
        out: dict[str, tuple[str, str]] = {}
        for name, (mode, kind, sha) in self.objects[tree_sha][1].items():
            if kind == "tree":
                out.update(self.flatten(sha, f"{prefix}{name}/"))
            else:
                out[f"{prefix}{name}"] = (mode, sha)
        return out

    def build_tree(self, flat: dict[str, tuple[str, str]]) -> str:
        root: dict = {}
        for path, leaf in flat.items():
            node = root
            *dirs, last = path.split("/")
            for part in dirs:
                node = node.setdefault(part, {})
            node[last] = leaf

        def make(node: dict) -> str:
            entries = {}
            for name, value in node.items():
                if isinstance(value, dict):
                    entries[name] = (TREE_MODE, "tree", make(value))
                else:
                    entries[name] = (value[0], "blob", value[1])
            return self.put_tree(entries)

        return make(root)

    def commit_tree(self, commit_sha: str) -> str:
        return self.objects[commit_sha][1]["tree"]

    def ancestors(self, sha: str) -> list[str]:
        """Breadth-first order, ``sha`` itself first."""
        seen, order, queue = {sha}, [], deque([sha])
        while queue:
            cur = queue.popleft()
            order.append(cur)
            for parent in self.objects[cur][1]["parents"]:
                if parent not in seen:
                    seen.add(parent)
                    queue.append(parent)
        return order

    def is_ancestor(self, maybe: str, of: str) -> bool:
        return maybe in self.ancestors(of)

    def merge_base(self, a: str, b: str) -> str | None:
        mine = set(self.ancestors(a))
        for sha in self.ancestors(b):
            if sha in mine:
                return sha
        return None

    def merge_flat(self, base: str | None, ours: str, theirs: str) -> dict | None:
        """Three-way merge of two commits at file level; None on a conflict."""
        b = self.flatten(self.commit_tree(base)) if base else {}
        o = self.flatten(self.commit_tree(ours))
        t = self.flatten(self.commit_tree(theirs))
        out: dict[str, tuple[str, str]] = {}
        for path in set(b) | set(o) | set(t):
            vb, vo, vt = b.get(path), o.get(path), t.get(path)
            if vo == vt:
                pick = vo
            elif vo == vb:
                pick = vt
            elif vt == vb:
                pick = vo
            else:
                return None
            if pick is not None:
                out[path] = pick
        return out

    # --- repos --------------------------------------------------------------------
    def login(self, user_id: int) -> str:
        return self.users.get(user_id, f"user{user_id}")

    def full_name(self, repo: _Repo) -> str:
        return f"{self.login(repo.owner_id)}/{repo.name}"

    def find(self, owner: str, name: str) -> _Repo | None:
        return self.repos.get(f"{owner}/{name}".lower())

    def add_repo(self, owner_id: int, name: str, **kw) -> _Repo:
        self.next_id += 1
        repo = _Repo(self.next_id, owner_id, name, **kw)
        self.repos[f"{self.login(owner_id)}/{name}".lower()] = repo
        return repo

    def resolve(self, repo: _Repo, ref: str) -> str | None:
        """A branch name, ``refs/heads/x`` or a commit sha to a commit sha."""
        if ref.startswith("refs/heads/"):
            ref = ref[len("refs/heads/") :]
        if ref in repo.refs:
            return repo.refs[ref]
        if _SHA_RE.match(ref) and self.kind(ref) == "commit":
            return ref
        return None

    def new_repo_with_files(self, owner_id: int, name: str, files: dict, public: bool) -> _Repo:
        repo = self.add_repo(owner_id, name, public=public)
        flat = {
            path: (FILE_MODE, self.put_blob(data.encode() if isinstance(data, str) else data))
            for path, data in files.items()
        }
        who = {"name": self.login(owner_id), "email": "op@example.invalid"}
        self.tick()
        tree = self.build_tree(flat) if flat else self.put_tree({})
        repo.refs["main"] = self.put_commit(tree, [], "initial", who)
        return repo


@dataclass
class _Token:
    user_id: int
    app_client_id: str
    refresh: str | None = None
    expired: bool = False
    scopes: str = ""


@dataclass
class _Device:
    user_code: str
    approved_user: int | None = None
    denied: bool = False
    expired: bool = False


@dataclass
class FakeGitHubState:
    """Everything a test may read or change while the server runs."""

    client_id: str = "Iv1.fakeclientid0001"
    client_secret: str = "fake-client-secret-0001"
    client_secret_file: Path | None = None
    app_id: int = 4242
    installation_id: int = 777
    private_key_path: Path | None = None  # RSA private key (PEM) of the fake app
    public_key_path: Path | None = None
    interval_s: int = 5
    retry_after_s: int = 7
    installation_token_ttl_s: int = 3600
    fail: dict[str, str] = field(default_factory=dict)
    fail_once: dict[str, list[str]] = field(default_factory=dict)
    fork_pending_polls: int = 0
    oauth_app: bool = False  # device flow answers like an OAuth App (gho_, scope, no refresh)
    # A fork whose branches lack the operator's newer commits answers 422 "Reference update
    # failed" to POST git/refs at such a commit, and merge-upstream of a branch that the upstream
    # lacks merges the upstream default branch (both seen on real GitHub). Off by default.
    stale_fork_refuses_ref: bool = False
    run_polls: int = 1  # reads of a workflow run that still show it as in progress
    workflow_runner: object = None  # callable(state, full_name) played as the workflow job
    gh: _Hub = field(default_factory=_Hub)
    users: dict[int, str] = field(default_factory=dict)  # id -> login
    tokens: dict[str, _Token] = field(default_factory=dict)
    refresh_tokens: dict[str, str] = field(default_factory=dict)  # refresh -> access
    used_refresh: set[str] = field(default_factory=set)
    devices: dict[str, _Device] = field(default_factory=dict)  # device_code -> device
    installation_tokens: list[str] = field(default_factory=list)
    jwts_seen: list[dict] = field(default_factory=list)  # decoded JWT claims
    requests: list[tuple[str, str]] = field(default_factory=list)  # (method, endpoint name)
    lock: threading.Lock = field(default_factory=threading.Lock)
    rest_lock: threading.RLock = field(default_factory=threading.RLock)

    def __post_init__(self) -> None:
        self.gh.users = self.users

    # --- test helpers -------------------------------------------------------------
    def add_user(self, user_id: int, login: str) -> None:
        self.users[user_id] = login

    def issue_user_token(
        self,
        user_id: int,
        *,
        app_client_id: str | None = None,
        prefix: str = "ghu_",
        scopes: str = "",
    ) -> str:
        """Make a user token directly. A different ``app_client_id`` models another app."""
        token = prefix + secrets.token_hex(16)
        with self.lock:
            self.tokens[token] = _Token(user_id, app_client_id or self.client_id, scopes=scopes)
        return token

    def expire_token(self, token: str) -> None:
        with self.lock:
            self.tokens[token].expired = True

    def approve_device(self, user_code: str, user_id: int) -> None:
        with self.lock:
            for dev in self.devices.values():
                if dev.user_code == user_code:
                    dev.approved_user = user_id

    def deny_device(self, user_code: str) -> None:
        with self.lock:
            for dev in self.devices.values():
                if dev.user_code == user_code:
                    dev.denied = True

    def expire_devices(self) -> None:
        with self.lock:
            for dev in self.devices.values():
                dev.expired = True

    # --- repository helpers (profile P) -------------------------------------------
    def create_repo(
        self, owner_id: int, name: str, files: dict | None = None, *, public: bool = True
    ) -> str:
        """Create a repo with one commit on main. Returns ``owner/name``."""
        with self.rest_lock:
            repo = self.gh.new_repo_with_files(owner_id, name, files or {}, public)
            return self.gh.full_name(repo)

    def repo(self, full_name: str) -> _Repo:
        found = self.gh.repos.get(full_name.lower())
        if found is None:
            raise KeyError(full_name)
        return found

    def branch_sha(self, full_name: str, branch: str = "main") -> str | None:
        return self.repo(full_name).refs.get(branch)

    def files_at(self, full_name: str, ref: str = "main") -> dict[str, bytes]:
        """Every file of a branch or commit, path -> bytes."""
        with self.rest_lock:
            commit = self.gh.resolve(self.repo(full_name), ref)
            if commit is None:
                raise KeyError(ref)
            flat = self.gh.flatten(self.gh.commit_tree(commit))
            return {path: self.gh.objects[sha][1] for path, (_m, sha) in flat.items()}

    def push_files(
        self,
        full_name: str,
        branch: str,
        files: dict[str, bytes | str | None],
        message: str = "test commit",
    ) -> str:
        """Commit files directly on a branch (None deletes). Returns the new sha."""
        with self.rest_lock:
            hub, repo = self.gh, self.repo(full_name)
            tip = repo.refs[branch]
            flat = hub.flatten(hub.commit_tree(tip))
            for path, data in files.items():
                if data is None:
                    flat.pop(path, None)
                else:
                    raw = data.encode() if isinstance(data, str) else data
                    flat[path] = (FILE_MODE, hub.put_blob(raw))
            hub.tick()
            who = {"name": hub.login(repo.owner_id), "email": "op@example.invalid"}
            repo.refs[branch] = hub.put_commit(hub.build_tree(flat), [tip], message, who)
            return repo.refs[branch]

    def materialize(self, full_name: str, dest: Path, ref: str = "main") -> Path:
        """Write the tree of a branch into ``dest`` (created) and return it."""
        dest.mkdir(parents=True, exist_ok=True)
        for path, data in self.files_at(full_name, ref).items():
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return dest

    def pulls(self, full_name: str, state: str | None = None) -> list[_Pull]:
        items = list(self.repo(full_name).pulls.values())
        return [p for p in items if state in (None, "all", p.state)]

    def count(self, endpoint: str) -> int:
        return sum(1 for _m, name in self.requests if name == endpoint)


_REPO = r"/repos/(?P<o>[^/]+)/(?P<r>[^/]+)"
_ROUTES: list[tuple[str, str, str, str]] = [
    # (method, regex, endpoint name, handler)
    ("GET", _REPO, "repo", "_r_repo"),
    ("POST", _REPO + "/forks", "forks", "_r_fork"),
    ("POST", _REPO + "/merge-upstream", "merge_upstream", "_r_merge_upstream"),
    ("GET", _REPO + r"/git/ref/heads/(?P<b>.+)", "ref", "_r_ref_get"),
    ("POST", _REPO + "/git/refs", "refs", "_r_ref_create"),
    ("PATCH", _REPO + r"/git/refs/heads/(?P<b>.+)", "ref_update", "_r_ref_update"),
    ("POST", _REPO + "/git/blobs", "blobs", "_r_blob_create"),
    ("GET", _REPO + r"/git/blobs/(?P<sha>[0-9a-f]{40})", "blobs", "_r_blob_get"),
    ("POST", _REPO + "/git/trees", "trees", "_r_tree_create"),
    ("GET", _REPO + r"/git/trees/(?P<sha>.+)", "trees", "_r_tree_get"),
    ("POST", _REPO + "/git/commits", "commits", "_r_commit_create"),
    ("GET", _REPO + r"/git/commits/(?P<sha>[0-9a-f]{40})", "commits", "_r_commit_get"),
    ("GET", _REPO + r"/contents(?:/(?P<path>.*))?", "contents", "_r_contents"),
    ("POST", _REPO + "/pulls", "pulls", "_r_pull_create"),
    ("GET", _REPO + "/pulls", "pulls", "_r_pull_list"),
    ("GET", _REPO + r"/pulls/(?P<n>\d+)", "pull", "_r_pull_get"),
    ("PATCH", _REPO + r"/pulls/(?P<n>\d+)", "pull", "_r_pull_patch"),
    ("GET", _REPO + r"/pulls/(?P<n>\d+)/files", "pull_files", "_r_pull_files"),
    ("PUT", _REPO + r"/pulls/(?P<n>\d+)/merge", "merge", "_r_merge"),
    ("GET", _REPO + r"/issues/(?P<n>\d+)", "pull", "_r_pull_get"),
    ("GET", _REPO + r"/issues/(?P<n>\d+)/labels", "labels", "_r_labels_get"),
    ("POST", _REPO + r"/issues/(?P<n>\d+)/labels", "labels", "_r_labels_add"),
    ("DELETE", _REPO + r"/issues/(?P<n>\d+)/labels/(?P<name>.+)", "labels", "_r_label_del"),
    ("GET", _REPO + r"/issues/(?P<n>\d+)/comments", "comments", "_r_comments_get"),
    ("POST", _REPO + r"/issues/(?P<n>\d+)/comments", "comments", "_r_comment_add"),
    # spike additions
    ("GET", r"/rate_limit", "rate_limit", "_r_rate_limit"),
    ("PUT", _REPO + r"/contents/(?P<path>.+)", "contents_put", "_r_contents_put"),
    ("DELETE", _REPO + r"/git/refs/heads/(?P<b>.+)", "ref_delete", "_r_ref_delete"),
    ("GET", _REPO + "/rulesets", "rulesets", "_r_rulesets_get"),
    ("POST", _REPO + "/rulesets", "rulesets", "_r_rulesets_add"),
    ("GET", _REPO + "/actions/permissions/workflow", "actions_perm", "_r_actions_perm"),
    ("GET", _REPO + r"/actions/workflows/(?P<wf>[^/]+)", "workflow", "_r_workflow"),
    ("POST", _REPO + r"/actions/workflows/(?P<wf>[^/]+)/dispatches", "dispatch", "_r_dispatch"),
    ("GET", _REPO + "/actions/runs", "runs", "_r_runs"),
    ("GET", _REPO + r"/actions/workflows/(?P<wf>[^/]+)/runs", "runs", "_r_runs"),
]


def _invalid(message: str, field_name: str | None = None) -> _ApiError:
    err = {"resource": "PullRequest", "code": "custom", "message": message}
    if field_name:
        err["field"] = field_name
    return _ApiError(422, "Validation Failed", {"errors": [err]})


def _count_lines(data: bytes) -> int:
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def _line_delta(old: bytes, new: bytes) -> tuple[int, int]:
    if new.startswith(old):
        return _count_lines(new[len(old) :]), 0
    from collections import Counter

    before, after = Counter(old.splitlines()), Counter(new.splitlines())
    return sum((after - before).values()), sum((before - after).values())


class _RestMixin:
    """The repository endpoints. Mixed into the request handler; ``self.state`` is the state."""

    # supplied by _Handler
    state: FakeGitHubState

    def _rest(self, method: str) -> None:
        split = urllib.parse.urlsplit(self.path)
        raw = self._body() if method in ("POST", "PATCH", "PUT", "DELETE") else b""
        path = urllib.parse.unquote(split.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(split.query).items()}
        for verb, pattern, name, handler in _ROUTES:
            match = re.fullmatch(pattern, path)
            if verb != method or match is None:
                continue
            if self._begin(method, name):
                return
            try:
                body = json.loads(raw) if raw else {}
            except ValueError:
                self._send(400, {"message": "Problems parsing JSON"})
                return
            hub = self.state.gh
            with self.state.rest_lock:
                try:
                    getattr(self, handler)(hub, match.groupdict(), query, body, name)
                except _ApiError as err:
                    self._send(err.status, err.doc, getattr(err, "headers", None))
            return
        self._send(404, {"message": "Not Found"})

    # --- plumbing -----------------------------------------------------------------
    def _uid(self) -> int | None:
        auth = self.headers.get("Authorization", "")
        token = auth.split(" ", 1)[1] if auth.startswith(("Bearer ", "token ")) else ""
        info = self.state.tokens.get(token)
        if info is None or info.expired or info.user_id not in self.state.users:
            return None
        return info.user_id

    def _need_user(self) -> int:
        uid = self._uid()
        if uid is None:
            raise _ApiError(401, "Requires authentication")
        return uid

    def _repo(self, hub: _Hub, g: dict, name: str) -> _Repo:
        repo = hub.find(g["o"], g["r"])
        uid = self._uid()
        if repo is None or not (repo.public or uid == repo.owner_id or uid in repo.collaborators):
            raise _ApiError(404, "Not Found")
        if repo.pending_polls > 0:
            if name == "repo":
                repo.pending_polls -= 1
            raise _ApiError(404, "Not Found")
        return repo

    def _writable(self, repo: _Repo, status: int = 404) -> int:
        uid = self._need_user()
        if uid != repo.owner_id and uid not in repo.collaborators:
            # ASSUMPTION(S8): a write without push rights is a plain 404 or 403.
            msg = (
                "Not Found" if status == 404 else "Resource not accessible by personal access token"
            )
            raise _ApiError(status, msg)
        return uid

    def _page(self, items: list, query: dict) -> list:
        try:
            per_page = min(max(int(query.get("per_page", 30)), 1), 100)
            page = max(int(query.get("page", 1)), 1)
        except ValueError:
            raise _ApiError(422, "Validation Failed") from None
        self._link = None
        if page * per_page < len(items):
            base = urllib.parse.urlsplit(self.path)
            q = dict(query, page=str(page + 1), per_page=str(per_page))
            self._link = f'<{base.path}?{urllib.parse.urlencode(q)}>; rel="next"'
        return items[(page - 1) * per_page : page * per_page]

    def _ok(self, status: int, doc, headers: dict | None = None) -> None:
        link = getattr(self, "_link", None)
        extra = dict(headers or {})
        if link:
            extra["Link"] = link
            self._link = None
        self._send(status, doc, extra)

    # --- documents ----------------------------------------------------------------
    def _user_doc(self, hub: _Hub, uid: int) -> dict:
        login = hub.login(uid)
        return {
            "login": login,
            "id": uid,
            "node_id": f"U_{uid}",
            "type": "User",
            "html_url": f"https://github.example/{login}",
        }

    def _repo_doc(self, hub: _Hub, repo: _Repo) -> dict:
        full = hub.full_name(repo)
        uid = self._uid()
        can = uid == repo.owner_id or uid in repo.collaborators
        doc = {
            "id": repo.id,
            "node_id": f"R_{repo.id}",
            "name": repo.name,
            "full_name": full,
            "private": not repo.public,
            "owner": self._user_doc(hub, repo.owner_id),
            "html_url": f"https://github.example/{full}",
            "url": f"/repos/{full}",
            "fork": repo.parent is not None,
            "default_branch": repo.default_branch,
            "created_at": repo.created_at,
            "permissions": {"admin": can, "push": can, "pull": True},
        }
        if repo.parent:
            parent = hub.repos[repo.parent.lower()]
            doc["parent"] = self._repo_doc(hub, parent) if parent.parent is None else {}
            doc["source"] = doc["parent"]
        return doc

    def _ref_doc(self, repo_full: str, branch: str, sha: str) -> dict:
        return {
            "ref": f"refs/heads/{branch}",
            "node_id": f"REF_{branch}",
            "url": f"/repos/{repo_full}/git/refs/heads/{branch}",
            "object": {
                "sha": sha,
                "type": "commit",
                "url": f"/repos/{repo_full}/git/commits/{sha}",
            },
        }

    def _commit_doc(self, hub: _Hub, repo_full: str, sha: str) -> dict:
        obj = hub.objects[sha][1]
        who = dict(obj["who"], date=_iso(hub.clock))
        return {
            "sha": sha,
            "node_id": f"C_{sha[:8]}",
            "url": f"/repos/{repo_full}/git/commits/{sha}",
            "html_url": f"https://github.example/{repo_full}/commit/{sha}",
            "author": who,
            "committer": who,
            "tree": {"sha": obj["tree"], "url": f"/repos/{repo_full}/git/trees/{obj['tree']}"},
            "message": obj["message"],
            "parents": [
                {"sha": p, "url": f"/repos/{repo_full}/git/commits/{p}"} for p in obj["parents"]
            ],
        }

    def _tree_entries(self, hub: _Hub, tree_sha: str, recursive: bool, prefix: str = "") -> list:
        out = []
        for name, (mode, kind, sha) in sorted(hub.objects[tree_sha][1].items()):
            entry = {"path": prefix + name, "mode": mode, "type": kind, "sha": sha}
            if kind == "blob":
                entry["size"] = len(hub.objects[sha][1])
            out.append(entry)
            if kind == "tree" and recursive:
                out.extend(self._tree_entries(hub, sha, True, f"{prefix}{name}/"))
        return out

    def _pull_shas(self, hub: _Hub, repo: _Repo, pr: _Pull) -> tuple[str | None, str | None]:
        if pr.frozen_head is not None:
            return pr.frozen_head, pr.frozen_base
        head_repo = hub.repos[pr.head_repo.lower()]
        return head_repo.refs.get(pr.head_ref), repo.refs.get(pr.base_ref)

    def _pull_doc(self, hub: _Hub, repo: _Repo, pr: _Pull, *, detail: bool) -> dict:
        full = hub.full_name(repo)
        head_repo = hub.repos[pr.head_repo.lower()]
        head_sha, base_sha = self._pull_shas(hub, repo, pr)
        head_owner = hub.login(head_repo.owner_id)
        doc = {
            "id": repo.id * 100000 + pr.number,
            "number": pr.number,
            "state": pr.state,
            "title": pr.title,
            "body": pr.body,
            "user": self._user_doc(hub, pr.user_id),
            "head": {
                "label": f"{head_owner}:{pr.head_ref}",
                "ref": pr.head_ref,
                "sha": head_sha,
                "user": self._user_doc(hub, head_repo.owner_id),
                "repo": self._repo_doc(hub, head_repo),
            },
            "base": {
                "label": f"{hub.login(repo.owner_id)}:{pr.base_ref}",
                "ref": pr.base_ref,
                "sha": base_sha,
                "user": self._user_doc(hub, repo.owner_id),
                "repo": self._repo_doc(hub, repo),
            },
            "labels": [{"name": n, "color": "ededed"} for n in pr.labels],
            "draft": False,
            "merged_at": pr.merged_at,
            "closed_at": pr.closed_at,
            "merge_commit_sha": pr.merge_commit_sha,
            "created_at": pr.created_at,
            "updated_at": pr.updated_at or pr.created_at,
            "html_url": f"https://github.example/{full}/pull/{pr.number}",
            "url": f"/repos/{full}/pulls/{pr.number}",
        }
        if detail:
            doc["merged"] = pr.merged
            doc["comments"] = len(pr.comments)
            mergeable = None
            if pr.state == "open" and head_sha and base_sha:
                base = hub.merge_base(base_sha, head_sha)
                mergeable = hub.merge_flat(base, base_sha, head_sha) is not None
            doc["mergeable"] = mergeable
            doc["mergeable_state"] = "clean" if mergeable else "unknown"
            doc["changed_files"] = len(self._pull_files(hub, repo, pr))
        return doc

    def _pull_files(self, hub: _Hub, repo: _Repo, pr: _Pull) -> list[dict]:
        head_sha, base_sha = self._pull_shas(hub, repo, pr)
        if not head_sha or not base_sha:
            return []
        mb = hub.merge_base(base_sha, head_sha)
        old = hub.flatten(hub.commit_tree(mb)) if mb else {}
        new = hub.flatten(hub.commit_tree(head_sha))
        full = hub.full_name(repo)
        files = []
        for path in sorted(set(old) | set(new)):
            if old.get(path) == new.get(path):
                continue
            o, n = old.get(path), new.get(path)
            odata = hub.objects[o[1]][1] if o else b""
            ndata = hub.objects[n[1]][1] if n else b""
            add, dele = _line_delta(odata, ndata)
            status = "added" if o is None else "removed" if n is None else "modified"
            sha = (n or o)[1]
            files.append(
                {
                    "sha": sha,
                    "filename": path,
                    "status": status,
                    "additions": add,
                    "deletions": dele,
                    "changes": add + dele,
                    "blob_url": f"https://github.example/{full}/blob/{head_sha}/{path}",
                    "raw_url": f"https://github.example/{full}/raw/{head_sha}/{path}",
                    "contents_url": f"/repos/{full}/contents/{path}?ref={head_sha}",
                }
            )
        return files

    # --- repos and forks ----------------------------------------------------------
    def _r_repo(self, hub, g, q, body, name):
        self._ok(200, self._repo_doc(hub, self._repo(hub, g, name)))

    def _r_fork(self, hub, g, q, body, name):
        up = self._repo(hub, g, name)
        uid = self._need_user()
        if uid == up.owner_id:
            raise _ApiError(
                422, "Validation Failed", {"errors": [{"message": "owner cannot fork"}]}
            )
        fork_name = body.get("name") or up.name
        existing = hub.find(hub.login(uid), fork_name)
        if existing is not None:
            self._ok(202, self._repo_doc(hub, existing))
            return
        only_default = bool(body.get("default_branch_only"))
        fork = hub.add_repo(
            uid,
            fork_name,
            parent=hub.full_name(up),
            default_branch=up.default_branch,
            pending_polls=self.state.fork_pending_polls,
        )
        keep = [up.default_branch] if only_default else list(up.refs)
        fork.refs = {b: up.refs[b] for b in keep if b in up.refs}
        self._ok(202, self._repo_doc(hub, fork))

    def _r_merge_upstream(self, hub, g, q, body, name):
        fork = self._repo(hub, g, name)
        self._writable(fork)
        branch = body.get("branch")
        if fork.parent is None or not branch:
            raise _ApiError(422, "Validation Failed")
        up = hub.repos[fork.parent.lower()]
        theirs, mine = up.refs.get(branch), fork.refs.get(branch)
        if theirs is None and self.state.stale_fork_refuses_ref:
            theirs = up.refs.get(up.default_branch)  # real GitHub merges the upstream default
        if theirs is None or mine is None:
            raise _ApiError(422, "Validation Failed", {"errors": [{"message": "no such branch"}]})
        if hub.is_ancestor(theirs, mine):
            msg, kind = f"This branch is not behind the upstream {fork.parent}:{branch}.", "none"
        elif hub.is_ancestor(mine, theirs):
            fork.refs[branch] = theirs
            msg = f"Successfully fetched and fast-forwarded from upstream {fork.parent}:{branch}."
            kind = "fast-forward"
        else:
            flat = hub.merge_flat(hub.merge_base(mine, theirs), mine, theirs)
            if flat is None:
                raise _ApiError(409, "There are merge conflicts")
            hub.tick()
            who = {"name": hub.login(fork.owner_id), "email": "n@example.invalid"}
            msg_ = f"Merge branch '{branch}' of {fork.parent}"
            fork.refs[branch] = hub.put_commit(hub.build_tree(flat), [mine, theirs], msg_, who)
            msg, kind = (
                f"Successfully fetched and merged from upstream {fork.parent}:{branch}.",
                "merge",
            )
        self._ok(
            200, {"message": msg, "merge_type": kind, "base_branch": f"{fork.parent}:{branch}"}
        )

    # --- git data -----------------------------------------------------------------
    def _r_ref_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        sha = repo.refs.get(g["b"])
        if sha is None:
            raise _ApiError(404, "Not Found")
        self._ok(200, self._ref_doc(hub.full_name(repo), g["b"], sha))

    def _r_ref_create(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo)
        ref, sha = body.get("ref", ""), body.get("sha", "")
        if not ref.startswith("refs/heads/") or len(ref) <= len("refs/heads/"):
            raise _ApiError(422, "Reference name is not valid")
        branch = ref[len("refs/heads/") :]
        if branch in repo.refs:
            raise _ApiError(422, "Reference already exists")
        if hub.kind(sha) != "commit":
            raise _ApiError(422, "Object does not exist")
        if (
            self.state.stale_fork_refuses_ref
            and repo.parent is not None
            and not any(hub.is_ancestor(sha, tip) for tip in repo.refs.values())
        ):
            raise _ApiError(422, "Reference update failed")
        repo.refs[branch] = sha
        self._ok(201, self._ref_doc(hub.full_name(repo), branch, sha))

    def _r_ref_update(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo)
        branch, sha = g["b"], body.get("sha", "")
        if branch not in repo.refs:
            raise _ApiError(422, "Reference does not exist")
        if hub.kind(sha) != "commit":
            raise _ApiError(422, "Object does not exist")
        if not body.get("force") and not hub.is_ancestor(repo.refs[branch], sha):
            raise _ApiError(422, "Update is not a fast forward")
        if self._protected(repo, branch, "non_fast_forward") and not hub.is_ancestor(
            repo.refs[branch], sha
        ):
            raise _ApiError(422, "Cannot update this protected ref.")
        repo.refs[branch] = sha
        self._ok(200, self._ref_doc(hub.full_name(repo), branch, sha))

    def _r_blob_create(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo)
        content, encoding = body.get("content"), body.get("encoding", "utf-8")
        if not isinstance(content, str) or encoding not in ("utf-8", "base64"):
            raise _ApiError(422, "Validation Failed")
        try:
            data = (
                base64.b64decode(content, validate=False)
                if encoding == "base64"
                else content.encode()
            )
        except ValueError:
            raise _ApiError(422, "Validation Failed") from None
        sha = hub.put_blob(data)
        full = hub.full_name(repo)
        self._ok(201, {"sha": sha, "url": f"/repos/{full}/git/blobs/{sha}"})

    def _r_blob_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        if hub.kind(g["sha"]) != "blob":
            raise _ApiError(404, "Not Found")
        data = hub.objects[g["sha"]][1]
        self._ok(
            200,
            {
                "sha": g["sha"],
                "node_id": f"B_{g['sha'][:8]}",
                "size": len(data),
                "url": f"/repos/{hub.full_name(repo)}/git/blobs/{g['sha']}",
                "content": base64.b64encode(data).decode(),
                "encoding": "base64",
            },
        )

    def _r_tree_create(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo)
        entries = body.get("tree")
        if not isinstance(entries, list):
            raise _ApiError(422, "Validation Failed", {"errors": [{"message": "tree is required"}]})
        base = body.get("base_tree")
        if base is not None and hub.kind(base) != "tree":
            raise _ApiError(
                422, "Validation Failed", {"errors": [{"message": "base_tree not found"}]}
            )
        flat = hub.flatten(base) if base else {}
        for item in entries:
            path = item.get("path", "")
            mode, kind = item.get("mode", FILE_MODE), item.get("type", "blob")
            if not path or path.startswith("/") or path.endswith("/") or ".." in path.split("/"):
                raise _ApiError(422, "Validation Failed", {"errors": [{"message": "bad path"}]})
            if mode not in ("100644", "100755", "120000") and kind == "blob":
                raise _ApiError(422, "Validation Failed", {"errors": [{"message": "bad mode"}]})
            if "sha" in item and item["sha"] is None:
                flat.pop(path, None)
                continue
            has_sha, has_content = "sha" in item, "content" in item
            if has_sha == has_content:
                raise _ApiError(
                    422, "Validation Failed", {"errors": [{"message": "sha or content"}]}
                )
            if has_content:
                flat[path] = (mode, hub.put_blob(str(item["content"]).encode()))
            elif kind == "tree" and hub.kind(item["sha"]) == "tree":
                for sub, leaf in hub.flatten(item["sha"], f"{path}/").items():
                    flat[sub] = leaf
            elif kind == "blob" and hub.kind(item["sha"]) == "blob":
                flat[path] = (mode, item["sha"])
            else:
                raise _ApiError(
                    422, "Validation Failed", {"errors": [{"message": "sha not found"}]}
                )
        sha = hub.build_tree(flat) if flat else hub.put_tree({})
        full = hub.full_name(repo)
        self._ok(
            201,
            {
                "sha": sha,
                "url": f"/repos/{full}/git/trees/{sha}",
                "tree": self._tree_entries(hub, sha, True),
                "truncated": False,
            },
        )

    def _r_tree_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        sha = g["sha"]
        if hub.kind(sha) != "tree":
            commit = hub.resolve(repo, sha)
            if commit is None:
                raise _ApiError(404, "Not Found")
            sha = hub.commit_tree(commit)
        recursive = q.get("recursive") in ("1", "true")
        full = hub.full_name(repo)
        self._ok(
            200,
            {
                "sha": sha,
                "url": f"/repos/{full}/git/trees/{sha}",
                "tree": self._tree_entries(hub, sha, recursive),
                "truncated": False,
            },
        )

    def _r_commit_create(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        uid = self._writable(repo)
        tree, parents = body.get("tree"), body.get("parents", [])
        message = body.get("message")
        if not isinstance(message, str) or hub.kind(tree) != "tree":
            raise _ApiError(422, "Validation Failed")
        if not isinstance(parents, list) or any(hub.kind(p) != "commit" for p in parents):
            raise _ApiError(422, "Validation Failed", {"errors": [{"message": "bad parent"}]})
        login = hub.login(uid)
        who = body.get("author") or {
            "name": login,
            "email": f"{uid}+{login}@users.noreply.github.com",
        }
        who = {"name": who.get("name", login), "email": who.get("email", "x@example.invalid")}
        hub.tick()
        sha = hub.put_commit(tree, parents, message, who)
        self._ok(201, self._commit_doc(hub, hub.full_name(repo), sha))

    def _r_commit_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        if hub.kind(g["sha"]) != "commit":
            raise _ApiError(404, "Not Found")
        self._ok(200, self._commit_doc(hub, hub.full_name(repo), g["sha"]))

    # --- contents -----------------------------------------------------------------
    def _r_contents(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        commit = hub.resolve(repo, q.get("ref") or repo.default_branch)
        if commit is None:
            raise _ApiError(404, "No commit found for the ref " + str(q.get("ref")))
        path = (g.get("path") or "").strip("/")
        sha, kind = hub.commit_tree(commit), "dir"
        for part in [p for p in path.split("/") if p]:
            entry = hub.objects[sha][1].get(part) if kind == "dir" else None
            if entry is None:
                raise _ApiError(404, "Not Found")
            kind, sha = ("dir" if entry[1] == "tree" else "file"), entry[2]
        full = hub.full_name(repo)
        ref = q.get("ref") or repo.default_branch

        def doc(p: str, k: str, s: str) -> dict:
            size = len(hub.objects[s][1]) if k == "file" else 0
            return {
                "type": k,
                "name": p.rsplit("/", 1)[-1],
                "path": p,
                "sha": s,
                "size": size,
                "url": f"/repos/{full}/contents/{p}?ref={ref}",
                "html_url": f"https://github.example/{full}/blob/{ref}/{p}",
                "git_url": f"/repos/{full}/git/blobs/{s}",
            }

        if kind == "dir":
            listing = [
                doc(f"{path}/{n}".lstrip("/"), "dir" if e[1] == "tree" else "file", e[2])
                for n, e in sorted(hub.objects[sha][1].items())
            ]
            self._ok(200, listing)
            return
        data = hub.objects[sha][1]
        if "raw" in self.headers.get("Accept", ""):
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.github.raw; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        out = doc(path, "file", sha)
        if len(data) > _MAX_INLINE_CONTENT:
            out.update({"content": "", "encoding": "none"})
        else:
            enc = base64.b64encode(data).decode()
            lines = [enc[i : i + 60] for i in range(0, len(enc), 60)]
            out.update(
                {"content": "\n".join(lines) + ("\n" if lines else ""), "encoding": "base64"}
            )
        self._ok(200, out)

    # --- pulls, labels, comments --------------------------------------------------
    def _pull(self, repo: _Repo, g: dict) -> _Pull:
        pr = repo.pulls.get(int(g["n"]))
        if pr is None:
            raise _ApiError(404, "Not Found")
        return pr

    def _head_repo(self, hub: _Hub, repo: _Repo, head: str) -> tuple[_Repo, str]:
        owner, _, ref = head.rpartition(":")
        if not ref:
            raise _invalid("head is required", "head")
        if not owner:
            return repo, ref
        found = hub.find(owner, repo.name)
        up_name = hub.full_name(repo)
        network = found is not None and (found is repo or found.parent == up_name)
        if not network or ref not in found.refs:
            raise _invalid(f"head {head} is not a branch of the fork network", "head")
        return found, ref

    def _r_pull_create(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        uid = self._need_user()
        head, base = body.get("head", ""), body.get("base") or repo.default_branch
        title = body.get("title")
        if not isinstance(title, str) or not title:
            raise _invalid("title is required", "title")
        head_repo, ref = self._head_repo(hub, repo, head)
        if base not in repo.refs:
            raise _invalid(f"base {base} is not a branch", "base")
        label = f"{hub.login(head_repo.owner_id)}:{ref}"
        for pr in repo.pulls.values():
            same = (pr.head_repo, pr.head_ref, pr.base_ref) == (hub.full_name(head_repo), ref, base)
            if pr.state == "open" and same:
                raise _invalid(f"A pull request already exists for {label}.")
        if hub.is_ancestor(head_repo.refs[ref], repo.refs[base]):
            raise _invalid(f"No commits between {base} and {ref}")
        now = _iso(hub.tick())
        pr = _Pull(
            repo.next_number, title, str(body.get("body") or ""), uid,
            hub.full_name(head_repo), ref, base, now,
        )  # fmt: skip
        repo.pulls[pr.number] = pr
        repo.next_number += 1
        self._ok(201, self._pull_doc(hub, repo, pr, detail=True))

    def _r_pull_list(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        want = q.get("state", "open")
        items = [
            pr
            for pr in repo.pulls.values()
            if want == "all" or pr.state == want
        ]  # fmt: skip
        if q.get("head"):
            owner, _, ref = q["head"].partition(":")
            items = [
                pr
                for pr in items
                if pr.head_ref == ref
                and hub.login(hub.repos[pr.head_repo.lower()].owner_id).lower() == owner.lower()
            ]
        if q.get("base"):
            items = [pr for pr in items if pr.base_ref == q["base"]]
        items.sort(key=lambda p: p.number, reverse=q.get("direction") != "asc")
        page = self._page(items, q)
        self._ok(200, [self._pull_doc(hub, repo, pr, detail=False) for pr in page])

    def _r_pull_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._ok(200, self._pull_doc(hub, repo, self._pull(repo, g), detail=True))

    def _r_pull_patch(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        pr = self._pull(repo, g)
        uid = self._need_user()
        if uid != pr.user_id:
            self._writable(repo, 403)
        if "title" in body:
            pr.title = str(body["title"])
        if "body" in body:
            pr.body = str(body["body"])
        state = body.get("state")
        if state == "closed" and pr.state == "open":
            pr.state, pr.closed_at = "closed", _iso(hub.tick())
            pr.frozen_head, pr.frozen_base = self._pull_shas(hub, repo, pr)
        elif state == "open" and pr.state == "closed" and not pr.merged:
            pr.state, pr.closed_at, pr.frozen_head, pr.frozen_base = "open", None, None, None
        self._ok(200, self._pull_doc(hub, repo, pr, detail=True))

    def _r_pull_files(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        files = self._pull_files(hub, repo, self._pull(repo, g))[:3000]
        self._ok(200, self._page(files, q))

    def _r_merge(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        uid = self._writable(repo, 403)
        pr = self._pull(repo, g)
        method = body.get("merge_method", "merge")
        if method not in ("merge", "squash", "rebase"):
            raise _ApiError(422, "Validation Failed")
        if method != "merge":
            raise _ApiError(405, f"Merge method {method} is not allowed on this repository")
        head_sha, base_sha = self._pull_shas(hub, repo, pr)
        not_mergeable = _ApiError(405, "Pull Request is not mergeable")
        if pr.state != "open" or head_sha is None or base_sha is None:
            raise not_mergeable
        if body.get("sha") and body["sha"] != head_sha:
            raise _ApiError(409, "Head branch was modified. Review and try the merge again.")
        if hub.is_ancestor(head_sha, base_sha):
            raise not_mergeable
        flat = hub.merge_flat(hub.merge_base(base_sha, head_sha), base_sha, head_sha)
        if flat is None:
            raise not_mergeable
        head_owner = hub.login(hub.repos[pr.head_repo.lower()].owner_id)
        title = (
            body.get("commit_title")
            or f"Merge pull request #{pr.number} from {head_owner}/{pr.head_ref}"
        )
        message = title + (f"\n\n{body.get('commit_message') or pr.title}")
        login = hub.login(uid)
        who = {"name": login, "email": f"{uid}+{login}@users.noreply.github.com"}
        hub.tick()
        merge_sha = hub.put_commit(hub.build_tree(flat), [base_sha, head_sha], message, who)
        repo.refs[pr.base_ref] = merge_sha
        now = _iso(hub.clock)
        pr.state, pr.merged, pr.merged_at, pr.closed_at = "closed", True, now, now
        pr.merge_commit_sha, pr.frozen_head, pr.frozen_base = merge_sha, head_sha, base_sha
        self._ok(
            200, {"sha": merge_sha, "merged": True, "message": "Pull Request successfully merged"}
        )

    def _label_docs(self, pr: _Pull) -> list[dict]:
        return [
            {"id": i + 1, "name": n, "color": "ededed", "default": False, "description": None}
            for i, n in enumerate(pr.labels)
        ]

    def _r_labels_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._ok(200, self._label_docs(self._pull(repo, g)))

    def _r_labels_add(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo, 403)
        pr = self._pull(repo, g)
        names = body.get("labels", body) if isinstance(body, dict) else body
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise _ApiError(422, "Validation Failed")
        for label in names:
            if label not in pr.labels:
                pr.labels.append(label)
        self._ok(200, self._label_docs(pr))

    def _r_label_del(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo, 403)
        pr = self._pull(repo, g)
        if g["name"] not in pr.labels:
            raise _ApiError(404, "Label does not exist")
        pr.labels.remove(g["name"])
        self._ok(200, self._label_docs(pr))

    def _r_comments_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._ok(200, self._page(self._pull(repo, g).comments, q))

    def _r_comment_add(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        pr = self._pull(repo, g)
        uid = self._need_user()
        text = body.get("body")
        if not isinstance(text, str) or not text:
            raise _ApiError(422, "Validation Failed")
        now = _iso(hub.tick())
        cid = sum(len(p.comments) for p in repo.pulls.values()) + 1
        full = hub.full_name(repo)
        doc = {
            "id": cid,
            "body": text,
            "user": self._user_doc(hub, uid),
            "created_at": now,
            "updated_at": now,
            "url": f"/repos/{full}/issues/comments/{cid}",
            "issue_url": f"/repos/{full}/issues/{pr.number}",
            "html_url": f"https://github.example/{full}/pull/{pr.number}#issuecomment-{cid}",
        }
        pr.comments.append(doc)
        self._ok(201, doc)

    # --- spike additions (rate limit, contents write, rulesets, workflows) ---------
    def _protected(self, repo: _Repo, branch: str, rule: str) -> bool:
        if branch != repo.default_branch:
            return False
        return any(
            rule in [r["type"] for r in rs.get("rules", [])] and rs.get("enforcement") == "active"
            for rs in repo.rulesets
        )

    def _r_rate_limit(self, hub, g, q, body, name):
        self._ok(200, {"resources": {"core": {"limit": 5000, "remaining": 4990, "used": 10}}})

    def _r_contents_put(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo, 404)
        branch = body.get("branch") or repo.default_branch
        tip = repo.refs.get(branch)
        if tip is None:
            raise _ApiError(404, "Branch not found")
        try:
            data = base64.b64decode(body.get("content", ""), validate=True)
        except ValueError:
            raise _ApiError(422, "content is not valid Base64") from None
        flat = hub.flatten(hub.commit_tree(tip))
        old = flat.get(g["path"])
        if old is not None and body.get("sha") != old[1]:
            raise _ApiError(409, f"{g['path']} does not match {old[1]}")
        if old is None and body.get("sha"):
            raise _ApiError(422, "sha was supplied but the file does not exist")
        flat[g["path"]] = (FILE_MODE, hub.put_blob(data))
        hub.tick()
        who = {"name": hub.login(repo.owner_id), "email": "op@example.invalid"}
        commit = hub.put_commit(hub.build_tree(flat), [tip], str(body.get("message", "")), who)
        repo.refs[branch] = commit
        content = {"path": g["path"], "sha": flat[g["path"]][1], "type": "file"}
        self._ok(200 if old else 201, {"content": content, "commit": {"sha": commit}})

    def _r_ref_delete(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo)
        if g["b"] not in repo.refs:
            raise _ApiError(422, "Reference does not exist")
        if self._protected(repo, g["b"], "deletion"):
            raise _ApiError(403, "Cannot delete this protected ref.")
        del repo.refs[g["b"]]
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _r_rulesets_get(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._ok(200, [{"id": r["id"], "name": r["name"]} for r in repo.rulesets])

    def _r_rulesets_add(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo, 403)
        doc = dict(body, id=len(repo.rulesets) + 1)
        repo.rulesets.append(doc)
        self._ok(201, doc)

    def _r_actions_perm(self, hub, g, q, body, name):
        self._repo(hub, g, name)
        self._ok(
            200, {"default_workflow_permissions": "read", "can_approve_pull_request_reviews": False}
        )

    def _r_workflow(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        if f".github/workflows/{g['wf']}" not in self.state.files_at(hub.full_name(repo)):
            raise _ApiError(404, "Not Found")
        self._ok(
            200,
            {"id": 1, "name": g["wf"], "state": "active", "path": f".github/workflows/{g['wf']}"},
        )

    def _r_dispatch(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        self._writable(repo, 403)
        full = hub.full_name(repo)
        if f".github/workflows/{g['wf']}" not in self.state.files_at(full):
            raise _ApiError(404, "Not Found")
        run = {
            "id": 9000 + len(repo.runs) + 1,
            "event": "workflow_dispatch",
            "head_branch": body.get("ref", repo.default_branch),
            "status": "queued",
            "conclusion": None,
            "created_at": _iso(hub.tick()),
            "run_started_at": _iso(hub.tick()),
            "updated_at": _iso(hub.tick()),
            "_polls": self.state.run_polls,
        }
        repo.runs.append(run)
        runner = self.state.workflow_runner

        def job() -> None:
            try:
                if callable(runner):
                    runner(self.state, full)
                run["_result"] = "success"
            except Exception:  # noqa: BLE001 - a failing job is a failed run
                run["_result"] = "failure"

        run["_thread"] = threading.Thread(target=job, daemon=True)
        run["_thread"].start()
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _r_runs(self, hub, g, q, body, name):
        repo = self._repo(hub, g, name)
        shown = []
        for run in repo.runs:
            if q.get("event") and run["event"] != q["event"]:
                continue
            thread = run["_thread"] if "_thread" in run else None
            if thread is not None and not thread.is_alive() and run["_polls"] <= 0:
                run["status"], run["conclusion"] = "completed", run.get("_result", "success")
            else:
                run["_polls"] -= 1
                run["status"] = "in_progress"
            shown.append({k: v for k, v in run.items() if not k.startswith("_")})
        newest_first = list(reversed(shown))
        if q.get("per_page"):
            newest_first = newest_first[: max(int(q["per_page"]), 1)]
        self._ok(200, {"total_count": len(shown), "workflow_runs": newest_first})


class _Handler(_RestMixin, BaseHTTPRequestHandler):
    server_version = "FakeGitHub"
    state: FakeGitHubState

    def log_message(self, format, *args):  # noqa: A002 - silence the default stderr log
        pass

    # --- plumbing -----------------------------------------------------------------
    def _send(self, status: int, doc: dict, headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(doc).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        merged = {"x-ratelimit-limit": "5000", "x-ratelimit-remaining": "4999", **(headers or {})}
        for key, value in merged.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _form(self) -> dict[str, str]:
        parsed = urllib.parse.parse_qs(self._body().decode(), keep_blank_values=True)
        return {k: v[0] for k, v in parsed.items()}

    def _bearer(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        return auth[7:] if auth.startswith("Bearer ") else None

    def _fail(self, endpoint: str) -> bool:
        st = self.state
        mode = st.fail.get(endpoint) or st.fail.get("*")
        for key in (endpoint, "*"):
            if st.fail_once.get(key):
                mode = st.fail_once[key].pop(0)
                break
        if mode == "500":
            self._send(500, {"message": "Server Error"})
        elif mode == "429":
            self._send(
                429,
                {"message": "rate limited"},
                {"Retry-After": str(st.retry_after_s)},
            )
        elif mode == "403rl":
            self._send(
                403,
                {"message": "secondary rate limit"},
                {"Retry-After": str(st.retry_after_s), "x-ratelimit-remaining": "0"},
            )
        else:
            return False
        return True

    def _begin(self, method: str, endpoint: str) -> bool:
        """Record the request; True when a failure switch already answered it."""
        self.state.requests.append((method, endpoint))
        return self._fail(endpoint)

    # --- routes -------------------------------------------------------------------
    def do_GET(self):  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path == "/user":
            self._user()
        else:
            self._rest("GET")

    def do_PATCH(self):  # noqa: N802
        self._rest("PATCH")

    def do_PUT(self):  # noqa: N802
        self._rest("PUT")

    def do_DELETE(self):  # noqa: N802
        self._rest("DELETE")

    def do_POST(self):  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login/device/code":
            self._device_code()
        elif path == "/login/oauth/access_token":
            self._access_token()
        elif path == f"/applications/{self.state.client_id}/token":
            self._token_check()
        elif path.startswith("/app/installations/") and path.endswith("/access_tokens"):
            self._installation_token(path.split("/")[3])
        else:
            self._rest("POST")

    def _user(self) -> None:
        if self._begin("GET", "user"):
            return
        st = self.state
        info = st.tokens.get(self._bearer() or "")
        if info is None or info.expired or info.user_id not in st.users:
            self._send(401, {"message": "Bad credentials"})
            return
        self._send(
            200,
            {"id": info.user_id, "login": st.users[info.user_id]},
            {"x-oauth-scopes": info.scopes} if info.scopes else None,
        )

    def _device_code(self) -> None:
        form = self._form()
        if self._begin("POST", "device_code"):
            return
        st = self.state
        if form.get("client_id") != st.client_id:
            self._send(200, {"error": "incorrect_client_credentials"})
            return
        device_code = secrets.token_hex(20)
        user_code = f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
        with st.lock:
            st.devices[device_code] = _Device(user_code)
        self._send(
            200,
            {
                "device_code": device_code,
                "user_code": user_code,
                "verification_uri": "https://github.example/login/device",
                "expires_in": 900,
                "interval": st.interval_s,
            },
        )

    def _access_token(self) -> None:
        form = self._form()
        if self._begin("POST", "access_token"):
            return
        st = self.state
        grant = form.get("grant_type")
        if form.get("client_id") != st.client_id:
            self._send(200, {"error": "incorrect_client_credentials"})
        elif grant == DEVICE_GRANT:
            self._device_grant(form.get("device_code", ""))
        elif grant == "refresh_token":
            self._refresh_grant(form.get("refresh_token", ""))
        else:
            self._send(200, {"error": "unsupported_grant_type"})

    def _new_pair(self, user_id: int) -> dict:
        st = self.state
        if st.oauth_app:
            access = "gho_" + secrets.token_hex(16)
            st.tokens[access] = _Token(user_id, st.client_id, scopes="public_repo")
            return {"access_token": access, "token_type": "bearer", "scope": "public_repo"}
        access = "ghu_" + secrets.token_hex(16)
        refresh = "ghr_" + secrets.token_hex(24)
        st.tokens[access] = _Token(user_id, st.client_id, refresh)
        st.refresh_tokens[refresh] = access
        return {
            "access_token": access,
            "expires_in": 28800,
            "refresh_token": refresh,
            "refresh_token_expires_in": 15811200,
            "token_type": "bearer",
            "scope": "",
        }

    def _device_grant(self, device_code: str) -> None:
        st = self.state
        with st.lock:
            dev = st.devices.get(device_code)
            if dev is None:
                self._send(200, {"error": "bad_verification_code"})
            elif dev.expired:
                self._send(200, {"error": "expired_token"})
            elif dev.denied:
                self._send(200, {"error": "access_denied"})
            elif dev.approved_user is None:
                self._send(200, {"error": "authorization_pending"})
            else:
                self._send(200, self._new_pair(dev.approved_user))

    def _refresh_grant(self, refresh: str) -> None:
        st = self.state
        with st.lock:
            access = st.refresh_tokens.get(refresh)
            if access is None or refresh in st.used_refresh:
                self._send(200, {"error": "bad_refresh_token"})
                return
            # Rotation: the old refresh token works once.
            st.used_refresh.add(refresh)
            self._send(200, self._new_pair(st.tokens[access].user_id))

    def _token_check(self) -> None:
        raw = self._body()
        if self._begin("POST", "token_check"):
            return
        st = self.state
        expected = base64.b64encode(f"{st.client_id}:{st.client_secret}".encode()).decode()
        if self.headers.get("Authorization") != f"Basic {expected}":
            self._send(401, {"message": "Bad credentials"})
            return
        try:
            token = json.loads(raw).get("access_token", "")
        except (ValueError, AttributeError):
            self._send(422, {"message": "Validation Failed"})
            return
        info = st.tokens.get(token)
        if info is None or info.app_client_id != st.client_id or info.expired:
            self._send(404, {"message": "Not Found"})
            return
        self._send(
            200,
            {
                "id": 1,
                "token": token,
                "app": {"client_id": st.client_id, "name": "fake app"},
                "user": {"id": info.user_id, "login": st.users.get(info.user_id, "?")},
            },
        )

    def _verify_jwt(self, jwt: str) -> dict | None:
        st = self.state
        parts = jwt.split(".")
        if len(parts) != 3 or st.public_key_path is None:
            return None
        try:
            header = json.loads(_b64url_decode(parts[0]))
            claims = json.loads(_b64url_decode(parts[1]))
            signature = _b64url_decode(parts[2])
        except ValueError:
            return None
        if header.get("alg") != "RS256" or not isinstance(claims, dict):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            sig_path = Path(tmp) / "sig"
            sig_path.write_bytes(signature)
            proc = subprocess.run(
                [
                    "openssl",
                    "dgst",
                    "-sha256",
                    "-verify",
                    str(st.public_key_path),
                    "-signature",
                    str(sig_path),
                ],
                input=f"{parts[0]}.{parts[1]}".encode(),
                capture_output=True,
                check=False,
            )
        if proc.returncode != 0:
            return None
        iat, exp = claims.get("iat"), claims.get("exp")
        if not isinstance(iat, int) or not isinstance(exp, int) or not iat < exp <= iat + 600:
            return None
        return claims

    def _installation_token(self, installation_id: str) -> None:
        self._body()
        if self._begin("POST", "installation_token"):
            return
        st = self.state
        claims = self._verify_jwt(self._bearer() or "")
        if claims is None or str(claims.get("iss")) not in (str(st.app_id), st.client_id):
            self._send(401, {"message": "A JSON web token could not be decoded"})
            return
        st.jwts_seen.append(claims)
        if installation_id != str(st.installation_id):
            self._send(404, {"message": "Not Found"})
            return
        # ASSUMPTION(S11): the new token form is ghs_<app id>_<long opaque part>.
        token = f"ghs_{st.app_id}_" + secrets.token_urlsafe(120)
        st.installation_tokens.append(token)
        expires = datetime.fromtimestamp(time.time() + st.installation_token_ttl_s, UTC)
        self._send(
            201,
            {
                "token": token,
                "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "permissions": {"contents": "write", "metadata": "read"},
                "repository_selection": "selected",
            },
        )


def start_fake_github(*, with_keys: bool = True):
    """Start the fake and return ``(base_url, state, stop)``."""
    state = FakeGitHubState()
    workdir = Path(tempfile.mkdtemp(prefix="fake-github-"))
    state.client_secret_file = workdir / "client_secret.txt"
    state.client_secret_file.write_text(state.client_secret + "\n", encoding="utf-8")
    if with_keys:
        key = workdir / "app-key.pem"
        pub = workdir / "app-key.pub.pem"
        subprocess.run(
            ["openssl", "genrsa", "-out", str(key), "2048"], check=True, capture_output=True
        )
        subprocess.run(
            ["openssl", "rsa", "-in", str(key), "-pubout", "-out", str(pub)],
            check=True,
            capture_output=True,
        )
        state.private_key_path, state.public_key_path = key, pub

    handler = type("_BoundHandler", (_Handler,), {"state": state})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def stop() -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        for path in workdir.iterdir():
            path.unlink()
        workdir.rmdir()

    return f"http://127.0.0.1:{server.server_address[1]}", state, stop
