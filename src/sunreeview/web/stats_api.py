"""The statistics page and its JSON route: ``GET /stats`` and ``GET /api/stats?deck=<id|all>``.

``StatsBackend`` is a second, optional interface. ``StudyBackend`` stays as it is: a backend
that has a ``stats`` method gets the route, any other answers 501. The demo backend gets its
fake record from ``demo_stats``. The security middleware (Host, token, Origin) wraps these
routes like every other route; nothing here checks anything itself.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Protocol, runtime_checkable

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from sunreeview.web.backend import BackendError, BadRequestError
from sunreeview.web.study_api import INTERNAL_ERROR_TEXT, STATIC_DIR, json_error

DECK_ALL = "all"
DECK_ID_MAX = 128


@runtime_checkable
class StatsBackend(Protocol):
    """Learner statistics for the stats page."""

    def stats(self, deck: str | None) -> dict[str, Any]:
        """The JSON body of ``/api/stats`` for ``deck`` (``None``: every deck).

        See ``sunreeview.stats.learner.learner_stats`` for the keys. Raise ``NotFoundError``
        for an unknown deck. The method is called from a worker thread, one call at a time
        among stats calls, so it must not share a connection with the study backend.
        """
        ...


def resolve_stats_backend(backend: object | None) -> StatsBackend | None:
    """The stats provider of a study backend, or ``None`` when it has none."""
    if backend is None:
        return None
    if isinstance(backend, StatsBackend):
        return backend
    from sunreeview.web.demo_actions import DemoActionsBackend
    from sunreeview.web.demo_backend import DemoBackend
    from sunreeview.web.demo_settings import DemoSettingsBackend

    if type(backend) in (DemoBackend, DemoSettingsBackend, DemoActionsBackend):
        from sunreeview.web.demo_stats import DemoStats

        return DemoStats(backend)
    return None


class StatsApi:
    """The routes of the stats page for one study backend."""

    def __init__(self, backend: object | None, *, logger: logging.Logger) -> None:
        self._stats = resolve_stats_backend(backend)
        self._logger = logger
        self._lock = threading.Lock()

    def routes(self) -> list[Route]:
        return [
            Route("/stats", self._page, methods=["GET"]),
            Route("/api/stats", self._api, methods=["GET"]),
        ]

    async def _page(self, request: Request) -> Response:
        return FileResponse(STATIC_DIR / "stats.html", media_type="text/html; charset=utf-8")

    async def _api(self, request: Request) -> Response:
        if self._stats is None:
            return json_error("not_implemented", "This collection has no statistics yet.", 501)
        try:
            deck = _read_deck(request)
            body = await run_in_threadpool(self._call, deck)
        except BackendError as exc:
            return json_error(exc.code, exc.message, exc.status, exc.detail)
        except Exception:
            # Never the exception text: it may hold a path of this machine.
            self._logger.exception("stats route failed")
            return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    def _call(self, deck: str | None) -> dict[str, Any]:
        assert self._stats is not None
        with self._lock:
            return self._stats.stats(deck)


def _read_deck(request: Request) -> str | None:
    if set(request.query_params.keys()) - {"deck"}:
        raise BadRequestError("The request has a parameter that this route does not know.")
    values = request.query_params.getlist("deck")
    if len(values) > 1:
        raise BadRequestError("The deck parameter was sent twice.")
    if not values or values[0] == DECK_ALL:
        return None
    if not 0 < len(values[0]) <= DECK_ID_MAX:
        raise BadRequestError("The deck parameter is not valid.")
    return values[0]
