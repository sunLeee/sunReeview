"""Profile P spike items S8, K2, K1 and K3: fork and pull request, no server (standard library).

The items follow ``docs/spike/github-contract-p.md``. Two accounts act:

* OPS owns the public temporary repository ``cfg.repo``. Its token (a 0600 file made from
  ``gh auth token``) is the secret ``ops-token``.
* LEARNER forks it. Its token is an OAuth App device flow token with the scope ``public_repo``
  (S8 makes it and keeps it in ``<SPIKE_DIR>/learner_token``, 0600) or the secret
  ``learner-token`` when the owner gives one.

Items (``all`` runs them in this order):

* S8  device flow, ``GET /user``, fork and wait, Git Data commits with ``force=false`` (a
  non-fast-forward update must be refused), a pull request that a later push updates, the merge
  by OPS, a new pull request from the same branch (VA-C35), the recovery that moves the branch
  to the tip of ``main`` and ``merge-upstream``. With ``--s8-probe-refresh`` the refresh grant is
  sent once with ``client_id`` only and a placeholder value; only status and error code are kept.
* K2  a ruleset that forbids force-push and deletion of ``main``; the merge still works.
* K1  merge with the head ``sha`` pinned (a stale ``sha`` must answer 409), then the validator:
  the files of ``sunreeview ops init-records-repo`` go to the repository through the Contents
  API, ``workflow_dispatch`` runs the workflow and the pull request must be labelled, commented
  on and merged by ``GITHUB_TOKEN``.
* K3  the workflow triggers, the state of the workflow and the observed ``schedule`` runs.

``setup-check`` (see :func:`run_setup_check`) only reads and tells what is still missing.

Every ``run_<item>`` calls :func:`core.require_safe_to_run` itself. Rate limits are only observed
(``x-ratelimit-*`` headers of every answer and ``GET /rate_limit``); no limit is ever probed.
Evidence holds statuses and masked values, never a token and never a response body.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import stat
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .core import (
    REPO_PATTERN,
    UNCONFIRMED,
    EvidenceResult,
    HttpClient,
    HttpResponse,
    RunContext,
    SecretSource,
    SpikeConfig,
    SpikeError,
    mask_token,
    read_secret,
    register_secret,
    require_safe_to_run,
)

OPS_SECRET = "ops-token"
LEARNER_SECRET = "learner-token"
LEARNER_STORE = "learner_token"
OAUTH_SCOPE = "public_repo"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
WORKFLOW_FILE = "validate-records.yml"
WORKFLOW_PATH = f".github/workflows/{WORKFLOW_FILE}"
PYZ_PATH = "tools/validate.pyz"
RULESET_NAME = "sunreeview-spike-main"
DEFAULT_DEVICE_LIFETIME = 900
FORK_TRIES = 30
FORK_WAIT_S = 2.0
REF_READ_TRIES = 5
REF_READ_WAIT_S = 2.0
PR_HEAD_TRIES = 15
PR_HEAD_WAIT_S = 2.0
RUN_WAIT_S = 600.0
RUN_POLL_S = 10.0
MAX_POLLS = 400  # never loop longer than this, whatever the clock says


class _Stop(SpikeError):
    """The item cannot go on (a missing precondition). The steps so far stay in the evidence."""


def add_arguments(parser: Any) -> None:
    """Item specific options (names start with the item id, see the module contract)."""
    parser.add_argument(
        "--s8-max-wait",
        dest="s8_max_wait",
        type=float,
        default=None,
        help="S8: stop waiting for the browser approval after this many seconds",
    )
    parser.add_argument(
        "--s8-probe-refresh",
        dest="s8_probe_refresh",
        action="store_true",
        help="S8: send the refresh grant once (client_id only) and record status and error code",
    )
    parser.add_argument(
        "--k1-max-wait",
        dest="k1_max_wait",
        type=float,
        default=RUN_WAIT_S,
        help="K1: seconds to wait for the dispatched workflow run",
    )


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------


def _obj(response: HttpResponse) -> dict[str, Any]:
    return response.body if isinstance(response.body, dict) else {}


def _text(data: Mapping[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) and value else None


def _split_repo(cfg: SpikeConfig) -> tuple[str, str]:
    owner, _, name = cfg.repo.partition("/")
    if not REPO_PATTERN.fullmatch(cfg.repo) or not owner or not name:
        raise _Stop(f"repo {cfg.repo!r} is not OWNER/sunreeview-spike...")
    return owner, name


def _write_private_file(path: Path, text: str) -> None:
    """Replace ``path`` with ``text`` (mode 0600) through a temporary file."""
    if path.is_symlink():
        raise SpikeError(f"{path.name} in SPIKE_DIR is a symbolic link")
    handle, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _stored_learner_token(cfg: SpikeConfig, ctx: RunContext) -> str | None:
    if cfg.spike_dir is None:
        return None
    path = cfg.spike_dir / LEARNER_STORE
    if not path.is_file():
        return None
    return read_secret(SecretSource(file=path), ctx.environ, repo_root=cfg.repo_root)


def _secret_or_none(ctx: RunContext, name: str) -> str | None:
    if name not in ctx.cfg.secrets:
        return None
    return ctx.secret(name)


def _iso_epoch(text: object) -> float | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _scopes(response: HttpResponse) -> str | None:
    return response.headers.get("x-oauth-scopes")


# --------------------------------------------------------------------------------------------
# Actors: the two accounts, their tokens and the shared calls
# --------------------------------------------------------------------------------------------


@dataclass
class _Actors:
    cfg: SpikeConfig
    ctx: RunContext
    result: EvidenceResult
    api: HttpClient
    owner: str
    name: str
    ops: str
    ops_login: str = ""
    learner: str = ""
    learner_id: int = 0
    learner_login: str = ""

    @property
    def repo(self) -> str:
        return self.cfg.repo

    @property
    def fork(self) -> str:
        return f"{self.learner_login}/{self.name}"

    @property
    def branch(self) -> str:
        return f"learner/{self.learner_id}"

    def ops_call(self, method: str, path: str, **kw: Any) -> HttpResponse:
        return self.api.request(method, path, token=self.ops, **kw)

    def learner_call(self, method: str, path: str, **kw: Any) -> HttpResponse:
        return self.api.request(method, path, token=self.learner, **kw)

    def step(
        self,
        name: str,
        response: HttpResponse,
        method: str,
        *,
        ok: bool | None,
        observed: Mapping[str, Any] | None = None,
        expected: Any = None,
    ) -> None:
        self.result.add_response(
            name, response, method=method, observed=dict(observed or {}), expected=expected, ok=ok
        )

    def need(self, response: HttpResponse, statuses: tuple[int, ...], what: str) -> HttpResponse:
        """Return ``response`` when its status is expected, else record the failure and stop."""
        if response.status not in statuses:
            observed = {"message": response.message()}
            self.step(f"Failed: {what}", response, "-", ok=False, observed=observed)
            raise _Stop(f"{what} answered {response.status}")
        return response


def _identify(actors: _Actors, who: str, token: str) -> tuple[int, str]:
    """``GET /user`` with one token. Records the login and the scopes the token carries."""
    response = actors.api.request("GET", "/user", token=token)
    data = _obj(response)
    user_id, login = data.get("id"), data.get("login")
    ok = (
        response.status == 200
        and isinstance(user_id, int)
        and not isinstance(user_id, bool)
        and isinstance(login, str)
    )
    actors.step(
        f"GET /user with the {who} token",
        response,
        "GET",
        ok=ok,
        observed={
            "id_is_number": isinstance(user_id, int) and not isinstance(user_id, bool),
            "login": login,
            "x-oauth-scopes": _scopes(response),
            "token_masked": mask_token(token),
        },
        expected={"status": 200, "id_is_number": True},
    )
    if not ok or not isinstance(user_id, int) or not isinstance(login, str):
        raise _Stop(f"the {who} token does not work (GET /user answered {response.status})")
    return user_id, login


def _open_actors(
    cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult, *, learner: str | None = ""
) -> _Actors:
    """Read the tokens, check who they belong to and that the repository is public.

    ``learner=""`` takes the learner token from the secret or the stored file; ``None`` means
    the caller makes it (S8 device flow) and fills ``learner`` itself.
    """
    owner, name = _split_repo(cfg)
    try:
        ops = ctx.secret(OPS_SECRET)
    except SpikeError as exc:
        raise _Stop(
            f"the OPS token is missing: give --secret-file {OPS_SECRET}=PATH or "
            "SPIKE_OPS_TOKEN_FILE"
        ) from exc
    actors = _Actors(cfg, ctx, result, ctx.api_client(), owner, name, ops)
    _, actors.ops_login = _identify(actors, "OPS", ops)
    if actors.ops_login.lower() != owner.lower():
        raise _Stop("the OPS token does not belong to the owner of the repository")
    if cfg.ops_login and cfg.ops_login.lower() != actors.ops_login.lower():
        raise _Stop("the OPS token does not belong to --ops-login")
    if learner is not None:
        token = learner or _secret_or_none(ctx, LEARNER_SECRET) or _stored_learner_token(cfg, ctx)
        if not token:
            raise _Stop("no LEARNER token: run S8 first or give --secret-file learner-token=PATH")
        _attach_learner(actors, token)
    return actors


def _attach_learner(actors: _Actors, token: str) -> None:
    register_secret(token)
    actors.learner = token
    actors.learner_id, actors.learner_login = _identify(actors, "LEARNER", token)
    cfg = actors.cfg
    if actors.learner_login.lower() == actors.owner.lower():
        raise _Stop("OPS and LEARNER are the same account")
    if cfg.learner_login and cfg.learner_login.lower() != actors.learner_login.lower():
        raise _Stop("the LEARNER token does not belong to --learner-login")
    response = actors.learner_call("GET", f"/repos/{actors.repo}")
    data = _obj(response)
    public = data.get("private") is False
    actors.step(
        "GET the operator repository as LEARNER (it must be public)",
        response,
        "GET",
        ok=response.status == 200 and public,
        observed={"private": data.get("private"), "default_branch": data.get("default_branch")},
        expected={"status": 200, "private": False},
    )
    if response.status != 200 or not public:
        raise _Stop("the operator repository is not public (or not readable)")


# --------------------------------------------------------------------------------------------
# Git Data API and pull request helpers (the calls of src/sunreeview/app/gh_transport.py)
# --------------------------------------------------------------------------------------------


def _ref_sha(response: HttpResponse) -> str | None:
    obj = _obj(response).get("object")
    sha = obj.get("sha") if isinstance(obj, dict) else None
    return sha if response.status == 200 and isinstance(sha, str) else None


def _tip(actors: _Actors, repo: str, branch: str, *, learner: bool = True) -> str | None:
    call = actors.learner_call if learner else actors.ops_call
    return _ref_sha(call("GET", f"/repos/{repo}/git/ref/heads/{branch}"))


def _make_commit(
    actors: _Actors, parent: str, files: Mapping[str, bytes], message: str
) -> tuple[str, list[int]]:
    """Blob, tree (``base_tree``) and commit on the fork. Does not move any ref."""
    fork = actors.fork
    statuses: list[int] = []
    parent_doc = actors.need(
        actors.learner_call("GET", f"/repos/{fork}/git/commits/{parent}"), (200,), "GET commit"
    )
    tree = _obj(parent_doc).get("tree")
    base_tree = tree.get("sha") if isinstance(tree, dict) else None
    entries = []
    for path, data in sorted(files.items()):
        blob = actors.need(
            actors.learner_call(
                "POST",
                f"/repos/{fork}/git/blobs",
                json_body={"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"},
            ),
            (201,),
            "POST blob",
        )
        statuses.append(blob.status)
        entries.append(
            {"path": path, "mode": "100644", "type": "blob", "sha": _obj(blob).get("sha")}
        )
    new_tree = actors.need(
        actors.learner_call(
            "POST",
            f"/repos/{fork}/git/trees",
            json_body={"base_tree": base_tree, "tree": entries},
        ),
        (201,),
        "POST tree",
    )
    statuses.append(new_tree.status)
    commit = actors.need(
        actors.learner_call(
            "POST",
            f"/repos/{fork}/git/commits",
            json_body={"message": message, "tree": _obj(new_tree).get("sha"), "parents": [parent]},
        ),
        (201,),
        "POST commit",
    )
    statuses.append(commit.status)
    sha = _text(_obj(commit), "sha")
    if sha is None:
        raise _Stop("the commit answer has no sha")
    return sha, statuses


def _move_ref(
    actors: _Actors, branch: str, sha: str, *, force: bool = False, learner: bool = True
) -> HttpResponse:
    call = actors.learner_call if learner else actors.ops_call
    repo = actors.fork if learner else actors.repo
    return call(
        "PATCH", f"/repos/{repo}/git/refs/heads/{branch}", json_body={"sha": sha, "force": force}
    )


def _push(
    actors: _Actors, branch: str, files: Mapping[str, bytes], label: str, *, expect_ff: bool = True
) -> str:
    """One commit on top of the branch tip, ref update with ``force=false``. Records one step."""
    tip = _tip(actors, actors.fork, branch)
    for _ in range(REF_READ_TRIES):
        if tip is not None:
            break
        # Real GitHub answered 404 for a ref read right after the ref was created (seen in K1).
        actors.ctx.sleep(REF_READ_WAIT_S)
        tip = _tip(actors, actors.fork, branch)
    if tip is None:
        raise _Stop(f"the branch {branch} of the fork has no tip")
    sha, statuses = _make_commit(actors, tip, files, label)
    response = _move_ref(actors, branch, sha)
    actors.step(
        f"Commit with the Git Data API and update the ref with force=false ({label})",
        response,
        "PATCH",
        ok=response.status == 200,
        observed={"blob_tree_commit_statuses": statuses, "moved_to_new_commit": response.ok},
        expected={"status": 200},
    )
    if response.status != 200:
        raise _Stop("a fast-forward ref update was refused")
    return sha


def _fresh_branch(actors: _Actors, branch: str) -> str:
    """Make ``branch`` of the fork point at the tip of the operator's ``main``. Returns its tip.

    A fork that is behind the operator's ``main`` refuses a ref at the operator's sha (422,
    seen on real GitHub). Then the branch starts at the fork's own ``main`` tip and
    ``merge-upstream`` catches it up, as the app does.
    """
    main = _tip(actors, actors.repo, "main", learner=False)
    if main is None:
        raise _Stop("the operator repository has no main branch tip")
    exists = _tip(actors, actors.fork, branch) is not None
    if exists:  # an earlier run left it behind: this fork exists only for the spike
        response = _move_ref(actors, branch, main, force=True)
    else:
        response = actors.learner_call(
            "POST",
            f"/repos/{actors.fork}/git/refs",
            json_body={"ref": f"refs/heads/{branch}", "sha": main},
        )
    if response.status in (200, 201):
        return main
    if response.status != 422:
        actors.need(response, (200, 201), f"create or reset branch {branch}")
    fork_tip = _tip(actors, actors.fork, "main")
    if fork_tip is None:
        raise _Stop("the fork has no main branch tip")
    if exists:
        actors.need(_move_ref(actors, branch, fork_tip, force=True), (200,), f"reset {branch}")
    else:
        made = actors.learner_call(
            "POST",
            f"/repos/{actors.fork}/git/refs",
            json_body={"ref": f"refs/heads/{branch}", "sha": fork_tip},
        )
        actors.need(made, (201,), f"create branch {branch} at the fork tip")
    caught_up = actors.learner_call(
        "POST", f"/repos/{actors.fork}/merge-upstream", json_body={"branch": branch}
    )
    actors.need(caught_up, (200,), f"merge-upstream for {branch}")
    return _tip(actors, actors.fork, branch) or main


def _open_pr(actors: _Actors, branch: str, title: str) -> HttpResponse:
    return actors.learner_call(
        "POST",
        f"/repos/{actors.repo}/pulls",
        json_body={
            "title": title,
            "head": f"{actors.learner_login}:{branch}",
            "base": "main",
            "body": "Synthetic data of the sunReeview GitHub spike.",
            "maintainer_can_modify": False,
        },
    )


def _pr_head(actors: _Actors, number: int) -> tuple[str | None, str | None, bool]:
    """(head sha, state, merged) of a pull request, read as OPS."""
    data = _obj(actors.ops_call("GET", f"/repos/{actors.repo}/pulls/{number}"))
    head = data.get("head")
    sha = head.get("sha") if isinstance(head, dict) else None
    return sha, _text(data, "state"), data.get("merged") is True


def _merge(actors: _Actors, number: int, sha: str) -> HttpResponse:
    return actors.ops_call(
        "PUT",
        f"/repos/{actors.repo}/pulls/{number}/merge",
        json_body={"merge_method": "merge", "sha": sha},
    )


def _close_pr(actors: _Actors, number: int) -> None:
    actors.ops_call("PATCH", f"/repos/{actors.repo}/pulls/{number}", json_body={"state": "closed"})


def _synthetic(learner_id: int, tag: str) -> dict[str, bytes]:
    path = f"learners/{learner_id}/spike/{tag}.txt"
    return {path: f"Synthetic spike data {tag}\n".encode()}


def _ensure_fork(actors: _Actors, *, record_second_post: bool = False) -> bool:
    """Fork when the fork is missing, then wait until it is ready. True when it was made now."""
    first = actors.learner_call("GET", f"/repos/{actors.fork}")
    made = False
    if first.status == 404:
        post = actors.learner_call(
            "POST", f"/repos/{actors.repo}/forks", json_body={"default_branch_only": True}
        )
        post_data = _obj(post)
        actors.step(
            "POST /forks with default_branch_only as LEARNER",
            post,
            "POST",
            ok=post.status in (200, 202),
            observed={
                "full_name": post_data.get("full_name"),
                "fork": post_data.get("fork"),
                "default_branch_only_sent": True,
            },
            expected={"status": 202},
        )
        actors.need(post, (200, 202), "POST fork")
        made = True
    for polls in range(1, FORK_TRIES + 1):
        ready = actors.learner_call("GET", f"/repos/{actors.fork}")
        data = _obj(ready)
        parent = data.get("parent")
        parent_name = parent.get("full_name") if isinstance(parent, dict) else None
        if ready.status == 200 and data.get("fork") is True:
            if str(parent_name).lower() != actors.repo.lower():
                # An older fork of some other repository under the same name: never write to it.
                actors.step(
                    "The existing fork is not a fork of the operator repository",
                    ready,
                    "GET",
                    ok=False,
                    observed={"parent": parent_name},
                    expected={"fork": True, "parent": actors.repo},
                )
                raise _Stop(f"{actors.fork} is a fork of {parent_name}, not of {actors.repo}")
            main = actors.learner_call("GET", f"/repos/{actors.fork}/git/ref/heads/main")
            if main.status == 200:
                actors.step(
                    "Wait until the fork is readable (GET fork, then its main ref)",
                    ready,
                    "GET",
                    ok=str(parent_name).lower() == actors.repo.lower(),
                    observed={"polls": polls, "parent": parent_name, "main_ref_status": 200},
                    expected={"fork": True, "parent": actors.repo},
                )
                break
        actors.ctx.sleep(FORK_WAIT_S)
    else:
        raise _Stop("the fork was not ready in time")
    if record_second_post:
        again = actors.learner_call(
            "POST", f"/repos/{actors.repo}/forks", json_body={"default_branch_only": True}
        )
        data = _obj(again)
        actors.step(
            "POST /forks again while the fork exists (does it tell, or must GET be used?)",
            again,
            "POST",
            ok=None,
            observed={"full_name": data.get("full_name"), "fork": data.get("fork")},
            expected="observation only (contract 18.2 S8 item 4)",
        )
    return made


def _observe_rate_limit(actors: _Actors) -> None:
    """``GET /rate_limit`` does not count against the limit. Observation only."""
    for who, call in (("OPS", actors.ops_call), ("LEARNER", actors.learner_call)):
        if who == "LEARNER" and not actors.learner:
            continue
        response = call("GET", "/rate_limit")
        resources = _obj(response).get("resources")
        core_limit = resources.get("core") if isinstance(resources, dict) else None
        actors.step(
            f"GET /rate_limit as {who} (observation only, no limit is probed)",
            response,
            "GET",
            ok=None,
            observed={"core": core_limit},
        )


# --------------------------------------------------------------------------------------------
# Item wrapper
# --------------------------------------------------------------------------------------------


def _run_item(
    item: str,
    cfg: SpikeConfig,
    ctx: RunContext,
    body: Callable[[SpikeConfig, RunContext, EvidenceResult], None],
) -> EvidenceResult:
    require_safe_to_run(cfg)  # every item runner calls the guard itself
    result = EvidenceResult(item)
    try:
        body(cfg, ctx, result)
    except _Stop as stop:
        result.add_step(
            "The item stopped before its end",
            method="LOCAL",
            url="stop",
            observed={"reason": str(stop)},
            ok=False,
        )
        result.verdict_suggestion = UNCONFIRMED
        result.notes = f"항목이 끝까지 가지 못했습니다: {stop}"
        return result
    return result


# --------------------------------------------------------------------------------------------
# S8
# --------------------------------------------------------------------------------------------


def describe_s8() -> str:
    return (
        "S8. public_repo로 fork, commit, PR, 병합, 병합 뒤 새 PR (프로필 P).\n"
        "  1. device flow: POST {web}/login/device/code (client_id만, scope=public_repo). 코드와 "
        "주소를 출력하면 LEARNER 브라우저에서 승인하고, 도구는 승인될 때까지 폴링합니다.\n"
        "  2. GET /user (LEARNER)와 GET /user (OPS)의 id와 login. 토큰 범위 헤더를 기록합니다.\n"
        "  3. LEARNER가 POST /repos/<REPO>/forks(default_branch_only)를 보내고 fork가 읽힐 때까지 "
        "기다립니다. 한 번 더 POST해 기존 fork의 응답을 봅니다.\n"
        "  4. 브랜치 learner/<id>에 blob, tree, commit을 만들고 PATCH ref를 force=false로 "
        "보냅니다. "
        "갈라진 commit의 갱신은 거절되어야 합니다.\n"
        "  5. LEARNER가 main을 향한 PR을 열고, 같은 브랜치에 commit을 더 올려 PR이 "
        "갱신되는지 봅니다.\n"
        "  6. OPS가 PUT .../merge(merge_method=merge, sha 고정)로 병합하고 PR이 닫히는지 봅니다.\n"
        "  7. 병합 뒤 같은 브랜치에서 새 PR을 열 수 있는지(VA-C35), merge-upstream의 응답, "
        "브랜치를 main tip으로 되돌린 뒤 새 PR이 열리는지 봅니다.\n"
        "  8. GET /rate_limit로 한도 헤더만 관찰합니다(한도를 건드리지 않음).\n"
        "필요: --client-id(OAuth App), --repo, SPIKE_DIR, ops-token. 선택: learner-token, "
        "--s8-max-wait, --s8-probe-refresh(refresh grant를 client_id만으로 한 번 보내 상태와 "
        "오류 코드만 기록)."
    )


def _device_flow(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult) -> str:
    """Item (a): the OAuth App device flow with the scope public_repo. Returns the token."""
    if not cfg.client_id:
        raise _Stop("the OAuth App client id is not set (--client-id or SPIKE_CLIENT_ID)")
    web = ctx.web_client()
    response = web.request(
        "POST", "/login/device/code", form={"client_id": cfg.client_id, "scope": OAUTH_SCOPE}
    )
    body = _obj(response)
    device_code, user_code, uri = (
        _text(body, "device_code"),
        _text(body, "user_code"),
        _text(body, "verification_uri"),
    )
    result.add_response(
        "Request a device code (client_id and scope=public_repo only)",
        response,
        method="POST",
        observed={
            "error": body.get("error"),
            "verification_uri": uri,
            "expires_in": body.get("expires_in"),
            "interval": body.get("interval"),
            "has_device_code": device_code is not None,
        },
        expected={"status": 200, "has_device_code": True},
        ok=response.status == 200 and device_code is not None and uri is not None,
    )
    if device_code is None or uri is None or user_code is None:
        raise _Stop("no device code (Enable Device Flow of the OAuth App? client id?)")
    ctx.info(f"S8: open {uri} in the LEARNER browser and enter the code {user_code}")
    expires = body.get("expires_in")
    lifetime = expires if isinstance(expires, int) and expires > 0 else DEFAULT_DEVICE_LIFETIME
    max_wait = cfg.options.get("s8_max_wait")
    if max_wait:
        lifetime = min(lifetime, float(max_wait))
    interval_value = body.get("interval")
    interval = interval_value if isinstance(interval_value, int) and interval_value > 0 else 5
    deadline = ctx.now() + lifetime
    polls, outcome, last = 0, "timeout", None
    while ctx.now() < deadline and polls < MAX_POLLS:
        ctx.sleep(interval)
        last = web.request(
            "POST",
            "/login/oauth/access_token",
            form={
                "client_id": cfg.client_id,
                "device_code": device_code,
                "grant_type": DEVICE_GRANT,
            },
        )
        polls += 1
        reply = _obj(last)
        error = reply.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            advised = reply.get("interval")
            interval = advised if isinstance(advised, int) and advised > interval else interval + 5
        elif error:
            outcome = str(error)
            break
        elif _text(reply, "access_token"):
            outcome = "approved"
            break
        else:
            outcome = "unexpected_response"
            break
    reply = _obj(last) if last is not None else {}
    token = _text(reply, "access_token") if outcome == "approved" else None
    scope = reply.get("scope")
    scope_set = {s for s in str(scope or "").replace(" ", ",").split(",") if s}
    observed = {
        "polls": polls,
        "outcome": outcome,
        "scope": scope,
        "scope_is_only_public_repo": scope_set == {OAUTH_SCOPE},
        "token_type": reply.get("token_type"),
        "has_refresh_token": "refresh_token" in reply,
        "expires_in": reply.get("expires_in"),
        "access_token_masked": mask_token(token) if token else None,
    }
    if last is None:
        result.add_step(
            "Poll for the token until the code is approved",
            method="POST",
            url=f"{cfg.web_base}/login/oauth/access_token",
            observed=observed,
            ok=False,
        )
    else:
        result.add_response(
            "Poll for the token until the code is approved",
            last,
            method="POST",
            observed=observed,
            expected={"outcome": "approved", "scope": OAUTH_SCOPE, "has_refresh_token": False},
            ok=token is not None and scope_set == {OAUTH_SCOPE},
        )
    if token is None:
        raise _Stop(f"the code was not approved (outcome: {outcome})")
    register_secret(token)
    if cfg.spike_dir is None:
        raise _Stop("SPIKE_DIR is not set")
    store = cfg.spike_dir / LEARNER_STORE
    _write_private_file(store, token + "\n")
    mode = stat.S_IMODE(store.stat().st_mode)
    result.add_step(
        "Keep the token in SPIKE_DIR/learner_token (0600)",
        method="LOCAL",
        url=LEARNER_STORE,
        observed={"mode": f"{mode:04o}"},
        expected={"mode": "0600"},
        ok=mode == 0o600,
    )
    return token


REFRESH_PROBE_VALUE = "spike-refresh-probe-not-a-token"
ERROR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _probe_refresh(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult) -> None:
    """Send ``grant_type=refresh_token`` once with ``client_id`` only (no client secret).

    The refresh value is a fixed placeholder, never a real token, so nothing can rotate or leak.
    The answer says whether GitHub takes the grant without a secret: ``bad_refresh_token`` means
    the grant itself was accepted, ``incorrect_client_credentials`` means a secret is needed.
    Only the HTTP status and the error code are recorded, never a body.
    """
    if not cfg.client_id:
        raise _Stop("the OAuth App client id is not set (--client-id or SPIKE_CLIENT_ID)")
    response = ctx.web_client().request(
        "POST",
        "/login/oauth/access_token",
        form={
            "client_id": cfg.client_id,
            "grant_type": "refresh_token",
            "refresh_token": REFRESH_PROBE_VALUE,
        },
    )
    body = _obj(response)
    error = body.get("error")
    code = error if isinstance(error, str) and ERROR_CODE_RE.match(error) else None
    result.add_response(
        "Send the refresh grant once with client_id only (placeholder value, no secret)",
        response,
        method="POST",
        observed={"error_code": code, "has_access_token": "access_token" in body},
        expected={"status": "200 with an error code that names the refresh value"},
        ok=None,
    )


def _s8(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult) -> None:
    given = _secret_or_none(ctx, LEARNER_SECRET)
    if given:
        result.add_step(
            "Device flow skipped: the owner gave a LEARNER token",
            method="LOCAL",
            url="learner-token",
            observed={"token_masked": mask_token(given)},
            ok=None,
        )
        token = given
    else:
        token = _device_flow(cfg, ctx, result)
    if cfg.options.get("s8_probe_refresh"):
        _probe_refresh(cfg, ctx, result)
    a = _open_actors(cfg, ctx, result, learner=token)
    # (b) fork, wait, second POST
    _ensure_fork(a, record_second_post=True)
    # (c) branch and commits
    _fresh_branch(a, a.branch)
    base_tip = _tip(a, a.fork, a.branch)
    first = _push(a, a.branch, _synthetic(a.learner_id, "s8-1"), "first commit")
    if base_tip is not None:
        sibling, _ = _make_commit(a, base_tip, _synthetic(a.learner_id, "s8-sibling"), "sibling")
        refused = _move_ref(a, a.branch, sibling)
        a.step(
            "Update the ref to a commit that is not a fast-forward (force=false)",
            refused,
            "PATCH",
            ok=refused.status in (409, 422),
            observed={
                "message": refused.message(),
                "tip_unchanged": _tip(a, a.fork, a.branch) == first,
            },
            expected={"status": "422 (or 409)"},
        )
    # (d) open the PR, then update it with one more commit
    opened = _open_pr(a, a.branch, f"Spike S8 of {a.learner_login}")
    number = _obj(opened).get("number")
    a.step(
        "Open a pull request towards main as LEARNER",
        opened,
        "POST",
        ok=opened.status == 201 and isinstance(number, int),
        observed={"number": number, "state": _obj(opened).get("state")},
        expected={"status": 201},
    )
    if opened.status != 201 or not isinstance(number, int):
        raise _Stop("the pull request was not opened")
    second = _push(a, a.branch, _synthetic(a.learner_id, "s8-2"), "second commit")
    head, state, _ = _pr_head(a, number)
    first_read_is_new = head == second
    polls = 0
    # Real GitHub showed the old head for a short while after the ref moved (spike S8 and K1).
    while head != second and polls < PR_HEAD_TRIES:
        a.ctx.sleep(PR_HEAD_WAIT_S)
        polls += 1
        head, state, _ = _pr_head(a, number)
    updated = a.ops_call("GET", f"/repos/{a.repo}/pulls/{number}")
    a.step(
        "The open pull request follows the new commit",
        updated,
        "GET",
        ok=head == second and state == "open",
        observed={
            "head_is_new_commit": head == second,
            "first_read_is_new_commit": first_read_is_new,
            "waited_s": polls * PR_HEAD_WAIT_S,
            "state": state,
        },
        expected={"head_is_new_commit": True, "state": "open"},
    )
    # (e) the merge by OPS
    merged = _merge(a, number, second)
    _, state, was_merged = _pr_head(a, number)
    a.step(
        "OPS merges with merge_method=merge and the head sha pinned",
        merged,
        "PUT",
        ok=merged.status == 200 and state == "closed" and was_merged,
        observed={"merged": _obj(merged).get("merged"), "pr_state": state, "pr_merged": was_merged},
        expected={"status": 200, "pr_state": "closed", "pr_merged": True},
    )
    if merged.status != 200:
        raise _Stop("the merge was refused")
    # (f) a new pull request from the same branch (VA-C35)
    _push(a, a.branch, _synthetic(a.learner_id, "s8-3"), "commit after the merge")
    again = _open_pr(a, a.branch, f"Spike S8 again of {a.learner_login}")
    again_number = _obj(again).get("number")
    a.step(
        "Open a new pull request from the same branch after the merge (VA-C35)",
        again,
        "POST",
        ok=None,
        observed={"message": again.message(), "number": again_number},
        expected="observation: 201, or a refusal that the recovery below must repair",
    )
    if again.status == 201 and isinstance(again_number, int):
        _close_pr(a, again_number)
    upstream = a.learner_call(
        "POST", f"/repos/{a.fork}/merge-upstream", json_body={"branch": a.branch}
    )
    a.step(
        "POST merge-upstream for the learner branch",
        upstream,
        "POST",
        ok=None,
        observed={
            "merge_type": _obj(upstream).get("merge_type"),
            "message": upstream.message() or _obj(upstream).get("message"),
        },
        expected="observation only (ASSUMPTION(S8-e))",
    )
    main = _tip(a, a.repo, "main", learner=False)
    if main is None:
        raise _Stop("main has no tip")
    moved = _move_ref(a, a.branch, main)
    way = "fast-forward"
    if moved.status not in (200,):
        moved = _move_ref(a, a.branch, main, force=True)  # the only forced update, on the fork
        way = "force (the branch had commits that main lacks)"
    a.step(
        "Recreate the learner branch at the tip of main",
        moved,
        "PATCH",
        ok=moved.status == 200,
        observed={"way": way},
        expected={"status": 200},
    )
    _push(a, a.branch, _synthetic(a.learner_id, "s8-4"), "commit after the reset")
    fresh = _open_pr(a, a.branch, f"Spike S8 after the reset of {a.learner_login}")
    fresh_number = _obj(fresh).get("number")
    a.step(
        "Open a pull request from the recreated branch",
        fresh,
        "POST",
        ok=fresh.status == 201,
        observed={"number": fresh_number, "message": fresh.message()},
        expected={"status": 201},
    )
    if fresh.status == 201 and isinstance(fresh_number, int):
        _close_pr(a, fresh_number)
    _observe_rate_limit(a)
    result.notes = (
        "S8 한 번에 끝까지 확인한 항목입니다. 계약 18.2의 S8 (가)-(라)에 해당합니다. "
        "토큰은 learner_token(0600)에만 있고 증거에는 접두사 4글자와 길이만 있습니다. "
        "public_repo로 부족하면 scope 단계와 fork 단계의 상태 코드로 드러납니다."
    )
    result.finish()


def run_s8(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    return _run_item("S8", cfg, ctx, _s8)


# --------------------------------------------------------------------------------------------
# K2
# --------------------------------------------------------------------------------------------


def describe_k2() -> str:
    return (
        "K2. 공개 저장소 ruleset: main의 force-push와 삭제를 막고 병합은 통과하는지.\n"
        "  1. OPS가 GET .../rulesets로 목록을 읽고, 없으면 POST로 main용 ruleset"
        "(deletion, non_fast_forward, 우회 목록 없음)을 만듭니다.\n"
        "  2. OPS가 main을 이전 commit으로 force 갱신하려 합니다. 거절되어야 하고 main은 "
        "그대로여야 "
        "합니다.\n"
        "  3. OPS가 main 삭제(DELETE ref)를 시도합니다. 거절되어야 합니다.\n"
        "  4. LEARNER의 PR을 OPS가 sha 고정으로 병합합니다. ruleset이 있어도 통과해야 합니다.\n"
        "  GITHUB_TOKEN의 병합은 ruleset이 켜진 채로 K1이 시험합니다(all의 순서가 그렇습니다).\n"
        "필요: --repo, SPIKE_DIR, ops-token, S8이 만든 learner_token(또는 learner-token), fork."
    )


def _k2(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult) -> None:
    a = _open_actors(cfg, ctx, result)
    listing = a.ops_call("GET", f"/repos/{a.repo}/rulesets")
    existing = (
        [r for r in listing.body if isinstance(r, dict)] if isinstance(listing.body, list) else []
    )
    already = any(r.get("name") == RULESET_NAME for r in existing)
    a.step(
        "GET rulesets of the repository",
        listing,
        "GET",
        ok=listing.status == 200,
        observed={"count": len(existing), "spike_ruleset_exists": already},
        expected={"status": 200},
    )
    if not already:
        made = a.ops_call(
            "POST",
            f"/repos/{a.repo}/rulesets",
            json_body={
                "name": RULESET_NAME,
                "target": "branch",
                "enforcement": "active",
                "bypass_actors": [],
                "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}],
            },
        )
        a.step(
            "POST a ruleset (deletion and non_fast_forward on the default branch)",
            made,
            "POST",
            ok=made.status == 201,
            observed={"id": _obj(made).get("id"), "message": made.message()},
            expected={"status": 201},
        )
        a.need(made, (201,), "POST ruleset (a Free plan public repository must allow it)")
    main = _tip(a, a.repo, "main", learner=False)
    if main is None:
        raise _Stop("main has no tip")
    commit = a.ops_call("GET", f"/repos/{a.repo}/git/commits/{main}")
    parents = _obj(commit).get("parents")
    older = parents[0].get("sha") if isinstance(parents, list) and parents else None
    if isinstance(older, str):
        forced = _move_ref(a, "main", older, force=True, learner=False)
        a.step(
            "Force-push main to the previous commit as OPS",
            forced,
            "PATCH",
            ok=forced.status >= 400 and _tip(a, a.repo, "main", learner=False) == main,
            observed={
                "message": forced.message(),
                "main_unchanged": _tip(a, a.repo, "main", learner=False) == main,
            },
            expected={"status": "403 or 422", "main_unchanged": True},
        )
    else:
        a.step("Force-push skipped: main has no parent commit", commit, "GET", ok=None)
    deleted = a.ops_call("DELETE", f"/repos/{a.repo}/git/refs/heads/main")
    a.step(
        "Delete main as OPS",
        deleted,
        "DELETE",
        ok=deleted.status >= 400 and _tip(a, a.repo, "main", learner=False) is not None,
        observed={"message": deleted.message()},
        expected={"status": "403 or 422", "main_exists": True},
    )
    _ensure_fork(a)
    _fresh_branch(a, "spike-k2")
    _push(a, "spike-k2", _synthetic(a.learner_id, "k2"), "k2 commit")
    opened = _open_pr(a, "spike-k2", f"Spike K2 of {a.learner_login}")
    number = _obj(opened).get("number")
    a.step(
        "Open a pull request for the merge test",
        opened,
        "POST",
        ok=opened.status == 201 and isinstance(number, int),
        observed={"number": number},
        expected={"status": 201},
    )
    if opened.status != 201 or not isinstance(number, int):
        raise _Stop("the pull request was not opened")
    head, _, _ = _pr_head(a, number)
    merged = _merge(a, number, head or "")
    a.step(
        "Merge as OPS while the ruleset is active",
        merged,
        "PUT",
        ok=merged.status == 200,
        observed={"merged": _obj(merged).get("merged"), "message": merged.message()},
        expected={"status": 200},
    )
    _observe_rate_limit(a)
    result.notes = (
        "ruleset은 시험이 끝날 때까지 켜 둡니다(저장소를 지우면 함께 사라집니다). "
        "GITHUB_TOKEN이 우회 목록 없이 병합하는지는 K1의 workflow 단계가 같은 ruleset 아래에서 "
        "보여 줍니다."
    )
    result.finish()


def run_k2(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    return _run_item("K2", cfg, ctx, _k2)


# --------------------------------------------------------------------------------------------
# K1
# --------------------------------------------------------------------------------------------


def describe_k1() -> str:
    return (
        "K1. 병합 sha 고정과 검증기 workflow(GITHUB_TOKEN).\n"
        "  1. OPS가 Contents API로 init-records-repo의 파일(workflow, tools/validate.pyz, "
        "course.json, roster.yml 등)을 올립니다. 이미 있는 파일은 workflow와 validate.pyz만 "
        "갱신하고, roster.yml에는 LEARNER를 active로 더합니다. workflow 파일을 올릴 권한이 "
        "있는지 응답으로 봅니다.\n"
        "  2. LEARNER가 PR을 열고 commit을 더 올린 뒤, OPS가 옛 head sha로 병합하면 409여야 "
        "합니다. 새 sha로 병합하면 200이고 PR이 닫혀야 합니다.\n"
        "  3. LEARNER가 합성 기록(동의 profile과 review 줄)으로 PR을 열고, 학습자 폴더 밖을 "
        "바꾸는 PR도 하나 엽니다.\n"
        "  4. OPS가 workflow_dispatch로 검증기를 한 번 실행하고, 실행이 끝날 때까지 기다립니다"
        "(--k1-max-wait).\n"
        "  5. 올바른 PR은 GITHUB_TOKEN으로 병합되고, 잘못된 PR은 rejected 라벨과 E_ 코멘트를 "
        "받는지 봅니다. workflow 권한 설정을 읽고, 트리거가 schedule과 workflow_dispatch뿐인지 "
        "(pull_request_target 아님) 봅니다.\n"
        "필요: --repo, SPIKE_DIR, ops-token, learner_token, fork, sunreeview 패키지(검증기 빌드)."
    )


def _skeleton(ctx: RunContext, repo: str) -> dict[str, bytes]:
    """The files of ``sunreeview ops init-records-repo`` (real files, built in SPIKE_DIR)."""
    try:
        from sunreeview.validator.init_repo import init_records_repo
    except ImportError as exc:
        raise _Stop("the sunreeview package cannot be imported (run with uv run)") from exc
    folder = ctx.work_dir("skeleton") / "records"
    init_records_repo(folder, records_repo=repo, title="sunReeview spike")
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _put_file(a: _Actors, path: str, data: bytes, message: str) -> tuple[int, str]:
    """Create or update one file on main of the operator repository. Returns (status, how)."""
    current = a.ops_call("GET", f"/repos/{a.repo}/contents/{path}", params={"ref": "main"})
    body: dict[str, Any] = {
        "message": message,
        "content": base64.b64encode(data).decode("ascii"),
        "branch": "main",
    }
    if current.status == 200:
        existing = _obj(current)
        same = False
        if existing.get("encoding") == "base64" and isinstance(existing.get("content"), str):
            same = base64.b64decode(existing["content"]) == data
        if same:
            return 200, "unchanged"
        body["sha"] = existing.get("sha")
    response = a.ops_call("PUT", f"/repos/{a.repo}/contents/{path}", json_body=body)
    return response.status, ("updated" if current.status == 200 else "created")


def _install_validator(a: _Actors, files: Mapping[str, bytes]) -> None:
    statuses: dict[str, str] = {}
    failed = False
    roster_path = "roster.yml"
    for path, data in files.items():
        current = a.ops_call("GET", f"/repos/{a.repo}/contents/{path}", params={"ref": "main"})
        always = path in (WORKFLOW_PATH, PYZ_PATH)
        if current.status == 200 and not always:
            statuses[path] = "kept"
            continue
        status, how = _put_file(a, path, data, f"spike: upload {path}")
        statuses[path] = f"{status} {how}"
        failed = failed or status not in (200, 201)
    from sunreeview.store import contentrepo as cr

    roster_raw = a.ops_call(
        "GET", f"/repos/{a.repo}/contents/{roster_path}", params={"ref": "main"}
    )
    raw = _obj(roster_raw).get("content")
    text = base64.b64decode(raw).decode("utf-8") if isinstance(raw, str) else ""
    roster = cr.Roster.loads(text)
    if roster.status(a.learner_id) != "active":
        today = datetime.fromtimestamp(a.ctx.now(), UTC).date()
        updated = roster.with_status(a.learner_id, "active", on=today, enrolled=today).dumps()
        status, how = _put_file(a, roster_path, updated.encode(), "spike: enroll the learner")
        statuses[roster_path] = f"{status} {how}"
        failed = failed or status not in (200, 201)
    else:
        statuses.setdefault(roster_path, "kept")
    a.result.add_step(
        "OPS uploads the validator files with the Contents API (needs the workflow scope)",
        method="PUT",
        url=f"{a.cfg.api_base}/repos/{a.repo}/contents/...",
        observed={"files": statuses},
        expected={"every status": "200 or 201"},
        ok=not failed,
    )
    if failed:
        raise _Stop("the validator files could not be uploaded (OPS token needs repo and workflow)")


def _synthetic_submission(
    learner_id: int, login: str, now_s: float, min_consent: str
) -> dict[str, bytes]:
    """A valid consent profile and one review line (synthetic ids), as the app would write."""
    from sunreeview import events as ev
    from sunreeview.store import profile as pf

    ts_ms = int((now_s - 60) * 1000)
    moment = datetime.fromtimestamp(ts_ms / 1000, UTC)
    day = moment.strftime("%Y-%m-%d")
    due = datetime.fromtimestamp(ts_ms / 1000 + 86400, UTC).strftime("%Y-%m-%d")
    deck, note = "m5xk2r7tq3ab", "e4ajq7ngxz5k2mrw"
    after = ev.After(ty=2, qu=2, due=due, ivl=1, fac=0, left=0, s=2.0, d=3.0)
    line = ev.Rev(
        seq=1,
        ts=ts_ms,
        card=f"{note}-t9f3a1c07",
        rating=3,
        rk=1,
        ms=1000,
        ivl=1,
        lastivl=0,
        fac=0,
        sched="fsrs6",
        fq="review",
        did=deck,
        day=day,
        off=0,
        cv="a1b2c3d4e5f6",
        after=after,
    )
    device = "d-aaaaaaaaaaaa"
    at = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    profile = pf.grant_consent(learner_id, login, at, version=min_consent)
    prefix = f"learners/{learner_id}"
    return {
        f"{prefix}/profile.json": profile.to_bytes(),
        f"{prefix}/events/{device}/{moment.strftime('%Y-%m')}.jsonl": ev.serialize_line(
            line, device_id=device
        ),
    }


def _trigger_names(workflow_text: str) -> list[str]:
    """The keys directly below ``on:`` of a workflow file (comments are ignored)."""
    names: list[str] = []
    inside = False
    for raw in workflow_text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if re.match(r"^on\s*:", line):
            inside = True
            continue
        if inside and not line.startswith(" "):
            break
        match = re.match(r"^ {2}([A-Za-z_]+)\s*:", line)
        if inside and match:
            names.append(match.group(1))
    return names


def _k1(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult) -> None:
    a = _open_actors(cfg, ctx, result)
    _ensure_fork(a)
    files = _skeleton(ctx, a.repo)
    _install_validator(a, files)
    # (e) the merge with a pinned sha
    _fresh_branch(a, "spike-k1a")
    _push(a, "spike-k1a", _synthetic(a.learner_id, "k1-1"), "k1 first commit")
    opened = _open_pr(a, "spike-k1a", f"Spike K1 pin of {a.learner_login}")
    number = _obj(opened).get("number")
    a.step(
        "Open a pull request for the sha pin test",
        opened,
        "POST",
        ok=opened.status == 201 and isinstance(number, int),
        observed={"number": number},
        expected={"status": 201},
    )
    if opened.status != 201 or not isinstance(number, int):
        raise _Stop("the pull request was not opened")
    old_head, _, _ = _pr_head(a, number)
    new_head = _push(a, "spike-k1a", _synthetic(a.learner_id, "k1-2"), "k1 second commit")
    stale = _merge(a, number, old_head or "")
    _, state, merged_flag = _pr_head(a, number)
    a.step(
        "Merge with the old head sha after the head moved (must be refused)",
        stale,
        "PUT",
        ok=stale.status == 409 and state == "open" and not merged_flag,
        observed={"message": stale.message(), "pr_state": state},
        expected={"status": 409, "pr_state": "open"},
    )
    good = _merge(a, number, new_head)
    elapsed = round(good.elapsed_s, 3)
    _, state, merged_flag = _pr_head(a, number)
    a.step(
        "Merge with the current head sha and merge_method=merge",
        good,
        "PUT",
        ok=good.status == 200 and state == "closed" and merged_flag,
        observed={"pr_state": state, "pr_merged": merged_flag, "answered_in_s": elapsed},
        expected={"status": 200, "pr_state": "closed", "pr_merged": True},
    )
    a.step(
        "Is merge-async needed? (the synchronous merge answered above)",
        good,
        "PUT",
        ok=None,
        observed={"answered_in_s": elapsed, "synchronous_answer": good.status == 200},
        expected="observation: the synchronous API is enough when it answers fast",
    )
    # (g) the validator workflow
    _fresh_branch(a, "spike-k1b")
    course = json.loads(files["course.json"].decode("utf-8"))
    submission = _synthetic_submission(
        a.learner_id, a.learner_login, ctx.now(), str(course["min_consent"])
    )
    _push(a, "spike-k1b", submission, "k1 synthetic records")
    pr = _open_pr(a, "spike-k1b", f"Spike K1 validator of {a.learner_login}")
    pr_number = _obj(pr).get("number")
    a.step(
        "Open the pull request with synthetic records for the validator",
        pr,
        "POST",
        ok=pr.status == 201 and isinstance(pr_number, int),
        observed={"number": pr_number, "message": pr.message()},
        expected={"status": 201},
    )
    if pr.status != 201 or not isinstance(pr_number, int):
        raise _Stop("the validator pull request was not opened")
    # A second pull request that must be rejected: it shows label and comment writes.
    _fresh_branch(a, "spike-k1c")
    _push(a, "spike-k1c", {"spike-outside-learner-folder.txt": b"synthetic\n"}, "k1 bad path")
    bad = _open_pr(a, "spike-k1c", f"Spike K1 rejected of {a.learner_login}")
    bad_number = _obj(bad).get("number")
    a.step(
        "Open a pull request that changes a file outside the learner folder",
        bad,
        "POST",
        ok=bad.status == 201 and isinstance(bad_number, int),
        observed={"number": bad_number, "message": bad.message()},
        expected={"status": 201},
    )
    if bad.status != 201 or not isinstance(bad_number, int):
        raise _Stop("the second validator pull request was not opened")
    runs_path = f"/repos/{a.repo}/actions/runs"
    before_list = _obj(a.ops_call("GET", runs_path, params={"event": "workflow_dispatch"}))
    known = {r.get("id") for r in before_list.get("workflow_runs", []) if isinstance(r, dict)}
    dispatched = a.ops_call(
        "POST",
        f"/repos/{a.repo}/actions/workflows/{WORKFLOW_FILE}/dispatches",
        json_body={"ref": "main"},
    )
    started = ctx.now()
    a.step(
        "POST workflow_dispatch of the validator workflow as OPS",
        dispatched,
        "POST",
        ok=dispatched.status == 204,
        observed={"message": dispatched.message()},
        expected={"status": 204},
    )
    a.need(dispatched, (204,), "workflow_dispatch")
    run = _await_run(
        a, runs_path, known, started, float(cfg.options.get("k1_max_wait") or RUN_WAIT_S)
    )
    a.step(
        "The dispatched run finishes",
        run[0],
        "GET",
        ok=run[1].get("status") == "completed" and run[1].get("conclusion") == "success",
        observed={
            "status": run[1].get("status"),
            "conclusion": run[1].get("conclusion"),
            "waited_s": round(ctx.now() - started, 1),
            "created_to_started_s": _delta(run[1].get("created_at"), run[1].get("run_started_at")),
            "created_to_updated_s": _delta(run[1].get("created_at"), run[1].get("updated_at")),
        },
        expected={"status": "completed", "conclusion": "success"},
    )
    detail = _obj(a.ops_call("GET", f"/repos/{a.repo}/pulls/{pr_number}"))
    merged_by_workflow = detail.get("merged") is True
    a.step(
        "The valid pull request was merged by GITHUB_TOKEN",
        run[0],
        "GET",
        ok=merged_by_workflow,
        observed={"pr_state": detail.get("state"), "pr_merged": merged_by_workflow},
        expected={"pr_merged": True},
    )
    shown = _obj(a.ops_call("GET", f"/repos/{a.repo}/pulls/{bad_number}"))
    labels = [x.get("name") for x in shown.get("labels", []) if isinstance(x, dict)]
    comments = a.ops_call("GET", f"/repos/{a.repo}/issues/{bad_number}/comments")
    bodies = [
        c for c in (comments.body if isinstance(comments.body, list) else []) if isinstance(c, dict)
    ]
    codes = sorted(
        {m for c in bodies for m in re.findall(r"\bE_[A-Z0-9_]+\b", str(c.get("body", "")))}
    )
    a.step(
        "The invalid pull request got the label rejected and a comment with an E_ code",
        comments,
        "GET",
        ok="rejected" in labels and bool(codes) and shown.get("merged") is not True,
        observed={"labels": labels, "comment_count": len(bodies), "reject_codes": codes},
        expected={"labels": "rejected", "reject_codes": "E_PATH"},
    )
    _close_pr(a, bad_number)
    perms = a.ops_call("GET", f"/repos/{a.repo}/actions/permissions/workflow")
    a.step(
        "Repository setting of the default GITHUB_TOKEN permissions",
        perms,
        "GET",
        ok=None,
        observed={
            "default_workflow_permissions": _obj(perms).get("default_workflow_permissions"),
            "can_approve_pull_request_reviews": _obj(perms).get("can_approve_pull_request_reviews"),
        },
        expected="observation: the workflow file asks for contents and pull-requests write itself",
    )
    triggers = _trigger_names(files[WORKFLOW_PATH].decode("utf-8"))
    result.add_step(
        "Triggers of the workflow: schedule and workflow_dispatch are enough",
        method="LOCAL",
        url=WORKFLOW_PATH,
        observed={
            "triggers": triggers,
            "uses_pull_request_target": "pull_request_target" in triggers,
        },
        expected={"triggers": "schedule, workflow_dispatch", "uses_pull_request_target": False},
        ok=set(triggers) == {"schedule", "workflow_dispatch"},
    )
    _observe_rate_limit(a)
    result.notes = (
        "K1 (가)는 옛 sha 병합이 409인지, (나)는 workflow의 GITHUB_TOKEN 병합이 되는지, (다)는 "
        "동기 병합이 충분한지입니다. 병합이 안 되면 라벨과 코멘트의 E_ 코드를 보고 운영자 토큰이 "
        "필요한지 판단합니다."
    )
    result.finish()


def _delta(start: object, end: object) -> float | None:
    a, b = _iso_epoch(start), _iso_epoch(end)
    return None if a is None or b is None else round(b - a, 1)


def _await_run(
    a: _Actors, path: str, known: set[Any], started: float, max_wait: float
) -> tuple[HttpResponse, dict[str, Any]]:
    """Poll the dispatch runs until a new one is completed. Returns the answer and the run."""
    deadline = started + max_wait
    run: dict[str, Any] = {}
    response = a.ops_call("GET", path, params={"event": "workflow_dispatch"})
    for _ in range(MAX_POLLS):
        response = a.ops_call("GET", path, params={"event": "workflow_dispatch"})
        listed = _obj(response).get("workflow_runs")
        fresh = (
            [r for r in listed if isinstance(r, dict) and r.get("id") not in known]
            if isinstance(listed, list)
            else []
        )
        if fresh:
            run = fresh[0]
            if run.get("status") == "completed":
                return response, run
        if a.ctx.now() >= deadline:
            break
        a.ctx.sleep(RUN_POLL_S)
    return response, run


def run_k1(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    return _run_item("K1", cfg, ctx, _k1)


# --------------------------------------------------------------------------------------------
# K3
# --------------------------------------------------------------------------------------------


def describe_k3() -> str:
    return (
        "K3. schedule workflow: 트리거, 상태, 실제 실행 간격(읽기만).\n"
        "  1. OPS가 main의 workflow 파일을 읽어 트리거를 확인합니다(schedule, workflow_dispatch). "
        "pull_request_target은 없어야 합니다.\n"
        "  2. GET .../actions/workflows/<파일>의 state가 active인지 봅니다.\n"
        "  3. GET .../actions/runs?event=schedule로 실행 시각의 간격과 개수를 기록합니다. 실행이 "
        "아직 없으면 미확인으로 남기고, 10분 이상 뒤에 다시 돌립니다.\n"
        "  4. workflow_dispatch 실행의 지연도 기록합니다. 7일 관찰과 60일 비활성화는 소유자가 "
        "합니다(요청 한도를 건드리지 않습니다).\n"
        "필요: --repo, SPIKE_DIR, ops-token. K1을 먼저 돌려야 workflow가 올라가 있습니다."
    )


def _k3(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult) -> None:
    a = _open_actors(cfg, ctx, result, learner=None)
    raw = a.ops_call(
        "GET",
        f"/repos/{a.repo}/contents/{WORKFLOW_PATH}",
        params={"ref": "main"},
        headers={"Accept": "application/vnd.github.raw"},
    )
    text = raw.body.decode("utf-8", errors="replace") if isinstance(raw.body, bytes) else ""
    triggers = _trigger_names(text)
    a.step(
        "Read the workflow file from main and list its triggers",
        raw,
        "GET",
        ok=raw.status == 200
        and {"schedule", "workflow_dispatch"} <= set(triggers)
        and "pull_request_target" not in triggers,
        observed={"triggers": triggers},
        expected={"triggers": "schedule and workflow_dispatch, never pull_request_target"},
    )
    state = a.ops_call("GET", f"/repos/{a.repo}/actions/workflows/{WORKFLOW_FILE}")
    a.step(
        "The workflow is active",
        state,
        "GET",
        ok=state.status == 200 and _obj(state).get("state") == "active",
        observed={"state": _obj(state).get("state")},
        expected={"state": "active"},
    )
    scheduled = a.ops_call(
        "GET", f"/repos/{a.repo}/actions/runs", params={"event": "schedule", "per_page": "100"}
    )
    runs = [r for r in _obj(scheduled).get("workflow_runs", []) if isinstance(r, dict)]
    stamps = sorted(t for t in (_iso_epoch(r.get("created_at")) for r in runs) if t is not None)
    gaps = [round(b - a_, 1) for a_, b in zip(stamps, stamps[1:], strict=False)]
    a.step(
        "Observed schedule runs (cron every 10 minutes)",
        scheduled,
        "GET",
        ok=None,
        observed={
            "runs": len(runs),
            "gap_min_s": min(gaps) if gaps else None,
            "gap_max_s": max(gaps) if gaps else None,
            "gaps_s_first_20": gaps[:20],
        },
        expected="observation: gaps near 600 s; delays and gaps are allowed",
    )
    dispatched = a.ops_call(
        "GET",
        f"/repos/{a.repo}/actions/runs",
        params={"event": "workflow_dispatch", "per_page": "20"},
    )
    drs = [r for r in _obj(dispatched).get("workflow_runs", []) if isinstance(r, dict)]
    a.step(
        "Observed workflow_dispatch runs (queue delay)",
        dispatched,
        "GET",
        ok=None,
        observed={
            "runs": len(drs),
            "created_to_started_s": [
                _delta(r.get("created_at"), r.get("run_started_at")) for r in drs[:10]
            ],
        },
    )
    _observe_rate_limit(a)
    result.notes = (
        "7일 관찰과 60일 비활성화 규칙은 소유자가 합니다. schedule 실행이 아직 없으면 판정은 "
        "미확인으로 남습니다. pull_request_target 허용 정책(VA-C33)은 이 도구가 보지 않습니다."
    )
    if not runs:
        result.verdict_suggestion = UNCONFIRMED
    else:
        result.finish()


def run_k3(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    return _run_item("K3", cfg, ctx, _k3)


# --------------------------------------------------------------------------------------------
# setup-check (read requests only)
# --------------------------------------------------------------------------------------------

_OAUTH_APP_ID_RE = re.compile(r"^(?:Ov23[A-Za-z0-9]{12,}|[0-9a-f]{20})$")


def describe_setup_check() -> str:
    return (
        "setup-check. 준비가 됐는지 읽기 요청만으로 점검하고 빠진 것을 알려 줍니다.\n"
        "  - OAuth App client id가 설정됐고 OAuth App 모양인지(GitHub App의 Iv1.로 시작하는 값이면 "
        "알려 줍니다).\n"
        "  - OPS 토큰이 있고 계정이 저장소 소유자인지, 저장소가 공개인지.\n"
        "  - main에 workflow 파일과 tools/validate.pyz가 올라가 있는지.\n"
        "  - LEARNER 토큰이 있는지(secret 또는 learner_token), 계정이 OPS와 다른지.\n"
        "  - 저장소와 fork의 이름이 sunreeview-spike 규칙에 맞고 LEARNER 쪽에 같은 이름의 "
        "다른 저장소가 없는지.\n"
        "--run을 줘도 안전 가드를 통과한 경우에만 요청합니다. dry-run은 요청을 보내지 않습니다."
    )


def run_setup_check(cfg: SpikeConfig, ctx: RunContext) -> list[str]:
    """Read-only preparation check. Returns the missing things as Korean sentences."""
    require_safe_to_run(cfg)
    missing: list[str] = []
    api = ctx.api_client()
    owner, _, name = cfg.repo.partition("/")

    if not cfg.client_id:
        missing.append(
            "OAuth App의 Client ID가 설정되지 않았습니다(--client-id 또는 SPIKE_CLIENT_ID)."
        )
    elif cfg.client_id.startswith(("Iv1.", "Iv23")):
        missing.append(
            "Client ID가 GitHub App의 것입니다. OAuth App을 등록해 그 Client ID를 쓰십시오."
        )
    elif not _OAUTH_APP_ID_RE.match(cfg.client_id):
        missing.append("Client ID의 모양이 OAuth App(Ov23...)과 다릅니다. 값을 다시 확인하십시오.")

    ops = _secret_or_none(ctx, OPS_SECRET)
    if ops is None:
        missing.append(
            "OPS 토큰 파일이 없습니다(SPIKE_OPS_TOKEN_FILE 또는 --secret-file ops-token=경로)."
        )
    else:
        me = api.request("GET", "/user", token=ops)
        login = _obj(me).get("login")
        if me.status != 200 or not isinstance(login, str):
            missing.append(
                f"OPS 토큰이 거부됐습니다(GET /user 응답 {me.status}). 다시 로그인해 내보내십시오."
            )
        else:
            if login.lower() != owner.lower():
                missing.append(f"OPS 토큰의 계정({login})이 저장소 소유자({owner})와 다릅니다.")
            scopes = _scopes(me)
            if scopes is not None and not {"repo", "workflow"} <= {
                s.strip() for s in scopes.split(",")
            }:
                missing.append(
                    "OPS 토큰에 repo와 workflow 범위가 없습니다. "
                    "gh auth login -s repo,workflow로 다시 로그인하십시오."
                )
        repo = api.request("GET", f"/repos/{cfg.repo}", token=ops)
        if repo.status != 200:
            missing.append(f"저장소 {cfg.repo}를 읽을 수 없습니다(응답 {repo.status}).")
        else:
            if _obj(repo).get("private") is not False:
                missing.append("운영자 저장소가 공개가 아닙니다. 시험 동안 공개로 바꾸십시오.")
            for path, what in ((WORKFLOW_PATH, "workflow 파일"), (PYZ_PATH, "tools/validate.pyz")):
                found = api.request(
                    "GET", f"/repos/{cfg.repo}/contents/{path}", token=ops, params={"ref": "main"}
                )
                if found.status != 200:
                    missing.append(
                        f"main에 {what}({path})이 없습니다. init-records-repo의 폴더를 올리십시오."
                    )

    learner = _secret_or_none(ctx, LEARNER_SECRET) or _stored_learner_token(cfg, ctx)
    if learner is None:
        missing.append("LEARNER 토큰이 아직 없습니다. S8이 device flow로 만듭니다.")
    else:
        me = api.request("GET", "/user", token=learner)
        login = _obj(me).get("login")
        if me.status != 200 or not isinstance(login, str):
            missing.append(
                f"LEARNER 토큰이 거부됐습니다(응답 {me.status}). S8을 다시 돌려 새로 받으십시오."
            )
        else:
            if login.lower() == owner.lower():
                missing.append("LEARNER 토큰의 계정이 OPS와 같습니다. 개인 계정으로 승인하십시오.")
            found = api.request("GET", f"/repos/{login}/{name}", token=learner)
            data = _obj(found)
            if found.status == 200 and data.get("fork") is not True:
                missing.append(f"LEARNER 계정에 {login}/{name}이 이미 있고 fork가 아닙니다.")
    if not REPO_PATTERN.fullmatch(cfg.repo):
        missing.append("저장소 이름이 OWNER/sunreeview-spike... 규칙에 맞지 않습니다.")
    return missing


def run_setup_check_text(cfg: SpikeConfig, ctx: RunContext) -> tuple[int, str]:
    """Run the check and return (exit code, Korean report)."""
    missing = run_setup_check(cfg, ctx)
    if not missing:
        return 0, "준비가 모두 되어 있습니다. 읽기 요청으로 확인한 범위입니다."
    lines = ["빠진 것이 있습니다.", *[f"  - {m}" for m in missing]]
    return 1, "\n".join(lines)
