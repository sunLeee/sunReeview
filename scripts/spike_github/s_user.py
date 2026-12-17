"""Profile R spike items S7, S9 and S10: the GitHub App user token (standard library only).

* S7  device flow, then ``GET /user`` and ``GET /repos/<repo>`` with the user token.
* S9  refresh token rotation, concurrent refresh, and an ``fcntl.flock`` lock shared by two
      real processes (``multiprocessing``, start method ``spawn``).
* S10 ``POST /applications/{client_id}/token`` for this app's token, a foreign token and a
      revoked token.

The tokens live only in ``<SPIKE_DIR>/learner_tokens.json`` (mode 0600, replaced atomically).
S9 keeps the pair from before a rotation in ``<SPIKE_DIR>/old_tokens.json`` (0600) so that S10
can use its access token as the "revoked" token. Nothing here writes evidence; the CLI does.
Evidence holds masked tokens (four characters and the length) and never a response body.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import multiprocessing
import os
import queue
import re
import stat
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .core import (
    MISMATCH,
    UNCONFIRMED,
    ConfigError,
    EvidenceResult,
    HttpClient,
    HttpResponse,
    RunContext,
    SpikeConfig,
    SpikeError,
    iso_utc,
    mask_token,
    redact_text,
    register_secret,
    require_safe_to_run,
)

STORE_NAME = "learner_tokens.json"
OLD_STORE_NAME = "old_tokens.json"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
EIGHT_HOURS = 28800
DEFAULT_DEVICE_LIFETIME = 900
DEFAULT_LOCK_TIMEOUT = 60.0
USER_PREFIX = "g" + "hu_"


def add_arguments(parser: Any) -> None:
    """Item specific options (names start with the item id, see the module contract)."""
    parser.add_argument(
        "--s7-max-wait",
        dest="s7_max_wait",
        type=float,
        default=None,
        help="S7: stop waiting for the browser approval after this many seconds",
    )
    parser.add_argument(
        "--s9-lock-timeout",
        dest="s9_lock_timeout",
        type=float,
        default=DEFAULT_LOCK_TIMEOUT,
        help="S9: seconds to wait for the two lock test processes",
    )


# --------------------------------------------------------------------------------------------
# Token store, lock and refresh helpers
# --------------------------------------------------------------------------------------------


def _spike_path(cfg: SpikeConfig, name: str) -> Path:
    if cfg.spike_dir is None:
        raise ConfigError("SPIKE_DIR is not set")
    path = cfg.spike_dir / name
    if path.is_symlink():
        raise SpikeError(f"{name} in SPIKE_DIR is a symbolic link")
    return path


def _client_id(cfg: SpikeConfig) -> str:
    if not cfg.client_id:
        raise ConfigError("the GitHub App client id is not set (--client-id or SPIKE_CLIENT_ID)")
    return cfg.client_id


def _write_tokens(path: Path, tokens: Mapping[str, Any]) -> None:
    """Replace ``path`` atomically with the token JSON (mode 0600)."""
    text = json.dumps(dict(tokens), ensure_ascii=False, indent=2) + "\n"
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


def _read_tokens(path: Path) -> dict[str, Any]:
    """Read a token file and register its secrets. Errors never contain a token value."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SpikeError(f"{path.name} is missing or unreadable; run S7 first") from None
    if mode & 0o077:
        raise SpikeError(f"{path.name} has mode {mode:04o}; it must be 0600")
    if not isinstance(data, dict):
        raise SpikeError(f"{path.name} does not hold a JSON object")
    for key in ("access_token", "refresh_token"):
        register_secret(data.get(key))
    return data


def _text(tokens: Mapping[str, Any], key: str) -> str | None:
    value = tokens.get(key)
    return value if isinstance(value, str) and value else None


@contextlib.contextmanager
def _file_lock(store: Path) -> Iterator[None]:
    """Exclusive ``flock`` on ``<store>.lock``; closing the descriptor releases it."""
    try:
        import fcntl
    except ImportError:
        raise SpikeError("fcntl is not available here; S9 needs POSIX file locks") from None
    descriptor = os.open(store.with_name(store.name + ".lock"), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def _refresh(web: HttpClient, client_id: str, refresh_token: str) -> HttpResponse:
    """``POST /login/oauth/access_token`` with ``grant_type=refresh_token``; no client secret."""
    return web.request(
        "POST",
        "/login/oauth/access_token",
        form={
            "client_id": client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
    )


def _token_pair(response: HttpResponse, now: Any) -> dict[str, Any] | None:
    """The stored form of a successful token response, or None."""
    body = response.body
    if (
        response.status == 200
        and isinstance(body, dict)
        and not body.get("error")
        and _text(body, "access_token")
        and _text(body, "refresh_token")
    ):
        return {**body, "obtained_at": iso_utc(now())}
    return None


def _error_fields(response: HttpResponse) -> dict[str, Any]:
    body = response.body if isinstance(response.body, dict) else {}
    return {"error": body.get("error"), "error_description": body.get("error_description")}


def _inconclusive(result: EvidenceResult, notes: str) -> EvidenceResult:
    result.verdict_suggestion = UNCONFIRMED
    result.notes = notes
    return result


# --------------------------------------------------------------------------------------------
# S7
# --------------------------------------------------------------------------------------------


def describe_s7() -> str:
    return (
        "S7. GitHub App 사용자 토큰(device flow)과 GET /user.\n"
        "  1. POST {web}/login/device/code (client_id)로 device code를 받습니다.\n"
        "  2. verification_uri와 user_code를 출력합니다. LEARNER 계정의 브라우저에서 승인합니다"
        "(--run에서만).\n"
        "  3. POST {web}/login/oauth/access_token (client_id, device_code, grant_type)를 "
        "interval초마다 승인될 때까지 반복합니다(slow_down이면 간격을 늘립니다).\n"
        "  4. 받은 토큰을 SPIKE_DIR/learner_tokens.json(0600)에만 저장합니다.\n"
        "  5. GET {api}/user는 200과 숫자 id, GET {api}/repos/<REPO>는 404, 응답에 refresh_token과 "
        "expires_in이 있는지 확인합니다.\n"
        "필요: --client-id, --repo, SPIKE_DIR. 선택: --s7-max-wait 초. 비밀값 이름은 없습니다."
    )


def run_s7(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    require_safe_to_run(cfg)  # second guard: never rely on the caller alone
    result = EvidenceResult("S7")
    client_id = _client_id(cfg)
    store = _spike_path(cfg, STORE_NAME)
    web = ctx.web_client()

    response = web.request("POST", "/login/device/code", form={"client_id": client_id})
    body = response.body if isinstance(response.body, dict) else {}
    device_code = _text(body, "device_code")
    user_code = _text(body, "user_code")
    uri = _text(body, "verification_uri")
    shape = re.sub(r"[A-Za-z]", "X", re.sub(r"\d", "9", user_code)) if user_code else None
    result.add_response(
        "Request a device code",
        response,
        method="POST",
        observed={
            **_error_fields(response),
            "has_device_code": device_code is not None,
            "verification_uri": uri,
            "user_code_shape": shape,
            "expires_in": body.get("expires_in"),
            "interval": body.get("interval"),
        },
        expected={"status": 200, "has_device_code": True, "verification_uri": "present"},
        ok=response.status == 200 and device_code is not None and uri is not None,
    )
    if device_code is None or uri is None or user_code is None:
        return _inconclusive(
            result,
            "device code를 받지 못했습니다. App의 Enable Device Flow와 client id를 확인합니다.",
        )

    ctx.info(f"S7: open {uri} with the LEARNER account and enter the code {user_code}")
    expires_in = body.get("expires_in")
    lifetime = (
        expires_in if isinstance(expires_in, int) and expires_in > 0 else DEFAULT_DEVICE_LIFETIME
    )
    max_wait = cfg.options.get("s7_max_wait")
    if max_wait:
        lifetime = min(lifetime, float(max_wait))
    interval_value = body.get("interval")
    interval = interval_value if isinstance(interval_value, int) and interval_value > 0 else 5
    deadline = ctx.now() + lifetime

    polls = pending = slowed = 0
    outcome = "timeout"
    last: HttpResponse | None = None
    while ctx.now() < deadline:
        ctx.sleep(interval)
        last = web.request(
            "POST",
            "/login/oauth/access_token",
            form={"client_id": client_id, "device_code": device_code, "grant_type": DEVICE_GRANT},
        )
        polls += 1
        reply = last.body if isinstance(last.body, dict) else {}
        error = reply.get("error")
        if error == "authorization_pending":
            pending += 1
        elif error == "slow_down":
            slowed += 1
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
    poll_observed = {
        "polls": polls,
        "authorization_pending": pending,
        "slow_down": slowed,
        "final_interval": interval,
        "outcome": outcome,
    }
    poll_name = "Poll for the user token until it is approved"
    expected = {"outcome": "approved"}
    if last is None:
        result.add_step(
            poll_name,
            method="POST",
            url=f"{cfg.web_base}/login/oauth/access_token",
            observed=poll_observed,
            expected=expected,
            ok=False,
        )
    else:
        result.add_response(
            poll_name,
            last,
            method="POST",
            observed={**poll_observed, **_error_fields(last)},
            expected=expected,
            ok=outcome == "approved",
        )
    if outcome != "approved" or last is None:
        return _inconclusive(result, f"승인되지 않아 토큰을 받지 못했습니다(결과: {outcome}).")

    if not isinstance(last.body, dict):
        raise SpikeError("the token answer is not a JSON object")
    tokens = {**last.body, "obtained_at": iso_utc(ctx.now())}
    _write_tokens(store, tokens)
    mode = stat.S_IMODE(store.stat().st_mode)
    result.add_step(
        "Store the tokens in learner_tokens.json",
        method="LOCAL",
        url=STORE_NAME,
        observed={"mode": f"{mode:04o}", "keys": sorted(tokens)},
        expected={"mode": "0600"},
        ok=mode == 0o600,
    )

    access = tokens["access_token"]
    refresh = _text(tokens, "refresh_token")
    expires = tokens.get("expires_in")
    expires_ok = isinstance(expires, int) and not isinstance(expires, bool) and expires > 0
    result.add_step(
        "Token fields of the device flow answer",
        method="LOCAL",
        url="access_token response",
        observed={
            "access_token_masked": mask_token(access),
            "access_prefix_is_user_token": access.startswith(USER_PREFIX),
            "has_refresh_token": refresh is not None,
            "refresh_token_masked": mask_token(refresh) if refresh else None,
            "expires_in": expires,
            "expires_in_is_8h": expires == EIGHT_HOURS,
            "refresh_token_expires_in": tokens.get("refresh_token_expires_in"),
            "token_type": tokens.get("token_type"),
            "scope": tokens.get("scope"),
        },
        expected={"has_refresh_token": True, "expires_in": "present (28800 for 8 hours)"},
        ok=refresh is not None and expires_ok,
    )

    api = ctx.api_client()
    user = api.request("GET", "/user", token=access)
    profile = user.body if isinstance(user.body, dict) else {}
    user_id = profile.get("id")
    id_ok = isinstance(user_id, int) and not isinstance(user_id, bool)
    login = profile.get("login")
    result.add_response(
        "GET /user with the user token",
        user,
        method="GET",
        observed={
            "id_is_number": id_ok,
            "type": profile.get("type"),
            "login_matches_learner_login": (
                str(login).lower() == cfg.learner_login.lower() if cfg.learner_login else None
            ),
            "x-oauth-scopes": user.headers.get("x-oauth-scopes"),
            "x-accepted-oauth-scopes": user.headers.get("x-accepted-oauth-scopes"),
            "x-accepted-github-permissions": user.headers.get("x-accepted-github-permissions"),
        },
        expected={"status": 200, "id_is_number": True},
        ok=user.status == 200 and id_ok,
    )
    repo = api.request("GET", f"/repos/{cfg.repo}", token=access)
    result.add_response(
        "GET /repos/<REPO> with the user token",
        repo,
        method="GET",
        observed={"message": repo.message()},
        expected={"status": 404},
        ok=repo.status == 404,
    )
    result.notes = (
        "토큰은 learner_tokens.json(0600)에만 있습니다. 증거에는 접두사 4글자와 길이만 있습니다. "
        "Only on this account 설정 확인은 GitHub 화면에서 소유자가 합니다."
    )
    return result.finish()


# --------------------------------------------------------------------------------------------
# S9
# --------------------------------------------------------------------------------------------


def describe_s9() -> str:
    return (
        "S9. refresh 회전과 동시 refresh 잠금(S7의 learner_tokens.json이 필요합니다).\n"
        "  1. learner_tokens.json을 old_tokens.json(0600)으로 복사하고, client secret 없이 "
        "POST {web}/login/oauth/access_token (grant_type=refresh_token)을 보냅니다. 새 access와 "
        "refresh가 와야 하고, 새 쌍을 바로 저장합니다.\n"
        "  2. 옛 refresh 토큰을 다시 보냅니다(기대: bad_refresh_token). 옛 access 토큰으로 "
        "GET {api}/user도 기록합니다.\n"
        "  3. 새 refresh 토큰으로 요청 2건을 동시에 보내 성공 수를 기록합니다(하나만 성공하거나 "
        "둘 다 실패해야 합니다).\n"
        "  4. 실제 프로세스 2개(multiprocessing)가 fcntl.flock 잠금 아래에서 같은 저장 파일을 "
        "다루게 합니다. 한쪽만 refresh하고 다른 쪽은 파일의 새 토큰을 읽어 써야 합니다.\n"
        "필요: --client-id, SPIKE_DIR(learner_tokens.json 포함). 선택: --s9-lock-timeout 초. "
        "비밀값 이름은 없습니다(client secret을 보내지 않는 것이 시험입니다)."
    )


def run_s9(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    require_safe_to_run(cfg)  # second guard: never rely on the caller alone
    result = EvidenceResult("S9")
    client_id = _client_id(cfg)
    store = _spike_path(cfg, STORE_NAME)
    old_store = _spike_path(cfg, OLD_STORE_NAME)
    web = ctx.web_client()
    api = ctx.api_client()

    with _file_lock(store):
        current = _read_tokens(store)
        _write_tokens(old_store, current)
        old_refresh = _text(current, "refresh_token")
        old_access = _text(current, "access_token")
        if old_refresh is None:
            result.add_step(
                "Read the stored refresh token",
                method="LOCAL",
                url=STORE_NAME,
                observed={"has_refresh_token": False},
                expected={"has_refresh_token": True},
                ok=False,
            )
            return _inconclusive(result, "저장된 토큰에 refresh_token이 없어 S9를 할 수 없습니다.")
        rotation = _refresh(web, client_id, old_refresh)
        rotated = _token_pair(rotation, ctx.now)
        if rotated is not None:
            _write_tokens(store, rotated)
    new_refresh = _text(rotated, "refresh_token") if rotated else None
    new_access = _text(rotated, "access_token") if rotated else None
    body = rotation.body if isinstance(rotation.body, dict) else {}
    result.add_response(
        "Rotate the refresh token without a client secret",
        rotation,
        method="POST",
        observed={
            **_error_fields(rotation),
            "client_secret_sent": False,
            "has_access_token": rotated is not None,
            "refresh_token_rotated": new_refresh is not None and new_refresh != old_refresh,
            "access_token_changed": new_access is not None and new_access != old_access,
            "expires_in": body.get("expires_in"),
            "refresh_token_expires_in": body.get("refresh_token_expires_in"),
        },
        expected={"has_access_token": True, "refresh_token_rotated": True},
        ok=rotated is not None and new_refresh != old_refresh,
    )
    if rotated is None or new_refresh is None:
        failure = _error_fields(rotation)["error"]
        if failure == "incorrect_client_credentials":
            result.verdict_suggestion = MISMATCH
            result.notes = "client secret 없이는 refresh가 되지 않았습니다. 계약의 대안을 봅니다."
            return result
        return _inconclusive(
            result, f"refresh에 실패했습니다(오류: {failure}). S7을 다시 해서 새 토큰을 받습니다."
        )

    with _file_lock(store):
        reuse = _refresh(web, client_id, old_refresh)
        revived = _token_pair(reuse, ctx.now)
        if revived is not None:  # the old token still worked: keep the newest pair
            _write_tokens(store, revived)
    result.add_response(
        "Reuse the old refresh token",
        reuse,
        method="POST",
        observed={**_error_fields(reuse), "has_access_token": revived is not None},
        expected={"error": "bad_refresh_token"},
        ok=_error_fields(reuse)["error"] == "bad_refresh_token",
    )
    if old_access:
        stale = api.request("GET", "/user", token=old_access)
        result.add_response(
            "GET /user with the old access token after rotation",
            stale,
            method="GET",
            observed={"still_usable": stale.status == 200},
            ok=None,
        )

    lock_possible = _concurrent_refresh(cfg, ctx, result, client_id, store)
    lock_done = False
    if lock_possible:
        lock_done = _lock_test(cfg, ctx, result, store)
    else:
        result.add_step(
            "Two processes share one refresh under flock",
            method="LOCAL",
            url=STORE_NAME,
            observed={"skipped": "no valid refresh token is left after the concurrent test"},
            ok=None,
        )
    result.notes = (
        "client secret은 보내지 않았습니다. 새 쌍은 응답을 받는 즉시 learner_tokens.json에 "
        "저장했습니다. old_tokens.json에 회전 전 쌍이 있습니다(S10이 씁니다). "
        "refresh와 push의 경쟁은 Phase 4에서 시험합니다."
    )
    if not lock_done:
        result.notes += " 잠금 시험을 하지 못했으니 S7을 다시 해서 S9를 다시 돌립니다."
    result.finish()
    if not lock_done:
        result.verdict_suggestion = UNCONFIRMED
    return result


def _concurrent_refresh(
    cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult, client_id: str, store: Path
) -> bool:
    """Send two refreshes with the same token at once. Returns False if no valid pair is left."""
    with _file_lock(store):
        refresh_token = _text(_read_tokens(store), "refresh_token")
    if refresh_token is None:
        raise SpikeError("the stored refresh token disappeared")
    barrier = threading.Barrier(2)

    def one(number: int) -> tuple[int, HttpResponse, float]:  # (n, answer, finish time)
        client = ctx.web_client()
        barrier.wait(timeout=cfg.timeout)
        response = _refresh(client, client_id, refresh_token)
        return number, response, time.monotonic()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(one, (1, 2)))
    wins = [(done, pair) for _, resp, done in outcomes if (pair := _token_pair(resp, ctx.now))]
    wins.sort(key=lambda item: item[0])
    if wins:
        with _file_lock(store):
            _write_tokens(store, wins[-1][1])  # the answer that came last is the newest pair
    same_refresh = same_access = None
    if len(wins) == 2:
        same_refresh = wins[0][1]["refresh_token"] == wins[1][1]["refresh_token"]
        same_access = wins[0][1]["access_token"] == wins[1][1]["access_token"]
    result.add_step(
        "Two concurrent refreshes with the same refresh token",
        method="POST",
        url=f"{cfg.web_base}/login/oauth/access_token",
        status=None,
        observed={
            "requests": 2,
            "successes": len(wins),
            "results": [
                {
                    "n": number,
                    "status": resp.status,
                    "error": _error_fields(resp)["error"],
                    "has_access_token": _token_pair(resp, ctx.now) is not None,
                }
                for number, resp, _ in outcomes
            ],
            "refresh_tokens_identical": same_refresh,
            "access_tokens_identical": same_access,
        },
        expected={"successes": "0 or 1"},
        ok=len(wins) <= 1,
    )
    return bool(wins)


def _lock_worker(cfg: SpikeConfig, job: dict[str, Any], barrier: Any, results: Any) -> None:
    """Child process of the lock test: refresh only if nobody else did since ``expected_fp``."""
    out: dict[str, Any] = {
        "pid": os.getpid(),
        "action": "failed",
        "refresh_calls": 0,
        "refresh_fp": None,
        "user_status": None,
        "error": None,
    }
    try:
        ctx = RunContext(cfg=cfg, environ={}, log=lambda _message: None)
        store = _spike_path(cfg, STORE_NAME)
        barrier.wait(timeout=job["timeout"])
        with _file_lock(store):
            tokens = _read_tokens(store)
            if _fingerprint(str(tokens.get("refresh_token"))) != job["expected_fp"]:
                out["action"] = "skipped"
            else:
                response = _refresh(ctx.web_client(), cfg.client_id, str(tokens["refresh_token"]))
                out["refresh_calls"] = 1
                pair = _token_pair(response, ctx.now)
                if pair is None:
                    raise SpikeError(f"refresh failed: {_error_fields(response)['error']}")
                _write_tokens(store, pair)
                tokens = pair
                out["action"] = "refreshed"
        out["refresh_fp"] = _fingerprint(str(tokens["refresh_token"]))
        user = ctx.api_client().request("GET", "/user", token=str(tokens["access_token"]))
        out["user_status"] = user.status
    except Exception as exc:  # reported to the parent, which records it as evidence
        out["error"] = f"{type(exc).__name__}: {redact_text(str(exc))}"
    results.put(out)


def _lock_test(cfg: SpikeConfig, ctx: RunContext, result: EvidenceResult, store: Path) -> bool:
    """Run two real processes against the store. Returns True when the test could be judged."""
    with _file_lock(store):
        expected_fp = _fingerprint(str(_read_tokens(store).get("refresh_token")))
    limit = float(cfg.options.get("s9_lock_timeout") or DEFAULT_LOCK_TIMEOUT)
    mp = multiprocessing.get_context("spawn")
    barrier = mp.Barrier(2)
    results = mp.Queue()
    job = {"expected_fp": expected_fp, "timeout": limit}
    workers = [mp.Process(target=_lock_worker, args=(cfg, job, barrier, results)) for _ in range(2)]
    for worker in workers:
        worker.start()
    reports: list[dict[str, Any]] = []
    try:
        for _ in workers:
            reports.append(results.get(timeout=limit))
    except queue.Empty:
        ctx.info("S9: a lock test process did not report in time")
    finally:
        for worker in workers:
            worker.join(timeout=5)
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=5)
    with _file_lock(store):
        final_fp = _fingerprint(str(_read_tokens(store).get("refresh_token")))
    actions = sorted(str(report["action"]) for report in reports)
    fingerprints = {report["refresh_fp"] for report in reports}
    calls = sum(int(report["refresh_calls"]) for report in reports)
    judged = (
        len(reports) == 2
        and actions == ["refreshed", "skipped"]
        and calls == 1
        and fingerprints == {final_fp}
        and all(report["user_status"] == 200 for report in reports)
        and all(worker.exitcode == 0 for worker in workers)
    )
    result.add_step(
        "Two processes share one refresh under flock",
        method="LOCAL",
        url=f"{STORE_NAME}.lock",
        observed={
            "processes": len(workers),
            "reported": len(reports),
            "actions": actions,
            "refresh_calls": calls,
            "same_final_refresh_token": len(fingerprints) == 1 and fingerprints == {final_fp},
            "store_refresh_changed": final_fp != expected_fp,
            "user_status": [report["user_status"] for report in reports],
            "exit_codes": [worker.exitcode for worker in workers],
            "errors": [report["error"] for report in reports if report["error"]],
            "client_secret_sent": False,
        },
        expected={
            "actions": ["refreshed", "skipped"],
            "refresh_calls": 1,
            "same_final_refresh_token": True,
        },
        ok=judged,
    )
    return True


# --------------------------------------------------------------------------------------------
# S10
# --------------------------------------------------------------------------------------------


def describe_s10() -> str:
    return (
        "S10. 토큰이 이 앱의 것인지 확인하는 endpoint.\n"
        "  1. GET {api}/user (학습자 토큰)로 id를 얻고, POST {api}/applications/{client_id}/token "
        "(본문 access_token, Basic 인증 client_id:client_secret)을 보냅니다. 200과 "
        "app.client_id(자기 앱), user.id가 기대값입니다.\n"
        "  2. 다른 앱의 토큰(OPS의 gh auth token)으로 같은 POST는 404, GET /user는 200이 "
        "기대값입니다.\n"
        "  3. 폐기된 토큰: old_tokens.json의 옛 access 토큰(없으면 한 번 회전해서 만듭니다)을 "
        "확인합니다. 아직 쓸 수 있으면 DELETE {api}/applications/{client_id}/token으로 폐기한 "
        "뒤 다시 확인합니다(기대: 404).\n"
        "필요: --client-id, SPIKE_DIR(learner_tokens.json 포함), "
        "--secret-file client-secret=$SPIKE_DIR/app.curlrc "
        "(또는 --secret-env client-secret=ENVVAR). "
        "선택: --secret-file foreign-token=PATH 또는 --secret-env foreign-token=ENVVAR."
    )


def run_s10(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    require_safe_to_run(cfg)  # second guard: never rely on the caller alone
    result = EvidenceResult("S10")
    client_id = _client_id(cfg)
    store = _spike_path(cfg, STORE_NAME)
    secret = ctx.secret("client-secret")
    foreign = ctx.secret("foreign-token") if "foreign-token" in cfg.secrets else None
    with _file_lock(store):
        learner = _read_tokens(store)
    access = _text(learner, "access_token")
    if access is None:
        raise SpikeError(f"{STORE_NAME} has no access token; run S7 first")
    api = ctx.api_client()
    target = f"/applications/{client_id}/token"

    def check(token: str, method: str = "POST") -> HttpResponse:
        return api.request(
            method, target, json_body={"access_token": token}, basic_auth=(client_id, secret)
        )

    skipped: list[str] = []

    own_user = api.request("GET", "/user", token=access)
    own_profile = own_user.body if isinstance(own_user.body, dict) else {}
    own_id = own_profile.get("id")
    result.add_response(
        "GET /user with this app's user token",
        own_user,
        method="GET",
        observed={"id_is_number": isinstance(own_id, int) and not isinstance(own_id, bool)},
        expected={"status": 200},
        ok=own_user.status == 200 and isinstance(own_id, int),
    )
    own = check(access)
    own_body = own.body if isinstance(own.body, dict) else {}
    app = own_body.get("app") if isinstance(own_body.get("app"), dict) else {}
    holder = own_body.get("user") if isinstance(own_body.get("user"), dict) else {}
    holder_id = holder.get("id")
    holder_ok = isinstance(holder_id, int) and not isinstance(holder_id, bool)
    result.add_response(
        "POST /applications/{client_id}/token with this app's user token",
        own,
        method="POST",
        observed={
            "token_masked": mask_token(access),
            "app_client_id": app.get("client_id"),
            "app_client_id_matches": app.get("client_id") == client_id,
            "user_id_is_number": holder_ok,
            "user_id_matches_get_user": holder_ok and holder_id == own_id,
            "message": own.message(),
        },
        expected={"status": 200, "app_client_id_matches": True, "user_id_is_number": True},
        ok=own.status == 200 and app.get("client_id") == client_id and holder_ok,
    )

    if foreign is None:
        skipped.append("foreign token")
        result.add_step(
            "POST check with a token of another app",
            method="POST",
            url=f"{cfg.api_base}{target}",
            observed={"skipped": "no foreign-token secret was given"},
            ok=None,
        )
    elif foreign == access:
        result.add_step(
            "POST check with a token of another app",
            method="LOCAL",
            url="foreign-token",
            observed={"same_as_learner_token": True},
            expected={"same_as_learner_token": False},
            ok=False,
        )
    else:
        foreign_check = check(foreign)
        result.add_response(
            "POST check with a token of another app",
            foreign_check,
            method="POST",
            observed={"token_masked": mask_token(foreign), "message": foreign_check.message()},
            expected={"status": 404},
            ok=foreign_check.status == 404,
        )
        foreign_user = api.request("GET", "/user", token=foreign)
        result.add_response(
            "GET /user with a token of another app",
            foreign_user,
            method="GET",
            observed={"get_user_filters_foreign_tokens": foreign_user.status != 200},
            expected={"status": 200},
            ok=foreign_user.status == 200,
        )

    notes = []
    if not _revoked_token_checks(cfg, ctx, result, client_id, store, check, notes):
        skipped.append("revoked token")
    result.notes = " ".join(
        [
            "client secret은 Basic 인증으로만 보냈고 증거에는 값이 없습니다.",
            *notes,
            "x-ratelimit-* 헤더는 각 단계의 observed에 있습니다.",
        ]
    )
    result.finish()
    if skipped:
        result.verdict_suggestion = UNCONFIRMED
        result.notes += " 못 한 확인: " + ", ".join(skipped) + "."
    return result


def _revoked_token_checks(
    cfg: SpikeConfig,
    ctx: RunContext,
    result: EvidenceResult,
    client_id: str,
    store: Path,
    check: Any,
    notes: list[str],
) -> bool:
    """Check a revoked access token. Returns False when none could be produced."""
    old_store = _spike_path(cfg, OLD_STORE_NAME)
    if old_store.exists():
        old_access = _text(_read_tokens(old_store), "access_token")
        origin = "S9가 남긴 old_tokens.json"
    else:
        old_access = _rotate_for_old_token(cfg, ctx, result, client_id, store, old_store)
        origin = "S10이 직접 한 번 회전해 만든 옛 토큰"
    with _file_lock(store):
        current_access = _text(_read_tokens(store), "access_token")
    if old_access is None or old_access == current_access:
        result.add_step(
            "POST check with a revoked access token",
            method="LOCAL",
            url=OLD_STORE_NAME,
            observed={"skipped": "no old access token that differs from the current one"},
            ok=None,
        )
        return False
    before = check(old_access)
    notes.append(f"폐기 토큰의 출처: {origin}.")
    if before.status != 200:
        result.add_response(
            "POST check with an access token that was rotated away",
            before,
            method="POST",
            observed={"token_masked": mask_token(old_access), "message": before.message()},
            expected={"status": 404},
            ok=before.status == 404,
        )
        notes.append("회전만으로 옛 access 토큰이 이미 폐기되어 있었습니다.")
        return True
    result.add_response(
        "POST check with an access token that was rotated away",
        before,
        method="POST",
        observed={"token_masked": mask_token(old_access), "still_valid_after_rotation": True},
        ok=None,
    )
    notes.append("회전 뒤에도 옛 access 토큰이 유효해서 DELETE로 직접 폐기했습니다.")
    revoke = check(old_access, "DELETE")
    result.add_response(
        "DELETE /applications/{client_id}/token revokes the old access token",
        revoke,
        method="DELETE",
        observed={"token_masked": mask_token(old_access)},
        expected={"status": 204},
        ok=revoke.status == 204,
    )
    after = check(old_access)
    result.add_response(
        "POST check with the revoked access token",
        after,
        method="POST",
        observed={"message": after.message()},
        expected={"status": 404},
        ok=after.status == 404,
    )
    return True


def _rotate_for_old_token(
    cfg: SpikeConfig,
    ctx: RunContext,
    result: EvidenceResult,
    client_id: str,
    store: Path,
    old_store: Path,
) -> str | None:
    """Rotate once so that the pre-rotation access token exists (S9 has not run yet)."""
    with _file_lock(store):
        current = _read_tokens(store)
        refresh_token = _text(current, "refresh_token")
        if refresh_token is None:
            return None
        response = _refresh(ctx.web_client(), client_id, refresh_token)
        pair = _token_pair(response, ctx.now)
        if pair is not None:
            _write_tokens(old_store, current)
            _write_tokens(store, pair)
    result.add_response(
        "Rotate once to get an old access token (S9 has not run)",
        response,
        method="POST",
        observed={**_error_fields(response), "rotated": pair is not None},
        expected={"rotated": True},
        ok=pair is not None,
    )
    return _text(current, "access_token") if pair is not None else None
