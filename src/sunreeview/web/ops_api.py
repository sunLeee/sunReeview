"""Read-only JSON routes and the page of the operator dashboard (plan v2 4.6).

``sunreeview serve --ops --records <folder>`` mounts these routes. Every route is a GET and
nothing here writes a file. A read runs in a worker thread, one at a time. An unexpected error
becomes a fixed sentence (the text and the traceback only go to the log).
"""

from __future__ import annotations

import threading
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from sunreeview.ids import GITHUB_ID_RE
from sunreeview.stats.metrics import CATALOG
from sunreeview.stats.teacher import OpsReader
from sunreeview.web.study_api import INTERNAL_ERROR_TEXT, STATIC_DIR, json_error

OPS_PAGE = "/ops"
_PAGE_TYPE = "text/html; charset=utf-8"


class OpsApi:
    def __init__(self, reader: OpsReader, *, logger: Any, root_page: bool) -> None:
        self.reader = reader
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
            try:
                return await handler(request)
            except Exception:
                self._logger.exception("ops route failed: %s", request.url.path)
                return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)

        return wrapped

    async def _call(self, func: Callable[..., Any], *args: Any) -> Any:
        def locked() -> Any:
            with self._lock:
                return func(*args)

        return await run_in_threadpool(locked)

    async def _page(self, request: Request) -> Response:
        return FileResponse(STATIC_DIR / "ops.html", media_type=_PAGE_TYPE)

    async def _learners(self, request: Request) -> Response:
        return JSONResponse(await self._call(self.reader.learners))

    async def _learner(self, request: Request) -> Response:
        raw = request.path_params["gid"]
        if GITHUB_ID_RE.fullmatch(raw) is None:
            return json_error("not_found", "There is no such learner.", 404)
        body = await self._call(self.reader.learner, int(raw))
        if body is None:
            return json_error("not_found", "There is no such learner.", 404)
        return JSONResponse(body)

    async def _cohort(self, request: Request) -> Response:
        return JSONResponse(await self._call(self.reader.cohort))

    async def _metrics(self, request: Request) -> Response:
        return JSONResponse({"metrics": list(CATALOG)})
