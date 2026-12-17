"""Profile R spike items S1, S2 and K12 (git push and archive download with installation tokens).

* S1: single branch HTTPS push with an installation token. The default path is the system ``git``
  command (the token reaches git only through the environment, see
  :func:`core.with_installation_token_env`). An optional second path uses dulwich when it can be
  imported (``uv run --with 'dulwich~=1.2' python -m scripts.spike_github s1 ...``); without it
  the evidence records that the path was skipped.
* S2: ``GET /repos/<repo>/tarball/<ref>`` with an installation token (302, then 200), archive
  listing with :mod:`tarfile` (nothing is extracted), no ``.git`` member, negative controls.
* K12: S2 repeated for synthetic decks of growing size (note count, optional random media), with
  time and bytes per run and an estimate of the peak memory of a streamed download.

Only standard library modules are used here. Every HTTP request goes through
``ctx.api_client()`` and every git call goes through :func:`core.run_git`.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import importlib
import json
import os
import random
import re
import statistics
import tarfile
import threading
import time
import tracemalloc
import urllib.parse
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from . import core

__all__ = [
    "ArchiveInfo",
    "DeckStats",
    "add_arguments",
    "describe_k12",
    "describe_s1",
    "describe_s2",
    "generate_deck",
    "inspect_archive",
    "run_k12",
    "run_s1",
    "run_s2",
]

SHA_RE = re.compile(r"[0-9a-f]{40}")
# Branches this tool may create or overwrite in the temporary repository. Never main.
SPIKE_BRANCH_RE = re.compile(r"spike-s1(?:-[a-z0-9]+)?|deck-k12-[a-z0-9]+")
S1_BRANCH = "spike-s1"
S1_USER_BRANCH = "spike-s1-user"
S1_BAD_BRANCH = "spike-s1-bad"
S1_DULWICH_BRANCH = "spike-s1-dulwich"
K12_BRANCH_PREFIX = "deck-k12-"
MAIN_BRANCH = "main"

AUTH_ERROR_RE = re.compile(
    r"\b(?:401|403)\b|authentication failed|invalid (?:username|credentials)"
    r"|could not read username|bad credentials|access denied|terminal prompts disabled"
    r"|unauthorized|no valid credentials",
    re.IGNORECASE,
)
NEGATIVE_STATUSES = (403, 404)
MAX_ARCHIVE_MEMBERS = 500_000
STREAM_CHUNK_BYTES = 65536  # chunk size of core's streaming download
MIB = 1024 * 1024
MAX_MEDIA_FILE_MB = 25

DEFAULT_BAD_AUTH_TIMEOUT = 30.0
DEFAULT_NOTE_COUNTS = (50, 500, 2000)
DEFAULT_MEDIA_MB = (5, 25)
DEFAULT_RUNS = 3
NOTE_COUNT_LIMITS = (1, 100_000)
MEDIA_MB_LIMITS = (1, 500)
RUN_LIMITS = (1, 10)

# --------------------------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------------------------


def _parse_int_list(value: object, label: str, low: int, high: int) -> list[int]:
    """Parse ``"50,500"`` (or a sequence of ints) into a list; ``""`` gives an empty list."""
    if isinstance(value, str):
        parts = [part.strip() for part in value.split(",") if part.strip()]
        try:
            numbers = [int(part) for part in parts]
        except ValueError:
            raise ValueError(f"{label} must be a comma separated list of integers") from None
    elif isinstance(value, Sequence):
        numbers = [int(part) for part in value]
    else:
        raise ValueError(f"{label} must be a comma separated list of integers")
    for number in numbers:
        if not low <= number <= high:
            raise ValueError(f"{label}: {number} is outside {low}..{high}")
    return numbers


def _list_arg(label: str, low: int, high: int):
    def convert(text: str) -> list[int]:
        try:
            return _parse_int_list(text, label, low, high)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from None

    return convert


def _positive_float(text: str) -> float:
    try:
        number = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number") from None
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def _bounded_int(low: int, high: int):
    def convert(text: str) -> int:
        try:
            number = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError("must be an integer") from None
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be within {low}..{high}")
        return number

    return convert


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Item specific options. Their names start with the item id (see the module contract)."""
    parser.add_argument(
        "--s1-bad-auth-timeout",
        type=_positive_float,
        default=DEFAULT_BAD_AUTH_TIMEOUT,
        metavar="SECONDS",
        help="S1: a push with a wrong token must end with an auth error within this time",
    )
    parser.add_argument(
        "--s1-dulwich",
        choices=("auto", "off"),
        default="auto",
        help="S1: also push with dulwich when it can be imported (default auto)",
    )
    parser.add_argument(
        "--s2-other-repo",
        default=None,
        metavar="OWNER/NAME",
        help="S2: another repository for the negative control (default: a name next to --repo)",
    )
    parser.add_argument(
        "--k12-notes",
        type=_list_arg("--k12-notes", *NOTE_COUNT_LIMITS),
        default=",".join(str(n) for n in DEFAULT_NOTE_COUNTS),
        metavar="N,N,...",
        help="K12: note counts of the synthetic decks",
    )
    parser.add_argument(
        "--k12-media-mb",
        type=_list_arg("--k12-media-mb", *MEDIA_MB_LIMITS),
        default=",".join(str(n) for n in DEFAULT_MEDIA_MB),
        metavar="MB,MB,...",
        help="K12: sizes of decks made of random media files (empty string for none)",
    )
    parser.add_argument(
        "--k12-runs",
        type=_bounded_int(*RUN_LIMITS),
        default=DEFAULT_RUNS,
        help="K12: downloads per deck size (median is reported)",
    )


def _option(cfg: core.SpikeConfig, name: str, default: Any) -> Any:
    value = cfg.options.get(name)
    return default if value is None else value


def _int_list_option(
    cfg: core.SpikeConfig, name: str, default: Sequence[int], low: int, high: int
) -> list[int]:
    try:
        return _parse_int_list(
            _option(cfg, name, list(default)), f"--{name.replace('_', '-')}", low, high
        )
    except ValueError as exc:
        raise core.ConfigError(str(exc)) from None


# --------------------------------------------------------------------------------------------
# git helpers
# --------------------------------------------------------------------------------------------

_LOCAL_IDENTITY = ("-c", "user.name=spike", "-c", "user.email=spike@example.invalid")
_PUSH_OPTIONS = ("-c", "http.postBuffer=524288000")


def _git_env(cfg: core.SpikeConfig) -> dict[str, str]:
    """Environment for git: no user or system config, no prompts, no proxy for a local fake."""
    return core.sanitized_git_env((cfg.git_base, cfg.api_base))


def _git(
    ctx: core.RunContext,
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    token: str | None = None,
    timeout: float | None = None,
) -> core.CommandResult:
    """``git <args>``; the token (if any) goes through the environment only."""
    return core.run_git(
        args,
        cwd=cwd,
        token=token,
        env=_git_env(ctx.cfg),
        timeout=timeout if timeout is not None else ctx.cfg.timeout * 4,
    )


def _git_checked(ctx: core.RunContext, args: Sequence[str], *, cwd: Path) -> core.CommandResult:
    done = _git(ctx, args, cwd=cwd)
    if not done.ok:
        raise core.SpikeError(
            f"git {args[0]} failed (exit {done.returncode}): {_tail(done.stderr)}"
        )
    return done


def _tail(text: str, lines: int = 3, width: int = 300) -> str:
    kept = [line for line in text.strip().splitlines() if line.strip()][-lines:]
    return core.redact_text(" | ".join(kept))[:width]


def _parse_ls_remote(text: str) -> dict[str, str]:
    refs: dict[str, str] = {}
    for line in text.splitlines():
        sha, _, ref = line.partition("\t")
        if SHA_RE.fullmatch(sha) and ref:
            refs[ref] = sha
    return refs


def _assert_spike_branch(branch: str) -> str:
    """The tool only ever writes to its own branches, never to main or another branch."""
    if not SPIKE_BRANCH_RE.fullmatch(branch):
        raise core.SpikeError(f"refusing to push to branch {branch!r}")
    return branch


def _init_work_repo(ctx: core.RunContext, work: Path, url: str) -> None:
    _git_checked(ctx, ["-c", "init.defaultBranch=main", "init", "-q"], cwd=work)
    _git_checked(ctx, ["remote", "add", "origin", url], cwd=work)


def _commit_all(ctx: core.RunContext, work: Path, message: str) -> str:
    _git_checked(ctx, ["add", "-A"], cwd=work)
    _git_checked(
        ctx,
        [*_LOCAL_IDENTITY, "-c", "commit.gpgsign=false", "commit", "-q", "-m", message],
        cwd=work,
    )
    return _git_checked(ctx, ["rev-parse", "HEAD"], cwd=work).stdout.strip()


def _push(
    ctx: core.RunContext,
    work: Path,
    branch: str,
    token: str,
    *,
    timeout: float | None = None,
) -> core.CommandResult:
    """Push HEAD to ``refs/heads/<branch>`` of ``origin`` (forced, spike branches only)."""
    _assert_spike_branch(branch)
    return _git(
        ctx,
        [*_PUSH_OPTIONS, "push", "origin", f"+HEAD:refs/heads/{branch}"],
        cwd=work,
        token=token,
        timeout=timeout,
    )


def _ls_remote(
    ctx: core.RunContext, url: str, token: str
) -> tuple[core.CommandResult, dict[str, str]]:
    done = _git(ctx, ["ls-remote", url], token=token)
    return done, _parse_ls_remote(done.stdout)


def _find_token_traces(work: Path, secrets: Sequence[str]) -> dict[str, Any]:
    """Look for token values in every file of the work repository (``.git`` included)."""
    needles = [s.encode() for s in secrets if s]
    needles += [base64.b64encode(f"x-access-token:{s}".encode()) for s in secrets if s]
    files_with_token: list[str] = []
    for path in sorted(work.rglob("*")):
        if not path.is_file():
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if any(needle in data for needle in needles):
            files_with_token.append(str(path.relative_to(work)))
    config = work / ".git" / "config"
    text = config.read_text(encoding="utf-8", errors="replace") if config.is_file() else ""
    return {
        "files_with_token": files_with_token,
        "config_has_userinfo_url": bool(re.search(r"://[^/@\s]*@", text)),
        "config_has_extraheader": "extraheader" in text.lower() or "authorization" in text.lower(),
    }


def _mint(
    ctx: core.RunContext,
    result: core.EvidenceResult,
    name: str,
    *,
    permissions: Mapping[str, str] | None = None,
) -> core.InstallationToken | None:
    """Mint an installation token and record the step; None (step ``ok=None``) on failure."""
    cfg = ctx.cfg
    target = f"{cfg.api_base}/app/installations/{cfg.installation_id}/access_tokens"
    expected = {"status": 201, "permissions": dict(permissions) if permissions else "all granted"}
    try:
        minted = ctx.installation_token(permissions=permissions)
    except (core.HttpError, core.SpikeError) as exc:
        result.add_step(
            name,
            method="POST",
            url=target,
            observed={"error": core.redact_text(str(exc))},
            expected=expected,
            ok=None,
        )
        return None
    result.add_step(
        name, method="POST", url=target, status=201, observed=minted.summary(), expected=expected
    )
    return minted


# --------------------------------------------------------------------------------------------
# S1
# --------------------------------------------------------------------------------------------


def describe_s1() -> str:
    return (
        "S1. 설치 토큰으로 단일 브랜치 HTTPS push\n"
        "- 설치 토큰을 발급합니다(POST /app/installations/<id>/access_tokens, App JWT 사용).\n"
        "- git ls-remote로 push 전의 ref 목록을 기록합니다.\n"
        "- 빈 작업 저장소에 커밋 1개를 만들어 git push origin +HEAD:refs/heads/spike-s1 합니다.\n"
        "  토큰은 GIT_CONFIG_COUNT 환경 변수로만 넘깁니다(URL과 .git/config에는 쓰지 않습니다).\n"
        "- 선택: dulwich를 import할 수 있으면 spike-s1-dulwich 브랜치로 같은 push를 합니다.\n"
        "  (uv run --with 'dulwich~=1.2' python -m scripts.spike_github s1 --run ...) 없으면\n"
        "  건너뛴다고 증거에 적습니다.\n"
        "- 선택: --secret-env ops-user-token=ENVVAR 가 있으면 사용자 토큰으로 spike-s1-user 를\n"
        "  push해 봅니다(기록만 하고 판정에는 쓰지 않습니다).\n"
        "- 틀린 토큰 push가 --s1-bad-auth-timeout(기본 30초) 안에 인증 오류로 끝나는지 봅니다.\n"
        "- 다시 git ls-remote로 비교해 spike-s1* 외의 ref가 바뀌지 않았는지 보고, 작업 저장소의\n"
        "  모든 파일과 .git/config에 토큰이 없는지 검사합니다.\n"
        "- 쓰는 브랜치는 spike-s1* 뿐이고 main은 건드리지 않습니다.\n"
        "- 필요한 값: --repo, --client-id, --installation-id, $SPIKE_DIR/app-key.pem."
    )


def _load_dulwich() -> tuple[Any, Any] | None:
    """Return ``(dulwich.porcelain, dulwich)`` or None when dulwich cannot be imported."""
    try:
        return importlib.import_module("dulwich.porcelain"), importlib.import_module("dulwich")
    except ImportError:
        return None


def _dulwich_push(work: Path, url: str, token: str, branch: str) -> dict[str, Any]:
    """Push with dulwich. Returns an observation dict; ``skipped`` set when it is unavailable."""
    loaded = _load_dulwich()
    if loaded is None:
        return {"skipped": "dulwich is not importable; run with uv run --with 'dulwich~=1.2'"}
    porcelain, package = loaded
    version = ".".join(str(part) for part in getattr(package, "__version__", ()))
    started = time.monotonic()
    error: str | None = None
    try:
        _assert_spike_branch(branch)
        porcelain.push(
            str(work),
            url,
            refspecs=[f"+refs/heads/{MAIN_BRANCH}:refs/heads/{branch}".encode()],
            username="x-access-token",
            password=token,
            errstream=_Sink(),
            outstream=_Sink(),
        )
    except Exception as exc:  # dulwich raises its own error types
        error = f"{type(exc).__name__}: {core.redact_text(str(exc))}"[:300]
    return {
        "dulwich_version": version or "unknown",
        "pushed": error is None,
        "elapsed_s": round(time.monotonic() - started, 3),
        "error": error,
    }


def _dulwich_bad_push(work: Path, url: str, bad_token: str, timeout: float) -> dict[str, Any]:
    """Push with a wrong token through dulwich in a thread: a hang is what this looks for."""
    if _load_dulwich() is None:
        return {"skipped": "dulwich is not importable"}
    outcome: dict[str, Any] = {}
    started = time.monotonic()

    def target() -> None:
        outcome.update(_dulwich_push(work, url, bad_token, S1_BAD_BRANCH))

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return {"timed_out": True, "limit_s": timeout, "elapsed_s": round(timeout, 3)}
    error = outcome.get("error")
    return {
        "timed_out": False,
        "limit_s": timeout,
        "elapsed_s": round(time.monotonic() - started, 3),
        "failed": not outcome.get("pushed", False),
        "authentication_error": bool(error and AUTH_ERROR_RE.search(error)),
        "error": error,
    }


class _Sink:
    """Write-only stream that drops output (dulwich progress)."""

    def write(self, data: bytes) -> int:
        return len(data)

    def flush(self) -> None:
        pass


def run_s1(cfg: core.SpikeConfig, ctx: core.RunContext) -> core.EvidenceResult:
    core.require_safe_to_run(cfg)  # second guard: never rely on the caller alone
    result = core.EvidenceResult("S1")
    url = cfg.repo_git_url
    bad_timeout = float(_option(cfg, "s1_bad_auth_timeout", DEFAULT_BAD_AUTH_TIMEOUT))

    minted = _mint(ctx, result, "mint an installation token (variant A)")
    if minted is None:
        result.notes = "설치 토큰을 발급하지 못해 push를 시험하지 못했습니다."
        return result.finish()
    token = minted.token
    all_tokens = [token]

    done, refs_before = _ls_remote(ctx, url, token)
    result.add_step(
        "git ls-remote before the push",
        method="GIT",
        url=url,
        observed={
            "returncode": done.returncode,
            "refs": len(refs_before),
            "stderr": _tail(done.stderr),
        },
        expected={"returncode": 0},
        ok=done.ok,
    )
    if not done.ok:
        result.notes = "push 전의 ls-remote가 실패해 push를 시험하지 못했습니다."
        return result.finish()

    work = ctx.work_dir("s1")
    _init_work_repo(ctx, work, url)
    (work / "s1.txt").write_text("spike s1\n", encoding="utf-8")
    head = _commit_all(ctx, work, "spike s1")

    # Variant A: installation token, username x-access-token (judged).
    push = _push(ctx, work, S1_BRANCH, token)
    result.add_step(
        "git push with the installation token (variant A)",
        method="GIT",
        url=f"{url} {S1_BRANCH}",
        observed={
            "returncode": push.returncode,
            "elapsed_s": round(push.elapsed_s, 3),
            "stderr": _tail(push.stderr),
        },
        expected={"returncode": 0},
        ok=push.ok,
    )

    # Optional path: dulwich.
    dulwich_ran = False
    if _option(cfg, "s1_dulwich", "auto") == "off":
        result.add_step(
            "dulwich push (optional path)",
            method="LOCAL",
            url="dulwich",
            observed={"skipped": "--s1-dulwich off"},
        )
    else:
        observed = _dulwich_push(work, url, token, S1_DULWICH_BRANCH)
        ran = "skipped" not in observed
        dulwich_ran = ran
        result.add_step(
            "dulwich push (optional path)",
            method="GIT",
            url=f"{url} {S1_DULWICH_BRANCH}",
            observed=observed,
            expected={"pushed": True} if ran else None,
            ok=bool(observed.get("pushed")) if ran else None,
        )

    # Variant B: a user token, recorded only.
    user_token: str | None = None
    user_error: str | None = None
    if "ops-user-token" in cfg.secrets:
        try:
            user_token = ctx.secret("ops-user-token")
        except core.SpikeError as exc:
            user_error = core.redact_text(str(exc))
    if user_token is not None:
        all_tokens.append(user_token)
        user_push = _push(ctx, work, S1_USER_BRANCH, user_token)
        result.add_step(
            "git push with the OPS user token (variant B, recorded only)",
            method="GIT",
            url=f"{url} {S1_USER_BRANCH}",
            observed={
                "returncode": user_push.returncode,
                "elapsed_s": round(user_push.elapsed_s, 3),
                "stderr": _tail(user_push.stderr),
            },
        )
    else:
        result.add_step(
            "git push with the OPS user token (variant B, recorded only)",
            method="GIT",
            url=url,
            observed={
                "skipped": user_error or "no --secret-env/--secret-file ops-user-token given"
            },
        )

    # Variant C: a wrong token must fail fast with an authentication error (judged).
    bad_token = "bad-" + os.urandom(8).hex()
    all_tokens.append(bad_token)
    observed_bad: dict[str, Any]
    bad_ok = False
    started = time.monotonic()
    try:
        bad = _push(ctx, work, S1_BAD_BRANCH, bad_token, timeout=bad_timeout)
    except core.SpikeError as exc:
        observed_bad = {
            "timed_out": True,
            "limit_s": bad_timeout,
            "elapsed_s": round(time.monotonic() - started, 3),
            "error": core.redact_text(str(exc)),
        }
    else:
        auth_error = bool(AUTH_ERROR_RE.search(bad.stderr))
        bad_ok = (not bad.ok) and auth_error and bad.elapsed_s <= bad_timeout
        observed_bad = {
            "returncode": bad.returncode,
            "elapsed_s": round(bad.elapsed_s, 3),
            "limit_s": bad_timeout,
            "authentication_error": auth_error,
            "stderr": _tail(bad.stderr),
        }
    result.add_step(
        "git push with a wrong token (variant C)",
        method="GIT",
        url=f"{url} {S1_BAD_BRANCH}",
        observed=observed_bad,
        expected={"returncode": "non-zero", "authentication_error": True, "within_s": bad_timeout},
        ok=bad_ok,
    )

    if dulwich_ran:
        bad_dulwich = _dulwich_bad_push(work, url, bad_token, bad_timeout)
        dulwich_bad_ok = (
            not bad_dulwich["timed_out"]
            and bad_dulwich["failed"]
            and bad_dulwich["authentication_error"]
        )
        result.add_step(
            "dulwich push with a wrong token (variant C)",
            method="GIT",
            url=f"{url} {S1_BAD_BRANCH}",
            observed=bad_dulwich,
            expected={"failed": True, "authentication_error": True, "within_s": bad_timeout},
            ok=dulwich_bad_ok,
        )

    # Other refs unchanged.
    after_cmd, refs_after = _ls_remote(ctx, url, token)
    ours = {f"refs/heads/{name}" for name in (S1_BRANCH, S1_USER_BRANCH, S1_DULWICH_BRANCH)}
    changed = sorted(
        ref
        for ref in set(refs_before) | set(refs_after)
        if ref not in ours and refs_before.get(ref) != refs_after.get(ref)
    )
    refs_ok = (
        after_cmd.ok
        and not changed
        and refs_after.get(f"refs/heads/{S1_BRANCH}") == head
        and f"refs/heads/{S1_BAD_BRANCH}" not in refs_after
    )
    result.add_step(
        "git ls-remote after the pushes: only spike-s1 refs changed",
        method="GIT",
        url=url,
        observed={
            "returncode": after_cmd.returncode,
            "changed_other_refs": changed,
            "spike_s1_matches_local_head": refs_after.get(f"refs/heads/{S1_BRANCH}") == head,
            "bad_token_branch_absent": f"refs/heads/{S1_BAD_BRANCH}" not in refs_after,
            "main_unchanged": refs_before.get("refs/heads/main")
            == refs_after.get("refs/heads/main"),
        },
        expected={"changed_other_refs": [], "spike_s1_matches_local_head": True},
        ok=refs_ok,
    )

    # No token on disk or in the remote URL.
    remote = _git(ctx, ["remote", "get-url", "origin"], cwd=work)
    traces = _find_token_traces(work, all_tokens)
    clean = (
        not traces["files_with_token"]
        and not traces["config_has_userinfo_url"]
        and not traces["config_has_extraheader"]
        and remote.stdout.strip() == url
    )
    result.add_step(
        "no token in the remote URL, .git/config or any work file",
        method="LOCAL",
        url="work repository",
        observed={**traces, "remote_url_has_no_credentials": remote.stdout.strip() == url},
        expected={"files_with_token": [], "config_has_userinfo_url": False},
        ok=clean,
    )

    result.notes = (
        "S1의 판정은 git 명령 경로(변형 A와 C, ref 비교, 토큰 흔적 검사)를 기준으로 합니다. "
        "dulwich 경로는 import할 수 있을 때만 실행하며, 건너뛰었으면 계약의 원래 질문"
        "(dulwich ~=1.2가 토큰을 password로 받아 push하는가)은 아직 확인하지 않은 것입니다. "
        "변형 B(사용자 토큰)는 기록만 합니다. 이 항목의 push는 spike-s1* 브랜치만 씁니다."
    )
    result.finish()
    if result.verdict_suggestion == core.CONFIRMED and not dulwich_ran:
        # The question of S1 is dulwich, so a pass of the git command path alone is not a 확인.
        result.verdict_suggestion = core.UNCONFIRMED
        result.notes = "[dulwich 경로를 실행하지 못해 미확인] " + result.notes
    return result


# --------------------------------------------------------------------------------------------
# Archive helpers (S2, K12)
# --------------------------------------------------------------------------------------------


@dataclass
class ArchiveInfo:
    """What a streamed listing of a tar.gz found. Nothing is extracted."""

    readable: bool
    members: int = 0
    top_levels: tuple[str, ...] = ()
    has_git: bool = False
    sample: tuple[str, ...] = ()
    pax_comment: str | None = None
    error: str | None = None


def _printable(text: str, width: int = 120) -> str:
    return "".join(ch if ch.isprintable() else "?" for ch in text)[:width]


def inspect_archive(path: Path, *, max_members: int = MAX_ARCHIVE_MEMBERS) -> ArchiveInfo:
    """List a tar.gz as a stream (``r|gz``): member count, top level names, ``.git`` members."""
    members = 0
    tops: list[str] = []
    sample: list[str] = []
    has_git = False
    comment: str | None = None
    try:
        with tarfile.open(path, "r|gz") as archive:
            for member in archive:
                members += 1
                if members > max_members:
                    return ArchiveInfo(False, members, error="too many members")
                parts = [
                    part for part in PurePosixPath(member.name).parts if part not in (".", "/")
                ]
                if not parts:
                    continue
                if parts[0] not in tops:
                    tops.append(parts[0])
                if ".git" in parts:
                    has_git = True
                if len(sample) < 5:
                    sample.append(_printable(member.name))
            value = archive.pax_headers.get("comment")
            comment = _printable(value, 80) if isinstance(value, str) else None
    except (tarfile.TarError, EOFError, OSError, zlib.error) as exc:
        return ArchiveInfo(
            False, members, error=f"{type(exc).__name__}: {_printable(str(exc), 160)}"
        )
    return ArchiveInfo(
        True, members, tuple(_printable(t) for t in tops[:5]), has_git, tuple(sample), comment
    )


def _error_message(path: Path) -> str | None:
    """The ``message`` of a JSON error that was streamed into ``path``."""
    try:
        data = json.loads(path.read_bytes()[:4000])
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and isinstance(data.get("message"), str):
        return core.redact_text(data["message"])[:200]
    return None


def _download(
    client: core.HttpClient, repo: str, ref: str, dest: Path
) -> tuple[core.HttpResponse | None, str | None]:
    """Stream ``GET /repos/<repo>/tarball/<ref>`` to ``dest``, following the redirect."""
    target = f"/repos/{repo}/tarball/{urllib.parse.quote(ref, safe='')}"
    try:
        return client.request("GET", target, max_redirects=5, stream_to=dest), None
    except core.HttpError as exc:
        return None, core.redact_text(str(exc))


def _final_host(response: core.HttpResponse) -> str:
    return urllib.parse.urlsplit(response.url).hostname or ""


def _download_observation(response: core.HttpResponse, api_base: str, dest: Path) -> dict[str, Any]:
    api_host = urllib.parse.urlsplit(api_base).hostname or ""
    observed: dict[str, Any] = {
        "redirects": response.redirects,
        "bytes": response.saved_bytes,
        "elapsed_s": round(response.elapsed_s, 3),
        "final_host": _final_host(response),
        "redirect_host_changed": _final_host(response) != api_host,
        "content_length": response.headers.get("content-length"),
        "content_type": response.headers.get("content-type"),
    }
    if response.status != 200:
        observed["message"] = _error_message(dest)
    return observed


def _commit_sha(
    ctx: core.RunContext, result: core.EvidenceResult, token: str, branch: str
) -> str | None:
    client = ctx.api_client(token=token)
    target = f"/repos/{ctx.cfg.repo}/commits/{urllib.parse.quote(branch, safe='')}"
    try:
        response = client.request("GET", target)
    except core.HttpError as exc:
        result.add_step(
            f"GET commits/{branch}",
            method="GET",
            url=f"{ctx.cfg.api_base}{target}",
            observed={"error": core.redact_text(str(exc))},
            expected={"status": 200, "sha": "40 hex"},
            ok=False,
        )
        return None
    sha = response.body.get("sha") if isinstance(response.body, dict) else None
    good = response.status == 200 and isinstance(sha, str) and bool(SHA_RE.fullmatch(sha))
    result.add_response(
        f"GET commits/{branch}",
        response,
        method="GET",
        observed={"sha": sha if good else None, "message": response.message()},
        expected={"status": 200, "sha": "40 hex"},
        ok=good,
    )
    return sha if good else None


# --------------------------------------------------------------------------------------------
# S2
# --------------------------------------------------------------------------------------------


def describe_s2() -> str:
    return (
        "S2. 설치 토큰으로 비공개 리포 archive 다운로드\n"
        "- Contents 읽기만 가진 설치 토큰을 발급합니다.\n"
        "- GET /repos/<repo>/commits/main 으로 40자리 sha를 얻습니다.\n"
        "- GET /repos/<repo>/tarball/main 과 /tarball/<sha> 를 받습니다(리디렉션을 따라가 200).\n"
        "  tar는 압축을 풀지 않고 목록만 읽어 최상위 이름의 sha 접두사와 .git 유무를 봅니다.\n"
        "- 음성 대조군(기대 404 또는 403): 토큰 없음, 다른 리포 이름(--s2-other-repo), 권한을 뺀\n"
        "  설치 토큰(issues 읽기만, App에 그 권한이 없어 발급이 거부되면 metadata 읽기만).\n"
        "- 쓰는 것은 없습니다(GET과 토큰 발급뿐). 받은 파일은 $SPIKE_DIR 아래에 둡니다.\n"
        "- 필요한 값: --repo, --client-id, --installation-id, $SPIKE_DIR/app-key.pem."
    )


def _other_repo(cfg: core.SpikeConfig) -> str:
    chosen = _option(cfg, "s2_other_repo", None)
    if chosen:
        return str(chosen)
    owner = cfg.repo.partition("/")[0]
    return f"{owner}/sunreeview-spike-not-installed"


def run_s2(cfg: core.SpikeConfig, ctx: core.RunContext) -> core.EvidenceResult:
    core.require_safe_to_run(cfg)  # second guard: never rely on the caller alone
    result = core.EvidenceResult("S2")
    other = _other_repo(cfg)
    if other.lower() == core.FORBIDDEN_REPO.lower():
        raise core.SpikeError(
            f"{core.FORBIDDEN_REPO} is never used, not even for a negative control"
        )
    if not core.REPO_PATTERN.fullmatch(other) or other.lower().endswith((".git", ".")):
        raise core.SpikeError(
            "--s2-other-repo must look like <owner>/sunreeview-spike<suffix> "
            "(a temporary repository name, no .git suffix)"
        )

    minted = _mint(
        ctx,
        result,
        "mint an installation token with contents:read",
        permissions={"contents": "read"},
    )
    if minted is None:
        result.notes = "설치 토큰을 발급하지 못해 archive를 시험하지 못했습니다."
        return result.finish()
    client = ctx.api_client(token=minted.token)

    sha = _commit_sha(ctx, result, minted.token, MAIN_BRANCH)
    if sha is None:
        result.notes = "main의 sha를 얻지 못해 archive를 시험하지 못했습니다."
        return result.finish()

    work = ctx.work_dir("s2")
    for label, ref in (("branch", MAIN_BRANCH), ("sha", sha)):
        dest = work / f"s2-{label}.tar.gz"
        _record_archive(ctx, result, client, ref, dest, sha, f"tarball by {label}")

    negatives: list[tuple[str, str, core.HttpClient | None]] = [
        ("no token", cfg.repo, ctx.api_client()),
        ("another repository", other, client),
    ]
    reduced = _mint(
        ctx,
        result,
        "mint an installation token without contents (issues:read only)",
        permissions={"issues": "read"},
    )
    if reduced is None:
        # The App of contract section 1.3 has only Contents and Metadata, so GitHub answers 422
        # to a request for issues:read. metadata:read is granted and still has no contents.
        reduced = _mint(
            ctx,
            result,
            "mint an installation token without contents (metadata:read only)",
            permissions={"metadata": "read"},
        )
    if reduced is not None:
        negatives.append(
            ("token without contents permission", cfg.repo, ctx.api_client(token=reduced.token))
        )
    else:
        result.add_step(
            "tarball with a token without contents permission",
            method="GET",
            observed={"skipped": "no token without contents permission could be minted"},
        )
    for label, repo, negative_client in negatives:
        _record_negative(ctx, result, label, repo, sha, negative_client)

    result.notes = (
        "archive 목록은 tarfile로 읽기만 했고 압축을 풀지 않았습니다. "
        "리디렉션 때 인증 헤더를 빼는 것은 core의 HttpClient가 호스트가 바뀔 때 처리합니다"
        "(observed의 redirect_host_changed로 호스트가 바뀌었는지 확인합니다). "
        f"음성 대조군 중 다른 리포는 {other} 였습니다(없는 리포여도 404가 나옵니다)."
    )
    return result.finish()


def _record_archive(
    ctx: core.RunContext,
    result: core.EvidenceResult,
    client: core.HttpClient,
    ref: str,
    dest: Path,
    sha: str,
    label: str,
) -> ArchiveInfo | None:
    cfg = ctx.cfg
    response, error = _download(client, cfg.repo, ref, dest)
    shown = f"{cfg.api_base}/repos/{cfg.repo}/tarball/{'<sha>' if ref == sha else ref}"
    if response is None:
        result.add_step(
            f"GET {label}",
            method="GET",
            url=shown,
            observed={"error": error},
            expected={"status": 200, "redirects": ">=1"},
            ok=False,
        )
        return None
    observed = _download_observation(response, cfg.api_base, dest)
    good = response.status == 200 and response.redirects >= 1 and (response.saved_bytes or 0) > 0
    result.add_response(
        f"GET {label}",
        response,
        method="GET",
        observed=observed,
        expected={"status": 200, "redirects": ">=1", "bytes": ">0"},
        ok=good,
    )
    if response.status != 200:
        return None
    info = inspect_archive(dest)
    prefix_ok = len(info.top_levels) == 1 and info.top_levels[0].endswith(sha[:7])
    result.add_step(
        f"archive content of {label}",
        method="LOCAL",
        url=dest.name,
        observed={
            "readable": info.readable,
            "members": info.members,
            "top_level": list(info.top_levels),
            "top_level_ends_with_sha7": prefix_ok,
            "has_dot_git": info.has_git,
            "sample": list(info.sample),
            "pax_comment": info.pax_comment,
            "error": info.error,
        },
        expected={"readable": True, "top_level_ends_with_sha7": True, "has_dot_git": False},
        ok=info.readable and prefix_ok and not info.has_git,
    )
    return info


def _record_negative(
    ctx: core.RunContext,
    result: core.EvidenceResult,
    label: str,
    repo: str,
    sha: str,
    client: core.HttpClient | None,
) -> None:
    assert client is not None
    target = f"/repos/{repo}/tarball/{sha}"
    try:
        response = client.request("GET", target)
    except core.HttpError as exc:
        result.add_step(
            f"tarball with {label}",
            method="GET",
            url=f"{ctx.cfg.api_base}/repos/{repo}/tarball/<sha>",
            observed={"error": core.redact_text(str(exc))},
            expected={"status": list(NEGATIVE_STATUSES)},
            ok=False,
        )
        return
    result.add_response(
        f"tarball with {label}",
        response,
        method="GET",
        observed={"message": response.message(), "redirects": response.redirects},
        expected={"status": list(NEGATIVE_STATUSES)},
        ok=response.status in NEGATIVE_STATUSES,
    )


# --------------------------------------------------------------------------------------------
# Synthetic decks and K12
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DeckStats:
    """What :func:`generate_deck` wrote."""

    note_files: int
    media_files: int
    bytes_written: int


def generate_deck(target: Path, notes: int, *, media_mb: int = 0, seed: int = 0) -> DeckStats:
    """Write a synthetic deck below ``target`` (no real deck or learner data).

    ``notes`` small JSON files go to ``decks/spike/`` (one note per file, ``note-00001.json``).
    ``media_mb`` adds random, incompressible media files to ``decks/spike-media/``, split so that
    no file is larger than 25 MB. The same ``seed`` always gives the same bytes.
    """
    if notes < 0 or media_mb < 0:
        raise ValueError("notes and media_mb must not be negative")
    rng = random.Random(seed)
    deck = target / "decks" / "spike"
    deck.mkdir(parents=True, exist_ok=True)
    written = 0
    for number in range(1, notes + 1):
        payload = {
            "note_id": number,
            "fields": {
                "Front": f"synthetic front {number}",
                "Back": f"synthetic back {number} {rng.getrandbits(64):016x}",
            },
            "tags": ["spike", f"batch-{number % 10}"],
        }
        data = (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")
        (deck / f"note-{number:05d}.json").write_bytes(data)
        written += len(data)
    media_files = 0
    if media_mb:
        media = target / "decks" / "spike-media"
        media.mkdir(parents=True, exist_ok=True)
        media_files = -(-media_mb // MAX_MEDIA_FILE_MB)
        per_file = media_mb * MIB // media_files
        for index in range(1, media_files + 1):
            with (media / f"media-{index}.bin").open("wb") as handle:
                remaining = per_file
                while remaining:
                    chunk = min(remaining, MIB)
                    handle.write(rng.randbytes(chunk))
                    remaining -= chunk
            written += per_file
    return DeckStats(notes, media_files, written)


def describe_k12() -> str:
    return (
        "K12. 비공개 덱 archive의 크기와 시간\n"
        "- 합성 덱(노트 수 --k12-notes, 기본 50,500,2000, 그리고 난수 미디어 --k12-media-mb, 기본\n"
        "  5,25 MB)을 크기마다 만들어 deck-k12-<크기> 브랜치로 push합니다(설치 토큰, git 명령).\n"
        "  main은 건드리지 않고 같은 이름의 브랜치는 덮어씁니다.\n"
        "- 브랜치마다 GET /repos/<repo>/tarball/<브랜치>를 --k12-runs번(기본 3) 받아 상태,\n"
        "  바이트, 시간, 리디렉션 횟수를 기록하고 중앙값을 냅니다. 받은 파일은 바로 지웁니다.\n"
        "- 스트리밍(64 KiB 청크) 다운로드의 파이썬 메모리 최대치를 tracemalloc으로 재서\n"
        "  통째로 메모리에 올릴 때의 크기(받은 바이트)와 비교해 기록합니다.\n"
        "- 큰 덱(수백 MB 이상)은 범위 밖이며 Phase 4로 이월한다고 증거에 적습니다.\n"
        "- 필요한 값: --repo, --client-id, --installation-id, $SPIKE_DIR/app-key.pem."
    )


@dataclass(frozen=True)
class _Case:
    label: str
    notes: int
    media_mb: int

    @property
    def branch(self) -> str:
        return f"{K12_BRANCH_PREFIX}{self.label}"


def _k12_cases(cfg: core.SpikeConfig) -> list[_Case]:
    counts = _int_list_option(cfg, "k12_notes", DEFAULT_NOTE_COUNTS, *NOTE_COUNT_LIMITS)
    media = _int_list_option(cfg, "k12_media_mb", DEFAULT_MEDIA_MB, *MEDIA_MB_LIMITS)
    cases = [_Case(f"{n}notes", n, 0) for n in counts]
    cases += [_Case(f"{mb}mb", 1, mb) for mb in media]
    return cases


def _peak_of(call):
    """Run ``call()`` and return its value and the peak Python memory it added, in bytes."""
    already = tracemalloc.is_tracing()
    if not already:
        tracemalloc.start()
    tracemalloc.reset_peak()
    base = tracemalloc.get_traced_memory()[0]
    try:
        value = call()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        if not already:
            tracemalloc.stop()
    return value, max(0, peak - base)


def run_k12(cfg: core.SpikeConfig, ctx: core.RunContext) -> core.EvidenceResult:
    core.require_safe_to_run(cfg)  # second guard: never rely on the caller alone
    result = core.EvidenceResult("K12")
    runs = int(_option(cfg, "k12_runs", DEFAULT_RUNS))
    if not RUN_LIMITS[0] <= runs <= RUN_LIMITS[1]:
        raise core.ConfigError(f"--k12-runs must be within {RUN_LIMITS[0]}..{RUN_LIMITS[1]}")
    cases = _k12_cases(cfg)
    url = cfg.repo_git_url
    push_timeout = cfg.timeout * 20

    pusher = _mint(ctx, result, "mint an installation token for the pushes")
    reader = _mint(
        ctx,
        result,
        "mint an installation token with contents:read",
        permissions={"contents": "read"},
    )
    if pusher is None or reader is None:
        result.notes = "설치 토큰을 발급하지 못해 시험하지 못했습니다."
        return result.finish()
    client = ctx.api_client(token=reader.token)
    work_root = ctx.work_dir("k12")
    summary: list[dict[str, Any]] = []

    for case in cases:
        work = work_root / case.label
        work.mkdir(mode=0o700)
        stats = generate_deck(
            work, case.notes, media_mb=case.media_mb, seed=case.notes + case.media_mb
        )
        _init_work_repo(ctx, work, url)
        sha = _commit_all(ctx, work, f"spike: deck {case.label}")
        push = _push(ctx, work, case.branch, pusher.token, timeout=push_timeout)
        result.add_step(
            f"push deck {case.label}",
            method="GIT",
            url=f"{url} {case.branch}",
            observed={
                "returncode": push.returncode,
                "elapsed_s": round(push.elapsed_s, 3),
                "note_files": stats.note_files,
                "media_files": stats.media_files,
                "bytes_written": stats.bytes_written,
                "stderr": _tail(push.stderr) if not push.ok else "",
            },
            expected={"returncode": 0},
            ok=push.ok,
        )
        if not push.ok:
            continue
        summary.append(_measure_case(ctx, result, client, case, sha, runs, work_root))

    done = [row for row in summary if row.get("median_s") is not None]
    if done:
        ordered = sorted(done, key=lambda row: row["bytes"])
        result.add_step(
            "time against size",
            method="LOCAL",
            url="summary",
            observed={
                "cases": [
                    {
                        "case": row["case"],
                        "bytes": row["bytes"],
                        "median_s": row["median_s"],
                        "mib_per_s": row["mib_per_s"],
                    }
                    for row in ordered
                ],
                "time_grows_with_size": all(
                    a["median_s"] <= b["median_s"] * 1.5
                    for a, b in zip(ordered, ordered[1:], strict=False)
                ),
            },
        )
    result.notes = (
        "작은 덱에 한한 측정입니다. 큰 덱(수백 MB 이상)은 Phase 4로 이월합니다. "
        "메모리 값은 tracemalloc이 본 파이썬 할당의 최대치이며 소켓 버퍼 등은 빠진 추정입니다. "
        "core의 스트리밍 다운로드는 64 KiB 청크로 읽어 파일에 쓰므로 크기와 무관해야 합니다. "
        "시간 중앙값은 --k12-runs번 받은 값에서 냈고 메모리용 1회는 시간에 넣지 않았습니다. "
        "한도에 걸린 크기가 있으면 해당 단계의 observed.message를 보고 값을 계약 문서에 옮깁니다."
    )
    return result.finish()


def _measure_case(
    ctx: core.RunContext,
    result: core.EvidenceResult,
    client: core.HttpClient,
    case: _Case,
    sha: str,
    runs: int,
    work_root: Path,
) -> dict[str, Any]:
    cfg = ctx.cfg
    dest = work_root / f"{case.label}.tar.gz"
    shown = f"{cfg.api_base}/repos/{cfg.repo}/tarball/{case.branch}"
    times: list[float] = []
    sizes: list[int] = []
    row: dict[str, Any] = {"case": case.label, "median_s": None}
    try:
        for number in range(1, runs + 1):
            response, error = _download(client, cfg.repo, case.branch, dest)
            if response is None:
                result.add_step(
                    f"tarball {case.label} run {number}",
                    method="GET",
                    url=shown,
                    observed={"error": error},
                    expected={"status": 200},
                    ok=False,
                )
                return row
            observed = _download_observation(response, cfg.api_base, dest)
            good = response.status == 200 and (response.saved_bytes or 0) > 0
            result.add_response(
                f"tarball {case.label} run {number}",
                response,
                method="GET",
                observed=observed,
                expected={"status": 200, "bytes": ">0"},
                ok=good,
            )
            if not good:
                return row
            times.append(response.elapsed_s)
            sizes.append(int(response.saved_bytes or 0))

        median_s = statistics.median(times)
        size = int(statistics.median(sizes))
        row.update(
            bytes=size,
            median_s=round(median_s, 3),
            mib_per_s=round(size / MIB / median_s, 2) if median_s > 0 else None,
        )
        result.add_step(
            f"median of {runs} runs for {case.label}",
            method="LOCAL",
            url=case.branch,
            observed={
                "bytes": size,
                "median_s": row["median_s"],
                "min_s": round(min(times), 3),
                "max_s": round(max(times), 3),
                "mib_per_s": row["mib_per_s"],
                "head_sha": sha,
            },
        )

        info, listing_peak = _peak_of(lambda: inspect_archive(dest))
        _, download_peak = _peak_of(lambda: _download(client, cfg.repo, case.branch, dest))
        result.add_step(
            f"streaming memory estimate for {case.label}",
            method="LOCAL",
            url=case.branch,
            observed={
                "archive_bytes": size,
                "download_peak_python_bytes": download_peak,
                "listing_peak_python_bytes": listing_peak,
                "stream_chunk_bytes": STREAM_CHUNK_BYTES,
                "buffered_download_estimate_bytes": size,
                "download_peak_is_below_buffered_estimate": download_peak < size,
                "members": info.members,
                "top_level": list(info.top_levels),
                "has_dot_git": info.has_git,
                "archive_readable": info.readable,
            },
        )
    finally:
        with contextlib.suppress(OSError):
            dest.unlink()
    return row
