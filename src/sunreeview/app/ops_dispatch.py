"""Run the records validator now: one ``workflow_dispatch`` call and a look at the last run.

The scheduled run of ``validate-records.yml`` can be late by 40 minutes or more (observed on
2026-12-17: a ``*/10`` schedule ran about every 39 minutes), so the operator may ask for a run.
The operator token (``SUNREEVIEW_GITHUB_TOKEN``, scopes repo + workflow) is read once at the
entry point and given to ``WorkflowDispatcher``. It is sent to the API host only. It never
appears in a log line, a returned dict or an error text: every failure becomes a stable code
and a fixed Korean sentence.

``POST .../dispatches`` answers 204 with no body, so the new run is found by comparing the id
of the newest run before and after the call (``fresh`` in ``run_status``).
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from sunreeview.app.records_sync import DEFAULT_API_BASE, parse_repo_spec

WORKFLOW_FILE = "validate-records.yml"
WORKFLOW_REF = "main"
COOLDOWN_SECONDS = 60
HTTP_TIMEOUT_SECONDS = 20

# Codes shown on the operator screen (the Korean text is here, the English text is in ops.js).
E_UNAVAILABLE = "ops_dispatch_unavailable"
E_COOLDOWN = "ops_dispatch_cooldown"
E_REJECTED = "ops_dispatch_rejected"
E_NOT_FOUND = "ops_dispatch_not_found"
E_RATE = "ops_dispatch_rate_limited"
E_NETWORK = "ops_dispatch_network"

REASON_NO_TOKEN = "no_token"
REASON_NO_REPO = "no_repo"

_MESSAGES = {
    REASON_NO_TOKEN: "운영자 토큰(SUNREEVIEW_GITHUB_TOKEN)이 없어 검증을 실행할 수 없습니다.",
    REASON_NO_REPO: "기록 저장소 이름을 알 수 없어 검증을 실행할 수 없습니다.",
    E_COOLDOWN: "방금 실행을 요청했습니다. 잠시 뒤에 다시 누르세요.",
    E_REJECTED: "GitHub가 토큰을 받아들이지 않았습니다. repo와 workflow 권한을 확인하세요.",
    E_NOT_FOUND: "기록 저장소나 검증 워크플로를 찾지 못했습니다.",
    E_RATE: "GitHub 요청 한도에 걸렸습니다. 잠시 뒤 다시 시도하세요.",
    E_NETWORK: "GitHub에 연결하지 못했습니다.",
}
_STATUS_RE = re.compile(r"^[a-z_]{1,30}$")


class DispatchError(Exception):
    """A dispatch failed. ``code`` is stable; ``message`` is fixed text without any secret."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int,
        *,
        reason: str | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.reason = reason
        self.retry_after = retry_after


class WorkflowDispatcher:
    """Calls the GitHub REST API for one records repository. ``repo`` is resolved per call."""

    def __init__(
        self,
        repo: Callable[[], str | None],
        *,
        token: str | None,
        api_base: str = DEFAULT_API_BASE,
        logger: Any = None,
        monotonic: Callable[[], float] = time.monotonic,
        cooldown: int = COOLDOWN_SECONDS,
    ) -> None:
        if not api_base.startswith(("http://", "https://")):
            raise ValueError("api_base must be an http(s) URL")
        self._repo = repo
        self._token = token or None
        self._api_base = api_base.rstrip("/")
        self._logger = logger
        self._monotonic = monotonic
        self._cooldown = cooldown
        self._lock = threading.Lock()
        self._last_call: float | None = None
        self._baseline_id: int | None = None
        self._dispatched = False

    def _resolve_repo(self) -> str | None:
        spec = self._repo()
        pair = parse_repo_spec(spec) if spec else None
        return f"{pair[0]}/{pair[1]}" if pair else None

    def _require(self) -> str:
        """The repository name, or ``DispatchError`` when the token or the name is missing."""
        repo = self._resolve_repo()
        reason = REASON_NO_TOKEN if self._token is None else None
        if reason is None and repo is None:
            reason = REASON_NO_REPO
        if reason is not None or repo is None:
            reason = reason or REASON_NO_REPO
            raise DispatchError(E_UNAVAILABLE, _MESSAGES[reason], 409, reason=reason)
        return repo

    def _cooldown_left(self) -> int:
        if self._last_call is None:
            return 0
        return max(0, math.ceil(self._cooldown - (self._monotonic() - self._last_call)))

    def availability(self) -> dict[str, Any]:
        """What the screen needs before a click: can it run, why not, how long to wait."""
        problem: DispatchError | None = None
        try:
            self._require()
        except DispatchError as exc:
            problem = exc
        with self._lock:
            left = self._cooldown_left()
        return {
            "available": problem is None,
            "reason": problem.reason if problem else None,
            "message": problem.message if problem else None,
            "cooldown_seconds": left,
            "workflow": WORKFLOW_FILE,
        }

    def dispatch(self) -> None:
        """Ask GitHub to run the validator once. Raises ``DispatchError``."""
        repo = self._require()
        with self._lock:
            left = self._cooldown_left()
            if left > 0:
                raise DispatchError(E_COOLDOWN, _MESSAGES[E_COOLDOWN], 429, retry_after=left)
            # Stamp before the call so a double click or a failure cannot hammer GitHub.
            self._last_call = self._monotonic()
        self._baseline_id = self._newest_id(repo)
        path = f"/repos/{repo}/actions/workflows/{WORKFLOW_FILE}/dispatches"
        self._request("POST", path, {"ref": WORKFLOW_REF})
        self._dispatched = True

    def run_status(self) -> dict[str, Any]:
        """The newest run of the workflow. ``fresh`` is true once it is newer than the click."""
        repo = self._require()
        run = self._newest_run(repo)
        if run is None:
            return {"run": None, "fresh": False}
        status, conclusion = run.get("status"), run.get("conclusion")
        shown = {
            "id": run["id"],
            "status": status if _STATUS_RE.fullmatch(str(status)) else "unknown",
            "conclusion": conclusion if _STATUS_RE.fullmatch(str(conclusion)) else None,
            "created_at": run["created_at"] if isinstance(run.get("created_at"), str) else None,
        }
        fresh = self._dispatched and shown["id"] != self._baseline_id
        return {"run": shown, "fresh": fresh}

    def _newest_run(self, repo: str) -> dict[str, Any] | None:
        path = f"/repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs?per_page=1"
        body = self._request("GET", path)
        runs = body.get("workflow_runs") if isinstance(body, dict) else None
        if not runs or not isinstance(runs[0], dict) or not isinstance(runs[0].get("id"), int):
            return None
        return runs[0]  # type: ignore[no-any-return]

    def _newest_id(self, repo: str) -> int | None:
        try:
            run = self._newest_run(repo)
        except DispatchError:
            return None
        return run["id"] if run else None

    def _request(self, method: str, path: str, payload: dict[str, str] | None = None) -> Any:
        data = json.dumps(payload).encode() if payload is not None else None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "sunreeview-ops",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self._api_base + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:  # noqa: S310
                raw = response.read(1 << 20)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc.code, exc.headers.get("X-RateLimit-Remaining")) from None
        except (urllib.error.URLError, OSError, ValueError):
            self._log(E_NETWORK, None)
            raise DispatchError(E_NETWORK, _MESSAGES[E_NETWORK], 502) from None
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            raise DispatchError(E_NETWORK, _MESSAGES[E_NETWORK], 502) from None

    def _http_error(self, status: int, remaining: str | None) -> DispatchError:
        if status == 429 or (status == 403 and remaining == "0"):
            code = E_RATE
        elif status in (401, 403):
            code = E_REJECTED
        elif status in (404, 422):
            code = E_NOT_FOUND
        else:
            code = E_NETWORK
        self._log(code, status)
        return DispatchError(code, _MESSAGES[code], 502)

    def _log(self, code: str, status: int | None) -> None:
        # Only the code and the HTTP status: never the URL headers, an exception text or a token.
        if self._logger is not None:
            self._logger.warning("ops dispatch failed: %s (http %s)", code, status)
