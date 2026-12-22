"""Read-only JSON routes and the page of the operator dashboard (plan v2 4.6).

``sunreeview serve --ops --records <folder>`` mounts these routes. Almost every route is a GET and
nothing here writes a file. With ``--repo`` a mirror keeps the folder up to date: the answers
carry its status (``records``), and ``POST /api/ops/records/refresh`` fetches now.

``POST /api/ops/dispatch`` asks GitHub to run the validator workflow once (operator token
needed; 429 with the seconds left inside 60 seconds of the last call). ``GET /api/ops/dispatch``
says whether it can run and ``GET /api/ops/dispatch/run`` shows the newest run.

``GET /api/ops/join-code`` returns the teacher's private copy of the join code (``null`` on a
machine that has none), with ``Cache-Control: no-store``. No other answer carries it.

A read runs in a worker thread, one at a time. An unexpected error becomes a fixed sentence
(the text and the traceback only go to the log).
"""

from __future__ import annotations

import threading
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from sunreeview.app.ops_dispatch import DispatchError
from sunreeview.ids import GITHUB_ID_RE
from sunreeview.stats.metrics import CATALOG
from sunreeview.stats.teacher import OpsReader
from sunreeview.web._guard import guarded, json_error
from sunreeview.web.study_api import STATIC_DIR

OPS_PAGE = "/ops"
_PAGE_TYPE = "text/html; charset=utf-8"
OPS_OFF_TEXT = "The teacher mode is not turned on."


class OpsNotEnabled(Exception):
    """The teacher mode is off: the routes answer ``ops_not_enabled`` (the screen explains it)."""


class MirrorLike(Protocol):
    def status(self) -> dict[str, Any]: ...

    def trigger(self) -> None: ...


class DispatchLike(Protocol):
    def availability(self) -> dict[str, Any]: ...

    def dispatch(self) -> None: ...

    def run_status(self) -> dict[str, Any]: ...


def _known_error(exc: Exception) -> Response | None:
    if isinstance(exc, OpsNotEnabled):
        return json_error("ops_not_enabled", OPS_OFF_TEXT, 409)
    return None


class OpsApi:
    def __init__(
        self,
        reader: OpsReader,
        *,
        logger: Any,
        root_page: bool,
        mirror: MirrorLike | None = None,
        dispatcher: DispatchLike | None = None,
        join_code: Callable[[], str | None] | None = None,
    ) -> None:
        self.reader = reader
        self._join_code = join_code
        self._mirror = mirror
        self._dispatcher = dispatcher
        self._logger = logger
        self._lock = threading.Lock()
        self._root_page = root_page

    def routes(self) -> list[Route]:
        routes = [
            Route(OPS_PAGE, self._page, methods=["GET"]),
            Route("/api/ops/learners", self._guard(self._learners), methods=["GET"]),
            Route("/api/ops/learners/{gid}", self._guard(self._learner), methods=["GET"]),
            Route("/api/ops/cohort", self._guard(self._cohort), methods=["GET"]),
            Route("/api/ops/metrics", self._guard(self._metrics), methods=["GET"]),
            Route("/api/ops/join-code", self._guard(self._join_code_copy), methods=["GET"]),
        ]
        if self._mirror is not None:
            routes += [
                Route("/api/ops/records", self._guard(self._records), methods=["GET"]),
                Route("/api/ops/records/refresh", self._guard(self._refresh), methods=["POST"]),
            ]
        if self._dispatcher is not None:
            routes += [
                Route("/api/ops/dispatch", self._guard(self._dispatch_info), methods=["GET"]),
                Route("/api/ops/dispatch", self._guard(self._dispatch), methods=["POST"]),
                Route("/api/ops/dispatch/run", self._guard(self._dispatch_run), methods=["GET"]),
            ]
        if self._root_page:
            routes.insert(0, Route("/", self._page, methods=["GET"]))
        return routes

    def _guard(
        self, handler: Callable[[Request], Awaitable[Response]]
    ) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            if request.query_params:
                return json_error("bad_request", "This route takes no parameters.", 400)
            return await guarded(
                lambda: handler(request),
                logger=self._logger,
                route="ops",
                path=request.url.path,
                known=_known_error,
            )

        return wrapped

    async def _call(self, func: Callable[..., Any], *args: Any) -> Any:
        def locked() -> Any:
            with self._lock:
                return func(*args)

        return await run_in_threadpool(locked)

    async def _page(self, request: Request) -> Response:
        return FileResponse(STATIC_DIR / "ops.html", media_type=_PAGE_TYPE)

    def _with_records(self, body: dict[str, Any]) -> dict[str, Any]:
        body["records"] = self._mirror.status() if self._mirror is not None else None
        return body

    async def _records(self, request: Request) -> Response:
        return JSONResponse(self._with_records({}))

    async def _refresh(self, request: Request) -> Response:
        """Ask the background loop to fetch now; the screen polls ``/records`` for the result."""
        assert self._mirror is not None
        self._mirror.trigger()
        return JSONResponse({"accepted": True}, status_code=202)

    async def _dispatch_info(self, request: Request) -> Response:
        assert self._dispatcher is not None
        return JSONResponse(self._dispatcher.availability())

    async def _dispatch(self, request: Request) -> Response:
        """Run the validator workflow once now. The Origin rule of the middleware covers POST."""
        assert self._dispatcher is not None
        try:
            await run_in_threadpool(self._dispatcher.dispatch)
        except DispatchError as err:
            return self._dispatch_error(err)
        return JSONResponse({"accepted": True}, status_code=202)

    async def _dispatch_run(self, request: Request) -> Response:
        assert self._dispatcher is not None
        try:
            return JSONResponse(await run_in_threadpool(self._dispatcher.run_status))
        except DispatchError as err:
            return self._dispatch_error(err)

    @staticmethod
    def _dispatch_error(err: DispatchError) -> Response:
        detail = {"reason": err.reason, "retry_after": err.retry_after}
        response = json_error(err.code, err.message, err.status, detail)
        if err.retry_after is not None:
            response.headers["Retry-After"] = str(err.retry_after)
        return response

    async def _learners(self, request: Request) -> Response:
        return JSONResponse(self._with_records(await self._call(self.reader.learners)))

    async def _learner(self, request: Request) -> Response:
        raw = request.path_params["gid"]
        if GITHUB_ID_RE.fullmatch(raw) is None:
            return json_error("not_found", "There is no such learner.", 404)
        body = await self._call(self.reader.learner, int(raw))
        if body is None:
            return json_error("not_found", "There is no such learner.", 404)
        return JSONResponse(body)

    async def _cohort(self, request: Request) -> Response:
        return JSONResponse(self._with_records(await self._call(self.reader.cohort)))

    async def _metrics(self, request: Request) -> Response:
        return JSONResponse({"metrics": list(CATALOG)})

    async def _join_code_copy(self, request: Request) -> Response:
        """The stored join code or ``null``. Answers like the other routes when the mode is off."""
        if not getattr(self.reader, "enabled", True):  # ``LiveOps`` says whether the mode is on
            raise OpsNotEnabled
        code = await run_in_threadpool(self._join_code) if self._join_code is not None else None
        return JSONResponse({"join_code": code}, headers={"Cache-Control": "no-store"})
