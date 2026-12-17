"""Items S11 and K6 of the profile R spike: commits, merges and rate limits (standard library only).

S11 (docs/spike/github-contract.md)
    (a) With an installation token: commit to ``learner/<id>`` through the Git Data API (blob,
    tree, commit, ref), merge it into ``main`` with ``git merge --no-ff`` and push; check that the
    old ``main`` tip is an ancestor of the new one; let another clone move ``main`` first so that
    the push is rejected, then fetch, merge again and push successfully.
    (b) Raise the number of learner branches N and update all of them with one batch push; keep at
    least one second between requests (injectable ``ctx.sleep``) and record the first N at which a
    rate limit (403/429) shows up. The run stops at once; it does not wait for ``Retry-After``
    unless ``--s11-wait-after-limit`` is given.

K6
    Send blob, tree, commit, ref update and merge requests, one kind at a time and at the same
    rate, and record which kind is rejected first, with ``Retry-After`` and the number of
    accepted content-generating requests in the last minute and hour. Measure how one ``git push``
    is counted (``GET /rate_limit`` before and after). Needs ``--allow-rate-limit-probe``; stops
    after N consecutive rejections or at a hard request cap.

Both items read an installation token with ``--secret-env installation-token=ENVVAR`` (or a
``--secret-file``); without it the token is minted with the App key (``ctx.installation_token``).
The tool never writes evidence itself and never records a token, an Authorization header or
response headers other than ``retry-after`` and ``x-ratelimit-*``.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import core
from .core import (
    CONFIRMED,
    MISMATCH,
    UNCONFIRMED,
    CommandResult,
    EvidenceResult,
    HttpResponse,
    RunContext,
    SpikeConfig,
    iso_utc,
)

__all__ = [
    "BudgetExhausted",
    "add_arguments",
    "classify_git_failure",
    "describe_k6",
    "describe_s11",
    "is_rate_limited",
    "retry_after_seconds",
    "run_k6",
    "run_s11",
    "window_guess",
]

# --------------------------------------------------------------------------------------------
# Defaults and option parsing
# --------------------------------------------------------------------------------------------

BOT_NAME = "sunreeview-spike[bot]"
BOT_EMAIL = "spike@example.invalid"
TOKEN_SECRET_NAME = "installation-token"
TOKEN_REFRESH_MARGIN_S = 300.0
DEFAULT_LIMIT_WAIT_S = 60.0

S11_DEFAULT_COUNTS = (1, 5, 10, 25, 50)
S11_MIN_INTERVAL_S = 1.0
S11_DEFAULT_MAX_REQUESTS = 400
S11_DEFAULT_WAIT_MAX_S = 120.0
S11_MAX_COUNT = 200
S11_MAX_REPEATS = 20

CONTENT_KINDS = ("blob", "tree", "commit", "ref", "merge")
K6_KINDS = (*CONTENT_KINDS, "read")
K6_MIN_INTERVAL_S = 0.1
K6_DEFAULT_MAX_PER_KIND = 120
K6_MAX_PER_KIND = 500
CONTRACT_HOURLY_LIMIT = 500  # contract 11.3: content-generating requests per hour
K6_DEFAULT_MAX_REQUESTS = 900
K6_DEFAULT_STOP_AFTER = 3
K6_DEFAULT_RECOVERY_WAIT_S = 300.0
K6_DEFAULT_POLL_INTERVAL_S = 15.0
K6_DEFAULT_PUSH_COUNTS = (1, 50)
K6_DEFAULT_MIXED_TOTAL = 120
K6_MAX_PUSH_COUNT = 100


def _int_list(
    text: Any, label: str, *, minimum: int, maximum: int, allow_empty: bool
) -> tuple[int, ...]:
    if isinstance(text, (tuple, list)):
        values = tuple(int(item) for item in text)
    else:
        parts = [part.strip() for part in str(text).split(",") if part.strip()]
        try:
            values = tuple(int(part) for part in parts)
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"{label}: comma separated integers expected"
            ) from None
    if not values and not allow_empty:
        raise argparse.ArgumentTypeError(f"{label}: at least one number is required")
    for value in values:
        if not minimum <= value <= maximum:
            raise argparse.ArgumentTypeError(f"{label}: {value} is outside {minimum}..{maximum}")
    return values


def _s11_counts(text: Any) -> tuple[int, ...]:
    return _int_list(text, "--s11-counts", minimum=1, maximum=S11_MAX_COUNT, allow_empty=True)


def _k6_push_counts(text: Any) -> tuple[int, ...]:
    return _int_list(
        text, "--k6-push-counts", minimum=1, maximum=K6_MAX_PUSH_COUNT, allow_empty=True
    )


def _k6_kinds(text: Any) -> tuple[str, ...]:
    if isinstance(text, (tuple, list)):
        names = [str(item) for item in text]
    else:
        names = [part.strip().lower() for part in str(text).split(",") if part.strip()]
    unknown = [name for name in names if name not in K6_KINDS]
    if unknown or not names:
        raise argparse.ArgumentTypeError(f"--k6-kinds: choose from {', '.join(K6_KINDS)}")
    return tuple(dict.fromkeys(names))


def _bounded_int(label: str, minimum: int, maximum: int) -> Callable[[str], int]:
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{label}: integer expected") from None
        if not minimum <= value <= maximum:
            raise argparse.ArgumentTypeError(f"{label}: {value} is outside {minimum}..{maximum}")
        return value

    return parse


def _bounded_float(label: str, minimum: float, maximum: float) -> Callable[[str], float]:
    def parse(text: str) -> float:
        try:
            value = float(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{label}: number expected") from None
        if not minimum <= value <= maximum:
            raise argparse.ArgumentTypeError(f"{label}: {value} is outside {minimum}..{maximum}")
        return value

    return parse


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Item options. Every name starts with the item id so that ``all`` can merge the parsers."""
    parser.add_argument(
        "--s11-counts",
        type=_s11_counts,
        default=S11_DEFAULT_COUNTS,
        help="S11: learner branch counts of the batch pushes, e.g. 1,5,10,25,50 (empty skips)",
    )
    parser.add_argument(
        "--s11-interval",
        type=_bounded_float("--s11-interval", 0.0, 3600.0),
        default=S11_MIN_INTERVAL_S,
        help="S11: seconds between requests; values below 1 are raised to 1",
    )
    parser.add_argument(
        "--s11-repeats",
        type=_bounded_int("--s11-repeats", 1, S11_MAX_REPEATS),
        default=1,
        help="S11: batch pushes per N (each with new commits)",
    )
    parser.add_argument(
        "--s11-max-requests",
        type=_bounded_int("--s11-max-requests", 10, 5000),
        default=S11_DEFAULT_MAX_REQUESTS,
        help="S11: hard cap of requests (API calls and network git commands)",
    )
    parser.add_argument(
        "--s11-wait-after-limit",
        action="store_true",
        default=False,
        help="S11: wait once after a rate limit and retry (default: stop at once)",
    )
    parser.add_argument(
        "--s11-wait-max",
        type=_bounded_float("--s11-wait-max", 1.0, 3600.0),
        default=S11_DEFAULT_WAIT_MAX_S,
        help="S11: longest wait in seconds when --s11-wait-after-limit is given",
    )
    parser.add_argument(
        "--k6-kinds",
        type=_k6_kinds,
        default=K6_KINDS,
        help=f"K6: kinds to probe, from {','.join(K6_KINDS)}",
    )
    parser.add_argument(
        "--k6-max-per-kind",
        type=_bounded_int("--k6-max-per-kind", 1, K6_MAX_PER_KIND),
        default=K6_DEFAULT_MAX_PER_KIND,
        help="K6: most requests of one kind",
    )
    parser.add_argument(
        "--k6-max-requests",
        type=_bounded_int("--k6-max-requests", 10, 5000),
        default=K6_DEFAULT_MAX_REQUESTS,
        help="K6: hard cap of all requests including setup, polls and network git commands",
    )
    parser.add_argument(
        "--k6-interval",
        type=_bounded_float("--k6-interval", 0.0, 3600.0),
        default=1.0,
        help="K6: seconds between requests (the same for every kind); at least 0.1",
    )
    parser.add_argument(
        "--k6-stop-after-rejections",
        type=_bounded_int("--k6-stop-after-rejections", 1, 50),
        default=K6_DEFAULT_STOP_AFTER,
        help="K6: stop after this many consecutive rejected requests",
    )
    parser.add_argument(
        "--k6-recovery-wait",
        type=_bounded_float("--k6-recovery-wait", 0.0, 7200.0),
        default=K6_DEFAULT_RECOVERY_WAIT_S,
        help="K6: after a rejection, poll a read for at most this many seconds (0 = do not wait)",
    )
    parser.add_argument(
        "--k6-poll-interval",
        type=_bounded_float("--k6-poll-interval", 1.0, 600.0),
        default=K6_DEFAULT_POLL_INTERVAL_S,
        help="K6: seconds between recovery polls",
    )
    parser.add_argument(
        "--k6-push-counts",
        type=_k6_push_counts,
        default=K6_DEFAULT_PUSH_COUNTS,
        help="K6: branch counts of the git push measurement (empty skips)",
    )
    parser.add_argument(
        "--k6-mixed-total",
        type=_bounded_int("--k6-mixed-total", 0, 2 * K6_MAX_PER_KIND),
        default=K6_DEFAULT_MIXED_TOTAL,
        help="K6: requests of the blob/commit mix (0 skips)",
    )


def _opt(cfg: SpikeConfig, name: str, default: Any) -> Any:
    value = cfg.options.get(name)
    return default if value is None else value


# --------------------------------------------------------------------------------------------
# Rate limit helpers
# --------------------------------------------------------------------------------------------


def retry_after_seconds(headers: dict[str, str]) -> float | None:
    """The ``retry-after`` header as seconds, or None when absent or not a number."""
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None


def is_rate_limited(response: HttpResponse) -> bool:
    """True for 429, and for a 403 that carries a rate limit signal (not a permission error)."""
    if response.status == 429:
        return True
    if response.status != 403:
        return False
    if "retry-after" in response.headers:
        return True
    if response.headers.get("x-ratelimit-remaining") == "0":
        return True
    message = (response.message() or "").lower()
    return "rate limit" in message or "abuse" in message


def window_guess(retry_after: float | None, message: str | None) -> str:
    """A rough guess whether a limit is per minute or per hour. It is a hint, not a fact."""
    text = (message or "").lower()
    if "per hour" in text or "hourly" in text:
        return "hour"
    if "per minute" in text:
        return "minute"
    if retry_after is None:
        return "unknown"
    return "minute" if retry_after <= 120 else "hour"


def classify_git_failure(result: CommandResult) -> dict[str, Any]:
    """Describe a failed network git command. git hides the response headers, so there is no
    ``Retry-After`` here; ``reason`` is ``rate_limit``, ``rate_limit_probable`` (a bare 403 or
    429), ``rejected`` (non fast-forward) or ``other``."""
    text = result.stderr or ""
    low = text.lower()
    match = re.search(r"returned error: (\d{3})", text) or re.search(r"\bHTTP (\d{3})\b", text)
    status = int(match.group(1)) if match else None
    permission = any(word in low for word in ("permission", "denied", "not allowed", "protected"))
    if "rate limit" in low or "abuse" in low:
        reason = "rate_limit"
    elif status == 429:
        reason = "rate_limit_probable"
    elif status == 403 and not permission:
        reason = "rate_limit_probable"
    elif "rejected" in low or "non-fast-forward" in low or "fetch first" in low:
        reason = "rejected"
    else:
        reason = "other"
    return {
        "returncode": result.returncode,
        "http_status": status,
        "reason": reason,
        "first_line": _first_line(text),
        "retry_after_s": None,
        "note": "git does not show response headers, so Retry-After is unknown",
    }


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:200]
    return ""


def _rejection_line(text: str) -> str:
    for line in text.splitlines():
        low = line.lower()
        if "rejected" in low or low.startswith(("error:", "fatal:")):
            return line.strip()[:200]
    return _first_line(text)


def _limit_reason(info: dict[str, Any]) -> bool:
    return info["reason"] in ("rate_limit", "rate_limit_probable")


# --------------------------------------------------------------------------------------------
# Shared machinery: budget, pacer, request log, token holder
# --------------------------------------------------------------------------------------------


class BudgetExhausted(core.SpikeError):
    """The hard cap of requests was reached."""


@dataclass
class Budget:
    limit: int
    used: int = 0

    def take(self) -> None:
        if self.used >= self.limit:
            raise BudgetExhausted(f"the request cap of {self.limit} is used up")
        self.used += 1


class Pacer:
    """Keep at least ``interval`` seconds between the starts of two requests."""

    def __init__(self, ctx: RunContext, interval: float) -> None:
        self._ctx = ctx
        self.interval = interval
        self._last: float | None = None
        self.min_gap: float | None = None

    def wait(self) -> None:
        now = self._ctx.now()
        if self._last is not None:
            gap = now - self._last
            if gap < self.interval:
                self._ctx.sleep(self.interval - gap)
                now = self._ctx.now()
                gap = now - self._last
            self.min_gap = gap if self.min_gap is None else min(self.min_gap, gap)
        self._last = now


class RequestLog:
    """Times of the REST requests, to count accepted content-generating ones per window."""

    def __init__(self, now: Callable[[], float]) -> None:
        self._now = now
        self.entries: list[tuple[float, str, bool, bool]] = []

    def record(self, kind: str, *, content: bool, accepted: bool) -> None:
        self.entries.append((self._now(), kind, content, accepted))

    def accepted_content(self, window_s: float) -> int:
        cutoff = self._now() - window_s
        return sum(1 for t, _, content, ok in self.entries if content and ok and t >= cutoff)

    def accepted_content_total(self) -> int:
        return sum(1 for _, _, content, ok in self.entries if content and ok)


def _parse_iso(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class TokenHolder:
    """The installation token: from ``--secret-env installation-token=...`` or minted, and
    minted again shortly before it expires (about one hour)."""

    def __init__(self, ctx: RunContext, before_mint: Callable[[], None]) -> None:
        self._ctx = ctx
        self._before_mint = before_mint
        self._token: str | None = None
        self._expires: float | None = None
        self.from_secret = TOKEN_SECRET_NAME in ctx.cfg.secrets
        self.mints = 0
        self.info: dict[str, Any] = {}

    def get(self) -> str:
        if self._token is not None and not self._expiring():
            return self._token
        return self._acquire()

    def _expiring(self) -> bool:
        if self.from_secret or self._expires is None:
            return False
        return self._expires - self._ctx.now() < TOKEN_REFRESH_MARGIN_S

    def _acquire(self) -> str:
        if self.from_secret:
            self._token = self._ctx.secret(TOKEN_SECRET_NAME)
            self.info = {"source": "secret"}
            return self._token
        self._before_mint()
        minted = self._ctx.installation_token()
        self.mints += 1
        self._token = minted.token
        self._expires = _parse_iso(minted.expires_at)
        self.info = {
            "source": "minted",
            "expires_at": minted.expires_at,
            "permissions": minted.permissions,
            "repository_selection": minted.repository_selection,
        }
        return self._token


Sender = Callable[[int], tuple[str, str, str, Any]]


class _Stop(Exception):
    """Stop the item after the step that explains why was recorded."""

    def __init__(self, reason: str, *, limited: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.limited = limited


def _body(response: HttpResponse) -> dict[str, Any]:
    return response.body if isinstance(response.body, dict) else {}


def _sha(response: HttpResponse) -> str:
    sha = _body(response).get("sha")
    return sha if isinstance(sha, str) else ""


class _Base:
    """What S11 and K6 share: paced API calls, network git commands and step recording."""

    def __init__(
        self, cfg: SpikeConfig, ctx: RunContext, item: str, *, interval: float, max_requests: int
    ) -> None:
        self.cfg = cfg
        self.ctx = ctx
        self.result = EvidenceResult(item=item.upper())
        self.pacer = Pacer(ctx, interval)
        self.budget = Budget(max_requests)
        self.log = RequestLog(ctx.now)
        self.tokens = TokenHolder(ctx, self._before_mint)
        self.client = ctx.api_client()
        self.repo_path = f"/repos/{cfg.repo}"
        self.notes: list[str] = []

    def _before_mint(self) -> None:
        self.budget.take()
        self.pacer.wait()

    # -- HTTP ---------------------------------------------------------------------------------

    def call(
        self, method: str, target: str, *, kind: str, body: Any = None, content: bool | None = None
    ) -> HttpResponse:
        """One paced, counted API request. Rejections are answers, not exceptions."""
        token = self.tokens.get()
        self.budget.take()
        self.pacer.wait()
        response = self.client.request(method, target, json_body=body, token=token)
        is_content = method != "GET" if content is None else content
        self.log.record(kind, content=is_content, accepted=not is_rate_limited(response))
        return response

    def check(
        self,
        name: str,
        response: HttpResponse,
        method: str,
        *,
        expect: int | Sequence[int],
        extract: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        judged: bool = True,
    ) -> HttpResponse:
        """Record an answer. An unexpected status is recorded and raises :class:`_Stop`.

        ``judged=False`` is for set-up calls: neither their success nor their failure says
        anything about the contract, so the step gets ``ok=None``.
        """
        wanted = (expect,) if isinstance(expect, int) else tuple(expect)
        good = response.status in wanted
        limited = is_rate_limited(response)
        observed: dict[str, Any] = extract(_body(response)) if good and extract else {}
        if not good:
            observed["message"] = response.message()
        if limited:
            observed["rate_limited"] = True
            observed["retry_after_s"] = retry_after_seconds(response.headers)
        verdict: bool | None = None
        if judged:
            verdict = good
        self.result.add_response(
            name,
            response,
            method=method,
            observed=observed,
            expected={"status": list(wanted)},
            ok=verdict,
        )
        if not good:
            raise _Stop(f"{name}: status {response.status}", limited=limited)
        return response

    def get_ref(self, branch: str, name: str, *, judged: bool = False) -> str:
        response = self.call("GET", f"{self.repo_path}/git/ref/heads/{branch}", kind="read")
        self.check(
            name,
            response,
            "GET",
            expect=200,
            extract=lambda body: {"sha": (body.get("object") or {}).get("sha")},
            judged=judged,
        )
        sha = (_body(response).get("object") or {}).get("sha")
        if not isinstance(sha, str) or not sha:
            raise _Stop(f"{name}: no sha in the answer")
        return sha

    def snapshot(self, label: str) -> dict[str, Any] | None:
        """``GET /rate_limit``; records ``resources.core``. Never raises on a bad answer."""
        response = self.call("GET", "/rate_limit", kind="meta")
        resources = _body(response).get("resources")
        limits = (resources or {}).get("core") if isinstance(resources, dict) else None
        observed: dict[str, Any] = {"label": label}
        if isinstance(limits, dict):
            observed["core"] = {k: limits.get(k) for k in ("limit", "remaining", "used", "reset")}
        elif not response.ok:
            observed["message"] = response.message()
        self.result.add_response(
            f"GET /rate_limit ({label})",
            response,
            method="GET",
            observed=observed,
            expected={"status": [200]},
            ok=None,
        )
        return observed.get("core")

    def begin(self) -> None:
        """Obtain the token and record where it came from (never the token itself)."""
        token = self.tokens.get()
        info = dict(self.tokens.info)
        info["token_masked"] = core.mask_token(token)
        if self.tokens.from_secret:
            self.result.add_step(
                "installation token from --secret-env/--secret-file",
                method="LOCAL",
                url="installation-token",
                observed=info,
                ok=None,
            )
        else:
            self.result.add_step(
                "mint an installation token",
                method="POST",
                url=f"{self.cfg.api_base}/app/installations/{self.cfg.installation_id}/access_tokens",
                status=201,
                observed=info,
                expected={"status": 201},
                ok=None,
            )

    # -- git ----------------------------------------------------------------------------------

    def git_net(self, args: Sequence[str], *, cwd: Path | None) -> CommandResult:
        """A network git command: paced, counted, and the token goes through the environment."""
        token = self.tokens.get()
        self.budget.take()
        self.pacer.wait()
        done = self.ctx.git(list(args), cwd=cwd, token=token)
        self.log.record("git", content=False, accepted=done.ok)
        return done

    def local_ok(self, args: Sequence[str], *, cwd: Path | None) -> CommandResult:
        """A local git command that must succeed."""
        done = self.ctx.git(list(args), cwd=cwd)
        if not done.ok:
            raise core.SpikeError(f"git {args[0]} failed: {_first_line(done.stderr)}")
        return done

    def git_step(
        self,
        name: str,
        text: str,
        done: CommandResult,
        *,
        ok: bool | None,
        expected: Any = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        observed: dict[str, Any] = {
            "returncode": done.returncode,
            "first_line": _first_line(done.stderr or done.stdout),
            "elapsed_s": round(done.elapsed_s, 3),
            "at": iso_utc(self.ctx.now()),
        }
        if not done.ok:
            # The whole message (not only the first line) is what the contract asks to keep.
            observed["error_message"] = (done.stderr or done.stdout).strip()[:1500]
        observed.update(extra or {})
        self.result.add_step(
            name, method="GIT", url=text, observed=observed, expected=expected, ok=ok
        )

    def clone(self, prefix: str, name: str) -> Path:
        """Clone the repository (no credentials in the URL) into a new 0700 work directory."""
        destination = self.ctx.work_dir(prefix) / "work"
        done = self.git_net(["clone", "--quiet", self.cfg.repo_git_url, str(destination)], cwd=None)
        info = classify_git_failure(done) if not done.ok else {}
        self.git_step(
            name,
            "git clone",
            done,
            ok=None,
            expected={"returncode": 0},
        )
        if not done.ok:
            raise _Stop(f"{name} failed", limited=bool(info) and _limit_reason(info))
        for key, value in (
            ("user.name", BOT_NAME),
            ("user.email", BOT_EMAIL),
            ("commit.gpgsign", "false"),
        ):
            self.local_ok(["config", key, value], cwd=destination)
        return destination

    def commit_branch(
        self, work: Path, branch: str, rel_path: str, line: str, *, start: str = "origin/main"
    ) -> None:
        """Create or reset ``branch`` at ``start`` and add one commit that appends ``line``."""
        self.local_ok(["checkout", "-q", "--no-track", "-B", branch, start], cwd=work)
        target = work / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as stream:
            stream.write(line)
        self.local_ok(["add", "-A"], cwd=work)
        self.local_ok(["commit", "-q", "-m", f"spike: {branch}"], cwd=work)

    def rev(self, work: Path, name: str) -> str:
        return self.local_ok(["rev-parse", name], cwd=work).stdout.strip()

    def finish_notes(self) -> str:
        return " ".join(self.notes)


# --------------------------------------------------------------------------------------------
# S11
# --------------------------------------------------------------------------------------------


class _S11(_Base):
    def __init__(self, cfg: SpikeConfig, ctx: RunContext) -> None:
        interval = max(S11_MIN_INTERVAL_S, float(_opt(cfg, "s11_interval", S11_MIN_INTERVAL_S)))
        super().__init__(
            cfg,
            ctx,
            "s11",
            interval=interval,
            max_requests=int(_opt(cfg, "s11_max_requests", S11_DEFAULT_MAX_REQUESTS)),
        )
        self.counts = _s11_counts(_opt(cfg, "s11_counts", S11_DEFAULT_COUNTS))
        self.repeats = int(_opt(cfg, "s11_repeats", 1))
        self.wait_after_limit = bool(_opt(cfg, "s11_wait_after_limit", False))
        self.wait_max = float(_opt(cfg, "s11_wait_max", S11_DEFAULT_WAIT_MAX_S))
        self.waits = 0
        self.batches: list[dict[str, Any]] = []
        self.first_rate_limit_n: int | None = None
        self.work: Path | None = None
        self.main_at_start = ""
        self.completed = False
        self.completed_batches = False
        if float(_opt(cfg, "s11_interval", S11_MIN_INTERVAL_S)) < S11_MIN_INTERVAL_S:
            self.notes.append("The interval was raised to the minimum of 1 second.")

    # -- helpers ------------------------------------------------------------------------------

    def maybe_wait(self, retry_after: float | None, label: str) -> bool:
        """Wait once after a rate limit, only when the option was given."""
        if not self.wait_after_limit or self.waits >= 1:
            return False
        wanted = retry_after if retry_after else DEFAULT_LIMIT_WAIT_S
        seconds = min(wanted, self.wait_max)
        self.result.add_step(
            f"wait after a rate limit ({label})",
            method="LOCAL",
            url="sleep",
            observed={
                "waited_s": seconds,
                "retry_after_s": retry_after,
                "wait_max_s": self.wait_max,
            },
            ok=None,
        )
        self.ctx.sleep(seconds)
        self.waits += 1
        return True

    def api(self, method: str, target: str, *, kind: str, body: Any = None) -> HttpResponse:
        response = self.call(method, target, kind=kind, body=body)
        if is_rate_limited(response) and self.maybe_wait(
            retry_after_seconds(response.headers), f"{method} {kind}"
        ):
            response = self.call(method, target, kind=kind, body=body)
        return response

    def api_commit(self, learner: str, base_sha: str, line: str) -> str:
        """blob, tree, commit and ref of ``learner/<learner>`` through the Git Data API."""
        repo = self.repo_path
        commit_info = self.api("GET", f"{repo}/git/commits/{base_sha}", kind="read")
        self.check(
            f"GET git/commits/<main tip> ({learner})",
            commit_info,
            "GET",
            expect=200,
            extract=lambda body: {"tree_sha": (body.get("tree") or {}).get("sha")},
            judged=False,
        )
        tree_sha = (_body(commit_info).get("tree") or {}).get("sha")
        if not isinstance(tree_sha, str):
            raise _Stop("the main commit has no tree sha")

        blob = self.api(
            "POST", f"{repo}/git/blobs", kind="blob", body={"content": line, "encoding": "utf-8"}
        )
        self.check(f"POST git/blobs ({learner})", blob, "POST", expect=201)

        path = f"learners/{learner}/events/d-spike/2026-12.jsonl"
        entry = {"path": path, "mode": "100644", "type": "blob", "sha": _sha(blob)}
        tree = self.api(
            "POST",
            f"{repo}/git/trees",
            kind="tree",
            body={"base_tree": tree_sha, "tree": [entry]},
        )
        self.check(f"POST git/trees ({learner})", tree, "POST", expect=201)

        commit = self.api(
            "POST",
            f"{repo}/git/commits",
            kind="commit",
            body={"message": f"spike: {learner}", "tree": _sha(tree), "parents": [base_sha]},
        )

        def commit_view(body: dict[str, Any]) -> dict[str, Any]:
            parents = [p.get("sha") for p in body.get("parents") or [] if isinstance(p, dict)]
            return {
                "author_name": (body.get("author") or {}).get("name"),
                "committer_name": (body.get("committer") or {}).get("name"),
                "parent_is_main_tip": parents == [base_sha],
            }

        self.check(
            f"POST git/commits ({learner})",
            commit,
            "POST",
            expect=201,
            extract=commit_view,
        )
        commit_sha = _sha(commit)

        ref_name = f"refs/heads/learner/{learner}"
        created = self.api(
            "POST", f"{repo}/git/refs", kind="ref", body={"ref": ref_name, "sha": commit_sha}
        )
        if created.status == 422:
            self.result.add_response(
                f"POST git/refs ({learner}): exists, updating",
                created,
                method="POST",
                observed={"message": created.message()},
                expected={"status": [201]},
                ok=None,
            )
            updated = self.api(
                "PATCH",
                f"{repo}/git/refs/heads/learner/{learner}",
                kind="ref",
                body={"sha": commit_sha, "force": True},
            )
            self.check(f"PATCH git/refs/heads/learner/{learner}", updated, "PATCH", expect=200)
        else:
            self.check(f"POST git/refs ({learner})", created, "POST", expect=201)
        return commit_sha

    def fetch(self, work: Path, name: str) -> None:
        done = self.git_net(["fetch", "--quiet", "origin"], cwd=work)
        info = classify_git_failure(done) if not done.ok else {}
        self.git_step(name, "git fetch origin", done, ok=None)
        if not done.ok:
            raise _Stop(f"{name} failed", limited=bool(info) and _limit_reason(info))

    def merge_into_main(self, work: Path, learner: str, label: str) -> None:
        self.local_ok(["checkout", "-q", "-B", "main", "origin/main"], cwd=work)
        done = self.ctx.git(
            ["merge", "--no-ff", "-m", f"spike: merge {learner}", f"origin/learner/{learner}"],
            cwd=work,
        )
        self.git_step(
            f"git merge --no-ff learner/{learner} ({label})",
            "git merge --no-ff",
            done,
            ok=done.ok,
            expected={"returncode": 0},
        )
        if not done.ok:
            raise _Stop("the merge failed")

    def push_main(self, work: Path, name: str) -> CommandResult:
        return self.git_net(["push", "origin", "main"], cwd=work)

    def verify_history(self, work: Path, ancestors: dict[str, str], label: str) -> None:
        self.fetch(work, f"git fetch origin ({label})")
        new_main = self.rev(work, "origin/main")
        parents = self.local_ok(["rev-list", "--parents", "-n", "1", new_main], cwd=work)
        parent_count = len(parents.stdout.split()) - 1
        flags = {}
        for name, sha in ancestors.items():
            check = self.ctx.git(["merge-base", "--is-ancestor", sha, new_main], cwd=work)
            flags[name] = check.returncode == 0
        graph = self.ctx.git(["log", "--oneline", "--graph", "-5", new_main], cwd=work)
        self.result.add_step(
            f"main history is kept ({label})",
            method="LOCAL",
            url="git merge-base --is-ancestor",
            observed={
                "ancestors": flags,
                "merge_commit_parents": parent_count,
                "log_graph": graph.stdout.strip().splitlines()[:5],
            },
            expected={"ancestors": "all true", "merge_commit_parents": 2},
            ok=all(flags.values()) and parent_count == 2,
        )

    # -- phases -------------------------------------------------------------------------------

    def setup(self) -> None:
        self.begin()
        self.snapshot("before")
        main_sha = self.get_ref("main", "GET git/ref/heads/main")
        self.work = self.clone("s11", "git clone the temporary repository")
        origin = self.rev(self.work, "origin/main")
        self.result.add_step(
            "the clone starts at the main tip of the API",
            method="LOCAL",
            url="git rev-parse origin/main",
            observed={"same": origin == main_sha},
            ok=None,
        )
        self.main_at_start = origin

    def phase_a(self) -> None:
        """Commit through the API, merge with --no-ff, push, history kept."""
        assert self.work is not None
        work, old_main = self.work, self.main_at_start
        learner = "spike-1"
        commit_sha = self.api_commit(learner, old_main, '{"t":"rev","n":1}\n')
        self.fetch(work, "git fetch origin (learner 1)")
        seen = self.rev(work, f"origin/learner/{learner}")
        self.result.add_step(
            "the learner branch of the API commit reaches the clone",
            method="LOCAL",
            url=f"git rev-parse origin/learner/{learner}",
            observed={"same_as_api_commit": seen == commit_sha},
            expected={"same_as_api_commit": True},
            ok=seen == commit_sha,
        )
        self.merge_into_main(work, learner, "first merge")
        done = self.push_main(work, "main")
        self.git_step(
            "git push origin main (merge of learner 1)",
            "git push origin main",
            done,
            ok=done.ok,
            expected={"returncode": 0},
        )
        if not done.ok:
            raise _Stop("push of main failed", limited=_limit_reason(classify_git_failure(done)))
        self.verify_history(work, {"old main tip": old_main}, "after the first merge")

    def phase_b(self) -> None:
        """A stale push is rejected; fetch, merge again, push succeeds."""
        assert self.work is not None
        work = self.work
        learner = "spike-2"
        self.fetch(work, "git fetch origin (before the rejection test)")
        self.local_ok(["checkout", "-q", "-B", "main", "origin/main"], cwd=work)
        tip_one = self.rev(work, "HEAD")
        self.api_commit(learner, tip_one, '{"t":"rev","n":2}\n')
        self.fetch(work, "git fetch origin (learner 2)")
        self.merge_into_main(work, learner, "will be rejected")

        other = self.clone("s11-other", "git clone (a second writer)")
        self.commit_branch(other, "main", "others/second-writer.txt", "moved first\n", start="main")
        pushed = self.git_net(["push", "origin", "main"], cwd=other)
        self.git_step(
            "the second writer moves main first",
            "git push origin main",
            pushed,
            ok=None,
            expected={"returncode": 0},
        )
        if not pushed.ok:
            raise _Stop("the second writer could not push")
        tip_two = self.rev(other, "HEAD")

        stale = self.push_main(work, "main")
        info = classify_git_failure(stale)
        refused = (not stale.ok) and info["reason"] == "rejected"
        self.git_step(
            "git push origin main is rejected (main moved)",
            "git push origin main",
            stale,
            ok=refused,
            expected={"returncode": "non-zero", "reason": "rejected"},
            extra={
                "reason": info["reason"],
                "rejection_line": _rejection_line(stale.stderr),
            },
        )
        if not refused:
            raise _Stop("the stale push was not rejected", limited=_limit_reason(info))

        self.fetch(work, "git fetch origin (after the rejection)")
        self.merge_into_main(work, learner, "again after fetch")
        retry = self.push_main(work, "main")
        self.git_step(
            "git push origin main after fetch and a new merge",
            "git push origin main",
            retry,
            ok=retry.ok,
            expected={"returncode": 0},
        )
        if not retry.ok:
            raise _Stop(
                "the retried push failed", limited=_limit_reason(classify_git_failure(retry))
            )
        self.verify_history(
            work,
            {"main before learner 2": tip_one, "main moved by the second writer": tip_two},
            "after the retried merge",
        )

    def push_batch(self, work: Path, branches: Sequence[str]) -> CommandResult:
        return self.git_net(["push", "--force", "origin", *branches], cwd=work)

    def phase_c(self) -> None:
        """Batch pushes with a growing number of learner branches."""
        assert self.work is not None
        work = self.work
        if not self.counts:
            self.notes.append("Part (b) was skipped because --s11-counts is empty.")
            return
        self.fetch(work, "git fetch origin (before the batches)")
        self.snapshot("before the batch pushes")
        for n in self.counts:
            summary = {"n": n, "pushes": 0, "failures": 0, "seconds": 0.0}
            self.batches.append(summary)
            for round_no in range(1, self.repeats + 1):
                branches = []
                for i in range(1, n + 1):
                    branch = f"learner/spike-batch-{i}"
                    line = f'{{"t":"rev","n":{round_no * 1000 + i}}}\n'
                    rel = f"learners/spike-batch-{i}/events/d-spike/2026-12.jsonl"
                    self.commit_branch(work, branch, rel, line)
                    branches.append(branch)
                if not self.push_round(work, branches, n, round_no, summary):
                    return
        self.snapshot("after the batch pushes")
        self.completed_batches = True

    def push_round(
        self, work: Path, branches: list[str], n: int, round_no: int, summary: dict[str, Any]
    ) -> bool:
        """One batch push, with the optional single wait. False when the run must stop."""
        name = f"git push --force origin <{n} learner branches> (round {round_no})"
        text = f"git push --force origin <{n} branches>"
        done = self.push_batch(work, branches)
        summary["pushes"] += 1
        summary["seconds"] = round(summary["seconds"] + done.elapsed_s, 3)
        if done.ok:
            self.git_step(name, text, done, ok=True, expected={"returncode": 0}, extra={"n": n})
            return True
        summary["failures"] += 1
        info = classify_git_failure(done)
        limited = _limit_reason(info)
        if limited and self.first_rate_limit_n is None:
            self.first_rate_limit_n = n
        self.git_step(
            name + (": rate limit reached" if limited else ": failed"),
            text,
            done,
            ok=False,
            expected={"returncode": 0},
            extra={"n": n, "reason": info["reason"], "http_status": info["http_status"]},
        )
        if limited:
            self.result.add_step(
                "retry-after is unknown for a git push",
                method="LOCAL",
                url="git",
                observed={"note": info["note"], "first_line": info["first_line"]},
                ok=None,
            )
            self.snapshot("after the rate limit")
            if self.maybe_wait(None, f"batch push N={n}"):
                again = self.push_batch(work, branches)
                summary["pushes"] += 1
                self.git_step(
                    name + ": retry after the wait",
                    text,
                    again,
                    ok=None,
                    expected={"returncode": 0},
                    extra={"n": n, "succeeded": again.ok},
                )
                if again.ok:
                    return True
        self.notes.append(
            f"The batch push stopped at N={n}"
            + (" (rate limit)." if limited else f" ({info['reason']}).")
        )
        return False

    # -- run ----------------------------------------------------------------------------------

    def run(self) -> EvidenceResult:
        try:
            self.setup()
            self.phase_a()
            self.phase_b()
            self.phase_c()
            self.completed = not self.counts or self.completed_batches
        except _Stop as stop:
            self.notes.append(f"Stopped: {stop.reason}.")
        except BudgetExhausted as exc:
            self.notes.append(f"Stopped: {exc}.")
            self.result.add_step(
                "request cap reached",
                method="LOCAL",
                url="budget",
                observed={"cap": self.budget.limit},
                ok=None,
            )
        except core.SpikeError as exc:
            self.notes.append(f"Stopped by an error: {type(exc).__name__}.")
            self.result.add_step(
                "the run stopped with an error",
                method="LOCAL",
                url="error",
                observed={"error": f"{type(exc).__name__}: {core.redact_text(str(exc))}"},
                ok=None,
            )
        self.summarize()
        return self.result

    def summarize(self) -> None:
        gap = self.pacer.min_gap
        if self.batches or self.first_rate_limit_n is not None:
            self.result.add_step(
                "S11 (b) summary: batch pushes by learner count",
                method="LOCAL",
                url="summary",
                observed={
                    "batches": self.batches,
                    "first_rate_limit_n": self.first_rate_limit_n,
                    "requests_sent": self.budget.used,
                    "min_request_gap_s": None if gap is None else round(gap, 3),
                    "interval_s": self.pacer.interval,
                    "token_mints": self.tokens.mints,
                },
                expected={"first_rate_limit_n": None},
                ok=self.first_rate_limit_n is None and self.completed,
            )
        self.result.notes = (
            "S11: commit through the API, --no-ff merge and push, rejection and recovery, "
            "then batch pushes of several learner branches. "
            "The 5 minute runs per flush interval of the contract are not repeated here; "
            "use --s11-repeats and --s11-interval for a short series. " + self.finish_notes()
        ).strip()
        self.result.finish()
        if self.result.verdict_suggestion == CONFIRMED and not self.completed:
            self.result.verdict_suggestion = UNCONFIRMED
            self.result.notes += " The run did not reach its end, so nothing is confirmed."
        if not self.counts and self.result.verdict_suggestion == CONFIRMED:
            self.result.verdict_suggestion = UNCONFIRMED


def run_s11(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    """Run S11 (see the module docstring)."""
    core.require_safe_to_run(cfg)
    return _S11(cfg, ctx).run()


def describe_s11() -> str:
    lines = [
        "S11. 설치 토큰 commit과 main 병합, secondary rate limit",
        "토큰: --secret-env installation-token=ENVVAR 로 주면 그 토큰을 쓰고,",
        "없으면 App 개인 키로 설치 토큰을 발급합니다.",
        "(가) 기능 확인",
        "  1. POST /app/installations/{id}/access_tokens (토큰이 없을 때만), GET /rate_limit",
        "  2. GET /repos/{repo}/git/ref/heads/main, git clone (토큰은 환경 변수로만 전달)",
        "  3. GET git/commits/{main tip}, POST git/blobs, POST git/trees, POST git/commits,",
        "     POST git/refs (learner/spike-1, 있으면 PATCH git/refs)",
        "  4. git fetch, git merge --no-ff, git push origin main,",
        "     이전 main tip이 새 main의 조상인지 확인",
        "  5. 거절 시험: learner/spike-2를 같은 방식으로 만들고,",
        "     두 번째 clone이 main을 먼저 push한 뒤 원래 clone의 push가 거절되는지,",
        "     fetch와 병합을 다시 하면 성공하는지 확인",
        "(나) 학습자 수별 배치 push",
        "  --s11-counts(기본 1,5,10,25,50)의 N마다 learner/spike-batch-<i> 브랜치 N개에",
        "  commit을 만들고",
        "  git push --force origin <브랜치들> 한 번으로 올립니다.",
        "  모든 요청(API 호출과 네트워크 git 명령) 사이에 --s11-interval 초(최소 1초)를 둡니다.",
        "  처음 403/429(또는 git push 실패)에서 즉시 멈추고 그 N과 상태를 기록합니다.",
        "  Retry-After만큼 기다리지 않습니다.",
        "  --s11-wait-after-limit을 주면 한 번만 기다리고 다시 시도합니다.",
        "  요청 수 상한은 --s11-max-requests(기본 400)입니다.",
        "임시 리포(SPIKE_REPO)에만 요청합니다. --run과 안전 가드가 필요합니다.",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# K6
# --------------------------------------------------------------------------------------------


@dataclass
class _Outcome:
    kind: str
    total: int
    method: str = "POST"
    sent: int = 0
    passed: int = 0
    nothing_to_merge: int = 0
    result: str = "passed_all"
    first_hit: HttpResponse | None = None
    last: HttpResponse | None = None
    error: HttpResponse | None = None
    started: float = 0.0
    hit_at: float = 0.0
    recovered_after_s: float | None = None
    by_kind: Counter = field(default_factory=Counter)
    accepted_60: int = 0
    accepted_3600: int = 0


class _K6(_Base):
    def __init__(self, cfg: SpikeConfig, ctx: RunContext) -> None:
        interval = max(K6_MIN_INTERVAL_S, float(_opt(cfg, "k6_interval", 1.0)))
        super().__init__(
            cfg,
            ctx,
            "k6",
            interval=interval,
            max_requests=int(_opt(cfg, "k6_max_requests", K6_DEFAULT_MAX_REQUESTS)),
        )
        self.kinds = _k6_kinds(_opt(cfg, "k6_kinds", K6_KINDS))
        self.max_per_kind = int(_opt(cfg, "k6_max_per_kind", K6_DEFAULT_MAX_PER_KIND))
        self.stop_after = int(_opt(cfg, "k6_stop_after_rejections", K6_DEFAULT_STOP_AFTER))
        self.recovery_wait = float(_opt(cfg, "k6_recovery_wait", K6_DEFAULT_RECOVERY_WAIT_S))
        self.poll_interval = float(_opt(cfg, "k6_poll_interval", K6_DEFAULT_POLL_INTERVAL_S))
        self.push_counts = _k6_push_counts(_opt(cfg, "k6_push_counts", K6_DEFAULT_PUSH_COUNTS))
        self.mixed_total = int(_opt(cfg, "k6_mixed_total", K6_DEFAULT_MIXED_TOTAL))
        if float(_opt(cfg, "k6_interval", 1.0)) < K6_MIN_INTERVAL_S:
            self.notes.append("The interval was raised to the minimum of 0.1 second.")
        self.run_id = str(int(ctx.now()))
        self.consecutive = 0
        self.halt: str | None = None
        self.outcomes: dict[str, bool | None] = {}
        self.push_flags: list[bool | None] = []
        self.work: Path | None = None
        self.base_sha = ""
        self.tree_sha = ""
        self.blob_sha = ""
        self.commit_sha = ""
        self.heads = 0
        self.summary: dict[str, Any] = {}
        self.ref_ready = False
        self.merge_ready = False

    # -- preparation (each helper makes the objects a kind needs, once) -----------------------

    def _prep(self, name: str, response: HttpResponse, method: str, expect: Sequence[int]) -> None:
        self.check(f"K6 prepare: {name}", response, method, expect=expect, judged=False)

    def ensure_blob(self) -> str:
        if not self.blob_sha:
            blob = self.call(
                "POST",
                f"{self.repo_path}/git/blobs",
                kind="blob",
                body={"content": f"k6 base {self.run_id}", "encoding": "utf-8"},
            )
            self._prep("blob", blob, "POST", (201,))
            self.blob_sha = _sha(blob)
        return self.blob_sha

    def ensure_commit(self) -> str:
        if not self.commit_sha:
            commit = self.call(
                "POST",
                f"{self.repo_path}/git/commits",
                kind="commit",
                body={
                    "message": f"k6 prepare {self.run_id}",
                    "tree": self.tree_sha,
                    "parents": [self.base_sha],
                },
            )
            self._prep("commit", commit, "POST", (201,))
            self.commit_sha = _sha(commit)
        return self.commit_sha

    def ensure_branch(self, branch: str, sha: str) -> None:
        """Create ``branch`` at ``sha``, or move it there when it already exists."""
        repo = self.repo_path
        created = self.call(
            "POST", f"{repo}/git/refs", kind="ref", body={"ref": f"refs/heads/{branch}", "sha": sha}
        )
        if created.status == 422:
            moved = self.call(
                "PATCH",
                f"{repo}/git/refs/heads/{branch}",
                kind="ref",
                body={"sha": sha, "force": True},
            )
            self._prep(f"move branch {branch}", moved, "PATCH", (200,))
        else:
            self._prep(f"create branch {branch}", created, "POST", (201,))

    def ensure_ref_target(self) -> None:
        if not self.ref_ready:
            self.ensure_commit()
            self.ensure_branch("k6-spike", self.base_sha)
            self.ref_ready = True

    def ensure_merge_heads(self) -> None:
        """Make ``k6-head-<i>`` branches with one batch push, and ``k6-base`` through the API."""
        if self.merge_ready:
            return
        work = self.ensure_work()
        names = []
        for i in range(1, self.max_per_kind + 1):
            name = f"k6-head-{i}"
            self.commit_branch(work, name, f"k6/head-{i}.txt", f"k6 {self.run_id} {i}\n")
            names.append(name)
        done = self.git_net(["push", "--force", "origin", *names], cwd=work)
        info = classify_git_failure(done) if not done.ok else {}
        self.git_step(
            f"K6 prepare: push {len(names)} head branches for merge requests",
            f"git push --force origin <{len(names)} branches>",
            done,
            ok=None,
            expected={"returncode": 0},
        )
        if not done.ok:
            raise _Stop("the head branches could not be pushed", limited=_limit_reason(info))
        self.heads = len(names)
        self.ensure_branch("k6-base", self.base_sha)
        self.merge_ready = True

    def ensure_work(self) -> Path:
        if self.work is None:
            self.work = self.clone("k6", "K6 prepare: git clone")
        return self.work

    # -- request builders ---------------------------------------------------------------------

    def sender(self, kind: str) -> Sender:
        """Return ``i -> (kind, method, path, body)``; builds what the kind needs first."""
        repo = self.repo_path
        if kind == "blob":
            return lambda i: (
                "blob",
                "POST",
                f"{repo}/git/blobs",
                {"content": f"k6 {self.run_id} {i}", "encoding": "utf-8"},
            )
        if kind == "tree":
            blob = self.ensure_blob()
            return lambda i: (
                "tree",
                "POST",
                f"{repo}/git/trees",
                {
                    "base_tree": self.tree_sha,
                    "tree": [
                        {"path": f"k6/t-{i}.txt", "mode": "100644", "type": "blob", "sha": blob}
                    ],
                },
            )
        if kind == "commit":
            return lambda i: (
                "commit",
                "POST",
                f"{repo}/git/commits",
                {"message": f"k6 {i}", "tree": self.tree_sha, "parents": [self.base_sha]},
            )
        if kind == "ref":
            self.ensure_ref_target()
            shas = (self.commit_sha, self.base_sha)
            return lambda i: (
                "ref",
                "PATCH",
                f"{repo}/git/refs/heads/k6-spike",
                {"sha": shas[i % 2], "force": True},
            )
        if kind == "merge":
            self.ensure_merge_heads()
            return lambda i: (
                "merge",
                "POST",
                f"{repo}/merges",
                {"base": "k6-base", "head": f"k6-head-{i}", "commit_message": f"k6 merge {i}"},
            )
        return lambda i: ("read", "GET", f"{repo}/git/ref/heads/main", None)

    # -- probing ------------------------------------------------------------------------------

    def probe(self, label: str, total: int, send: Sender) -> _Outcome:
        """Send up to ``total`` requests, one every interval, until the first rejection."""
        out = _Outcome(kind=label, total=total, started=self.ctx.now())
        for i in range(1, total + 1):
            kind, method, target, body = send(i)
            out.method = method
            try:
                response = self.call(method, target, kind=kind, body=body)
            except BudgetExhausted:
                out.result = "budget"
                self.halt = "max_requests"
                return out
            out.sent += 1
            out.last = response
            if is_rate_limited(response):
                out.result = "limited"
                out.first_hit = response
                out.hit_at = self.ctx.now()
                out.accepted_60 = self.log.accepted_content(60)
                out.accepted_3600 = self.log.accepted_content(3600)
                self.consecutive += 1
                return out
            self.consecutive = 0
            if kind == "merge" and response.status == 204:
                out.nothing_to_merge += 1
            elif response.ok:
                out.passed += 1
                out.by_kind[kind] += 1
            else:
                out.result = "error"
                out.error = response
                return out
        return out

    def recover(self, out: _Outcome) -> None:
        """After a rejection, poll one blob (the cheapest content-generating request) until it is
        accepted again. A read would succeed at once and say nothing about the content limit."""
        if self.recovery_wait <= 0 or out.first_hit is None:
            return
        retry_after = retry_after_seconds(out.first_hit.headers)
        deadline = out.hit_at + self.recovery_wait
        first = True
        while True:
            remaining = deadline - self.ctx.now()
            if remaining <= 0:
                self.halt = "not_recovered"
                return
            wait = self.poll_interval
            if first and retry_after:
                wait = max(wait, retry_after)
            first = False
            self.ctx.sleep(min(wait, remaining))
            try:
                poll = self.call(
                    "POST",
                    f"{self.repo_path}/git/blobs",
                    kind="poll",
                    body={"content": f"k6 {self.run_id} poll", "encoding": "utf-8"},
                )
            except BudgetExhausted:
                self.halt = "max_requests"
                return
            if poll.ok:
                out.recovered_after_s = round(self.ctx.now() - out.hit_at, 3)
                self.consecutive = 0
                return

    def record(self, out: _Outcome, *, label: str, content_kind: bool | None) -> None:
        """Add the step of one probe. ``content_kind`` None means the mix (not judged)."""
        observed: dict[str, Any] = {
            "kind": out.kind,
            "result": out.result,
            "requests_sent": out.sent,
            "passed": out.passed,
            "max_requested": out.total,
        }
        if out.kind == "merge" or out.nothing_to_merge:
            observed["nothing_to_merge_204"] = out.nothing_to_merge
        if out.kind == "mixed":
            observed["passed_by_kind"] = dict(out.by_kind)
        hit = out.first_hit
        if hit is not None:
            ra = retry_after_seconds(hit.headers)
            observed.update(
                first_rejection_status=hit.status,
                message=hit.message(),
                retry_after_s=ra,
                accepted_content_requests_last_60s=out.accepted_60,
                accepted_content_requests_last_3600s=out.accepted_3600,
                accepted_content_requests_total=self.log.accepted_content_total(),
                accepted_last_3600s_minus_contract_500=out.accepted_3600 - CONTRACT_HOURLY_LIMIT,
                window_guess=window_guess(ra, hit.message()),
                seconds_until_rejection=round(out.hit_at - out.started, 3),
                recovered_after_s=out.recovered_after_s,
            )
        if out.error is not None:
            observed.update(error_status=out.error.status, message=out.error.message())
        ok: bool | None = None
        if content_kind is True and out.result == "limited":
            ok = True
        elif content_kind is False and out.result == "passed_all":
            ok = True
        elif content_kind is False and out.result == "limited":
            ok = False
        expected: dict[str, Any] = {
            "counted_as_content_generating": bool(content_kind)
            if content_kind is not None
            else None
        }
        response = hit or out.error or out.last
        if response is not None:
            self.result.add_response(
                label, response, method=out.method, observed=observed, expected=expected, ok=ok
            )
        else:
            self.result.add_step(
                label, method="LOCAL", url="not sent", observed=observed, expected=expected, ok=ok
            )
        if content_kind is not None:
            self.outcomes[out.kind] = ok

    def probe_kind(self, kind: str) -> None:
        label = f"K6 probe: {kind}"
        if self.halt is not None or self.consecutive >= self.stop_after:
            if self.halt is None:
                self.halt = "consecutive_rejections"
            self.skip(kind)
            return
        total = self.max_per_kind
        try:
            send = self.sender(kind)
        except _Stop as stop:
            out = _Outcome(kind=kind, total=total, result="prepare_failed")
            if stop.limited:
                self.consecutive += 1
            self.notes.append(f"{kind}: {stop.reason}.")
            self.record(out, label=label, content_kind=kind != "read")
            return
        except BudgetExhausted:
            self.halt = "max_requests"
            self.skip(kind)
            return
        if kind == "merge":
            total = min(total, self.heads)
        out = self.probe(kind, total, send)
        if out.result == "limited":
            self.recover(out)
        self.record(out, label=label, content_kind=kind != "read")

    def skip(self, kind: str) -> None:
        self.outcomes[kind] = None
        self.result.add_step(
            f"K6 probe: {kind} (not measured)",
            method="LOCAL",
            url="not sent",
            observed={"kind": kind, "result": "not_measured", "halted_by": self.halt},
            ok=None,
        )

    def probe_mixed(self) -> None:
        if self.mixed_total <= 0 or not {"blob", "commit"} <= set(self.kinds):
            return
        label = "K6 probe: blob and commit mixed"
        if self.halt is not None or self.consecutive >= self.stop_after:
            if self.halt is None:
                self.halt = "consecutive_rejections"
            self.result.add_step(
                f"{label} (not measured)",
                method="LOCAL",
                url="not sent",
                observed={"kind": "mixed", "result": "not_measured", "halted_by": self.halt},
                ok=None,
            )
            return
        senders = (self.sender("blob"), self.sender("commit"))
        out = self.probe("mixed", self.mixed_total, lambda i: senders[i % 2](i))
        if out.result == "limited":
            self.recover(out)
        self.record(out, label=label, content_kind=None)

    # -- git push measurement -----------------------------------------------------------------

    def measure_pushes(self) -> None:
        if not self.push_counts:
            return
        work = self.ensure_work()
        for count in self.push_counts:
            branches = []
            for i in range(1, count + 1):
                branch = f"k6-push-{i}"
                rel = f"k6/push-{i}.txt"
                self.commit_branch(work, branch, rel, f"k6 {self.run_id} push {count} {i}\n")
                branches.append(branch)
            before = self.snapshot(f"before a push of {count} branch(es)")
            done = self.git_net(["push", "--force", "origin", *branches], cwd=work)
            after = self.snapshot(f"after a push of {count} branch(es)")
            used = _delta(before, after, "used")
            remaining = _delta(after, before, "remaining")
            ok: bool | None = None if used is None else used <= 1
            if not done.ok:
                ok = None
            self.push_flags.append(ok)
            info = classify_git_failure(done) if not done.ok else {}
            self.git_step(
                f"git push --force origin <{count} branch(es)> counted by GET /rate_limit",
                f"git push --force origin <{count} branches>",
                done,
                ok=ok,
                expected={"counted_as": "at most 1 request"},
                extra={
                    "branches": count,
                    "counter": "primary core counter of GET /rate_limit only; the content-"
                    "generating counter is not visible there",
                    "rate_limit_used_delta": used,
                    "rate_limit_remaining_delta": remaining,
                    "reason": info.get("reason"),
                },
            )
            if not done.ok:
                raise _Stop(f"push of {count} branches failed", limited=_limit_reason(info))

    # -- run ----------------------------------------------------------------------------------

    def run(self) -> EvidenceResult:
        try:
            self.begin()
            self.snapshot("before")
            self.base_sha = self.get_ref("main", "GET git/ref/heads/main")
            commit = self.call("GET", f"{self.repo_path}/git/commits/{self.base_sha}", kind="read")
            self.check(
                "GET git/commits/<main tip>",
                commit,
                "GET",
                expect=200,
                extract=lambda body: {"tree_sha": (body.get("tree") or {}).get("sha")},
                judged=False,
            )
            self.tree_sha = (_body(commit).get("tree") or {}).get("sha") or ""
            if not self.tree_sha:
                raise _Stop("the main commit has no tree sha")
            self.measure_pushes()
            for kind in self.kinds:
                self.probe_kind(kind)
            self.probe_mixed()
            self.snapshot("after")
        except _Stop as stop:
            self.halt = self.halt or "stopped"
            self.notes.append(f"Stopped: {stop.reason}.")
        except BudgetExhausted as exc:
            self.halt = "max_requests"
            self.notes.append(f"Stopped: {exc}.")
        except core.SpikeError as exc:
            self.halt = self.halt or "error"
            self.notes.append(f"Stopped by an error: {type(exc).__name__}.")
            self.result.add_step(
                "the run stopped with an error",
                method="LOCAL",
                url="error",
                observed={"error": f"{type(exc).__name__}: {core.redact_text(str(exc))}"},
                ok=None,
            )
        self.summarize()
        return self.result

    def summarize(self) -> None:
        gap = self.pacer.min_gap
        self.result.add_step(
            "K6 summary",
            method="LOCAL",
            url="summary",
            observed={
                "kinds": {
                    kind: ("counted" if ok is True else "not counted/unclear")
                    for kind, ok in self.outcomes.items()
                },
                "halted_by": self.halt,
                "requests_sent": self.budget.used,
                "request_cap": self.budget.limit,
                "accepted_content_requests_total": self.log.accepted_content_total(),
                "min_request_gap_s": None if gap is None else round(gap, 3),
                "interval_s": self.pacer.interval,
                "token_mints": self.tokens.mints,
            },
            ok=None,
        )
        self.result.notes = (
            "K6: one kind of request at a time, the same rate, until the first 403/429. "
            "Which kind is rejected first also depends on the requests sent before it; read the "
            "accepted_content_requests_* values together with retry_after_s. " + self.finish_notes()
        ).strip()
        self.result.verdict_suggestion = self.verdict()

    def verdict(self) -> str:
        """Any failed check is a mismatch. Confirmed needs every content-generating kind to have
        been rejected at some point; a kind that never was is inconclusive, not a mismatch."""
        if any(step.ok is False for step in self.result.steps):
            return MISMATCH
        if all(self.outcomes.get(kind) is True for kind in CONTENT_KINDS):
            return CONFIRMED
        return UNCONFIRMED


def _delta(first: dict[str, Any] | None, second: dict[str, Any] | None, key: str) -> int | None:
    """``second[key] - first[key]`` when both are integers."""
    if not first or not second:
        return None
    a, b = first.get(key), second.get(key)
    if isinstance(a, int) and isinstance(b, int):
        return b - a
    return None


def run_k6(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult:
    """Run K6. Refuses without ``--allow-rate-limit-probe`` (checked again here)."""
    core.require_safe_to_run(cfg, probe=True)
    return _K6(cfg, ctx).run()


def describe_k6() -> str:
    lines = [
        "K6. 요청 종류별 content-generating 한도",
        "이 시험은 임시 앱의 요청 한도를 일부러 건드립니다.",
        "--allow-rate-limit-probe가 있어야 실행합니다. 마지막에 하고 시간 간격을 둡니다.",
        "토큰: --secret-env installation-token=ENVVAR 또는 App 개인 키로 발급합니다.",
        "1. 준비: POST /app/installations/{id}/access_tokens(토큰이 없을 때), GET /rate_limit,",
        "   GET git/ref/heads/main, GET git/commits/{main tip}, git clone",
        "2. git push 측정: --k6-push-counts(기본 1,50)개 브랜치를 git push --force 한 번에 올리고",
        "   앞뒤로 GET /rate_limit을 불러 사용량이 몇 건 늘었는지 기록합니다.",
        "3. 종류별 시험(같은 간격 --k6-interval, 종류마다 최대 --k6-max-per-kind건,",
        "   처음 403/429에서 멈춤)",
        "   blob: POST git/blobs, tree: POST git/trees, commit: POST git/commits,",
        "   ref: PATCH git/refs/heads/k6-spike, merge: POST /merges(k6-base에 k6-head-<i>),",
        "   read(대조군): GET git/ref/heads/main",
        "   준비 요청: 필요할 때 POST git/blobs, POST git/commits, POST git/refs(있으면 PATCH),",
        "   머리 브랜치 일괄 git push",
        "4. 섞어 보내기: blob과 commit을 번갈아 --k6-mixed-total건",
        "5. 복구: 막히면 --k6-recovery-wait초(기본 300) 안에서 Retry-After 뒤부터 GET으로 확인하며",
        "   복구 시간을 기록합니다(0이면 기다리지 않습니다).",
        "중단: 연속 --k6-stop-after-rejections회(기본 3) 거부되거나 전체 요청이",
        "--k6-max-requests(기본 900)에 닿거나 복구하지 못하면 멈추고,",
        "남은 종류는 '측정 안 함'으로 기록합니다.",
        "분당/시간당 구분: 막힌 순간 직전 60초와 3600초 안에 통과한 content 요청 수와",
        "Retry-After로 추정해 기록합니다.",
    ]
    return "\n".join(lines)
