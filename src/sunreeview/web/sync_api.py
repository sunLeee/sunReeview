"""JSON routes of the sync, consent and login screen (data contract sections 9, 10 and 11.4).

The routes are thin wrappers around a ``SyncBackend``. In the app the backend is
``sunreeview.app.sync.SyncManager``; ``serve --demo`` uses ``web.demo_sync.DemoSyncBackend``.

Rules that hold for every route here:

* No backend: every ``/api/sync/*`` route answers 501 with a structured error.
* A backend call runs in a worker thread, one at a time (one lock). The event loop never waits.
* A failure is always ``{"error", "code", "message", "detail"}``. ``error`` repeats ``code`` so
  the study screen's error helper can read it. A ``SyncError`` (or any exception with a string
  ``code`` and ``message``) keeps its text. Any other exception becomes a fixed 500 sentence.
* The Origin and token rules are the ones of the security middleware. Nothing here relaxes them.

Shape of ``sync_status()`` as the screen reads it (every key is optional; the screen falls
back to the flags when ``state`` is missing)::

    state            logged_out | relogin_required | needs_consent | consent_outdated |
                     sync_off | sync_on | erasure_requested | erased
    login            GitHub login alias or None (untrusted text, shown escaped)
    enabled          bool, the local sync switch
    epoch            int
    consent_version  str or None
    last_sync_at     ISO 8601 string or epoch seconds or None
    pending_lines    int, lines not yet confirmed by the server
    sealed_lines     int, lines sealed while sync was off (never sent)
    error            {"code", "message"} or None, the last failure
    online           bool
    demo             bool, true only for the in-memory demo backend
    syncing          bool, a sync (open, close, periodic or by hand) is running now
    pr_number, pr_url, pr_pending, pr_merged, merged_prs, pending_approval, rejected,
    reject_codes     the pull request of profile P (the screen shows them in plain Korean)
    periodic_minutes int or None, the optional periodic sync (off by default)
    roster, join_code_set    profile P with open enrollment: the roster status the last sync saw
                     and whether a signed join code is kept (the screen shows its input box)
"""

from __future__ import annotations

import json
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from sunreeview.web.security import BodyTooLargeError

STATIC_DIR = Path(__file__).parent / "static"
INTERNAL_ERROR_TEXT = "Something went wrong. Please try again."
UNAVAILABLE_TEXT = "Sync is not available in this app yet."
ITEM_NAME_MAX = 32
ITEMS_MAX = 9
HISTORY_CHOICES = ("all", "from_now")
PERIODIC_MAX_MINUTES = 24 * 60
JOIN_CODE_MAX_CHARS = 200

# HTTP status of a backend error that names none. 409 means "the state does not allow it"; it
# is used on purpose instead of 401 so the page never mistakes it for a lost browser session.
STATUS_BY_CODE = {
    "E_AUTH": 409,
    "E_CONSENT": 409,
    "E_SYNC_OFF": 409,
    "E_ROSTER": 403,
    "E_ERASED": 403,
    "E_STALE": 409,
    "E_FORMAT": 409,
    "E_BUSY": 429,
    "E_OFFLINE": 503,
}
_SERVER_REJECTS = {"E_PATH", "E_AUTHOR", "E_SCHEMA", "E_SEQ", "E_TS", "E_SIZE", "E_APPEND"}


class SyncError(Exception):
    """A failure the screen can show: a code, a short message and optional detail."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.detail = detail


@runtime_checkable
class SyncBackend(Protocol):
    """The methods of ``SyncManager`` that the screen calls (same names, same shapes)."""

    def sync_status(self) -> dict[str, Any]: ...

    def login_start(self) -> dict[str, Any]: ...

    def login_poll(self) -> dict[str, Any]: ...

    def consent_text(self) -> dict[str, Any]: ...

    def grant_consent(self, items: list[str], history: str = "all") -> dict[str, Any]: ...

    def set_sync(self, enabled: bool) -> dict[str, Any]: ...

    def sync_now(self) -> dict[str, Any]: ...

    def request_erasure(self) -> dict[str, Any]: ...

    def logout(self) -> None: ...


def sync_error_response(
    code: str, message: str, status: int, detail: dict[str, Any] | None = None
) -> JSONResponse:
    body = {"error": code, "code": code, "message": message, "detail": detail}
    return JSONResponse(body, status_code=status)


def _structured(exc: BaseException) -> tuple[str, str, int, dict[str, Any] | None] | None:
    """(code, message, status, detail) of an exception that carries a code and a message."""
    code = getattr(exc, "code", None)
    message = getattr(exc, "message", None)
    if not isinstance(code, str) or not isinstance(message, str) or not code:
        return None
    status = getattr(exc, "status", None)
    if not isinstance(status, int) or not 400 <= status <= 599:
        status = STATUS_BY_CODE.get(code, 422 if code in _SERVER_REJECTS else 400)
    detail = getattr(exc, "detail", None)
    return code, message, status, detail if isinstance(detail, dict) else None


class SyncApi:
    """The routes for one backend (or none: every API call is 501)."""

    def __init__(self, backend: SyncBackend | None, *, logger) -> None:
        self.backend = backend
        self._logger = logger
        self._lock = threading.Lock()

    def routes(self) -> list[Route]:
        routes = [
            Route("/sync", self._page, methods=["GET"]),
            Route("/api/sync/status", self._guard(self._status), methods=["GET"]),
            Route("/api/sync/login/start", self._guard(self._login_start), methods=["POST"]),
            Route("/api/sync/login/poll", self._guard(self._login_poll), methods=["GET"]),
            Route("/api/sync/consent", self._guard(self._consent_text), methods=["GET"]),
            Route("/api/sync/consent", self._guard(self._consent_grant), methods=["POST"]),
            Route("/api/sync/enable", self._guard(self._enable), methods=["POST"]),
            Route("/api/sync/join-code", self._guard(self._join_code), methods=["POST"]),
            Route("/api/sync/now", self._guard(self._now), methods=["POST"]),
            Route("/api/sync/schedule", self._guard(self._schedule), methods=["POST"]),
            Route("/api/sync/erasure", self._guard(self._erasure), methods=["POST"]),
            Route("/api/sync/logout", self._guard(self._logout), methods=["POST"]),
        ]
        if hasattr(self.backend, "simulate"):  # only the demo backend has it
            routes.append(Route("/api/sync/demo", self._guard(self._demo), methods=["POST"]))
        return routes

    # ----- plumbing -------------------------------------------------------------------

    def _guard(
        self, handler: Callable[[Request, SyncBackend], Awaitable[Response]]
    ) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            backend = self.backend
            if backend is None:
                return sync_error_response("sync_unavailable", UNAVAILABLE_TEXT, 501)
            try:
                return await handler(request, backend)
            except BodyTooLargeError:
                raise  # the security middleware turns this into the 413 answer
            except _BadRequest as exc:
                return sync_error_response("bad_request", str(exc), 400)
            except Exception as exc:
                structured = _structured(exc)
                if structured is not None:
                    code, message, status, detail = structured
                    return sync_error_response(code, message, status, detail)
                # Never the exception text: it may hold a path of this machine.
                self._logger.error(
                    "sync route failed: %s (%s)", request.url.path, type(exc).__name__
                )
                return sync_error_response("internal_error", INTERNAL_ERROR_TEXT, 500)

        return wrapped

    async def _call(self, func: Callable[..., Any], *args: Any) -> Any:
        def locked() -> Any:
            with self._lock:
                return func(*args)

        return await run_in_threadpool(locked)

    async def _page(self, request: Request) -> Response:
        return FileResponse(STATIC_DIR / "sync.html", media_type="text/html; charset=utf-8")

    # ----- routes ---------------------------------------------------------------------

    async def _status(self, request: Request, backend: SyncBackend) -> Response:
        _no_query(request)
        # No lock: the status is a local read and must answer while a sync runs (progress).
        return JSONResponse(await run_in_threadpool(backend.sync_status))

    async def _login_start(self, request: Request, backend: SyncBackend) -> Response:
        await _read_body(request, set())
        return JSONResponse(await self._call(backend.login_start))

    async def _login_poll(self, request: Request, backend: SyncBackend) -> Response:
        _no_query(request)
        return JSONResponse(await self._call(backend.login_poll))

    async def _consent_text(self, request: Request, backend: SyncBackend) -> Response:
        _no_query(request)
        return JSONResponse(await self._call(backend.consent_text))

    async def _consent_grant(self, request: Request, backend: SyncBackend) -> Response:
        data = await _read_body(request, {"items", "history"})
        history = data.get("history", "all")
        if history not in HISTORY_CHOICES:
            raise _BadRequest("history must be all or from_now.")
        items = data.get("items")
        if (
            not isinstance(items, list)
            or len(items) > ITEMS_MAX
            or not all(isinstance(i, str) and 0 < len(i) <= ITEM_NAME_MAX for i in items)
        ):
            raise _BadRequest("items must be a list of at most 9 item names.")
        return JSONResponse(await self._call(backend.grant_consent, list(items), history))

    async def _enable(self, request: Request, backend: SyncBackend) -> Response:
        data = await _read_body(request, {"enabled"})
        enabled = data.get("enabled")
        if not isinstance(enabled, bool):
            raise _BadRequest("enabled must be true or false.")
        return JSONResponse(await self._call(backend.set_sync, enabled))

    async def _now(self, request: Request, backend: SyncBackend) -> Response:
        await _read_body(request, set())
        return JSONResponse(await self._call(backend.sync_now))

    async def _schedule(self, request: Request, backend: SyncBackend) -> Response:
        data = await _read_body(request, {"minutes"})
        minutes = data.get("minutes")
        setter = getattr(backend, "set_schedule", None)
        if setter is None:
            return sync_error_response("sync_unavailable", UNAVAILABLE_TEXT, 501)
        if minutes is not None and (
            not isinstance(minutes, int)
            or isinstance(minutes, bool)
            or not 1 <= minutes <= PERIODIC_MAX_MINUTES
        ):
            raise _BadRequest("minutes must be null or a whole number of minutes.")
        return JSONResponse(await self._call(setter, minutes))

    async def _join_code(self, request: Request, backend: SyncBackend) -> Response:
        """Hand the join code to the backend once. Neither the code nor a signature is echoed."""
        data = await _read_body(request, {"code"})
        code = data.get("code")
        setter = getattr(backend, "set_join_code", None)
        if setter is None:
            return sync_error_response("sync_unavailable", UNAVAILABLE_TEXT, 501)
        if not isinstance(code, str) or not 0 < len(code.strip()) <= JOIN_CODE_MAX_CHARS:
            raise _BadRequest("code must be a non-empty text of at most 200 characters.")
        return JSONResponse(await self._call(setter, code))

    async def _erasure(self, request: Request, backend: SyncBackend) -> Response:
        data = await _read_body(request, {"confirm"})
        if data.get("confirm") is not True:
            raise _BadRequest("An erasure request needs confirm: true.")
        return JSONResponse(await self._call(backend.request_erasure))

    async def _logout(self, request: Request, backend: SyncBackend) -> Response:
        await _read_body(request, set())
        await self._call(backend.logout)
        return JSONResponse({"ok": True})

    async def _demo(self, request: Request, backend: SyncBackend) -> Response:
        data = await _read_body(request, {"scenario"})
        scenario = data.get("scenario")
        if not isinstance(scenario, str) or not 0 < len(scenario) <= 40:
            raise _BadRequest("scenario must be a short string.")
        return JSONResponse(await self._call(backend.simulate, scenario))  # type: ignore[attr-defined]  # demo backend only


class _BadRequest(Exception):
    pass


def _no_query(request: Request) -> None:
    if request.query_params:
        raise _BadRequest("This route takes no query parameters.")


async def _read_body(request: Request, allowed: set[str]) -> dict[str, Any]:
    """An empty body or a JSON object whose keys are all in ``allowed``."""
    _no_query(request)
    raw = await request.body()
    if not raw:
        return {}
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        raise _BadRequest("Send the body as application/json.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise _BadRequest("The body is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise _BadRequest("The JSON body must be an object.")
    if set(data) - allowed:
        raise _BadRequest("The body has a key that this route does not know.")
    return data
