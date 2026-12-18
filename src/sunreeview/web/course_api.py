"""JSON routes of the course and teacher-mode settings (settings dialog, 2026-12-18).

* ``GET  /api/course``            what is set and where it came from (never a token)
* ``POST /api/course/sync``       ``{"operator_repo", "client_id"?}``: connect a course
* ``POST /api/course/ops``        ``{"records_repo", "token"?}``: turn the teacher mode on;
  a missing ``token`` keeps the saved one, an empty one deletes it
* ``POST /api/course/ops/off``    turn the teacher mode off

They are ordinary routes of the app: the session cookie and the Origin rule of the security
middleware apply. They take names and one optional token, and nothing here talks to GitHub: the
mirror and the dispatcher that the runtime starts do, and they only read (plus one workflow
dispatch that the teacher asks for). The token is never returned, logged or put in an error.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview.app.course_config import CourseConfigError
from sunreeview.web.security import BodyTooLargeError
from sunreeview.web.study_api import INTERNAL_ERROR_TEXT, json_error
from sunreeview.web.sync_api import _BadRequest, _read_body

__all__ = ["course_routes"]

# Refusals that are not a bad value: the state does not allow the change right now.
CONFLICT_CODES = {"course_locked", "course_logged_in"}


class CourseControl(Protocol):
    def course_view(self) -> dict[str, Any]: ...

    def save_course(self, operator_repo: object, client_id: object = None) -> None: ...

    def save_ops(self, records_repo: object, token: object = None, *, set_token: bool) -> None: ...

    def disable_ops(self) -> None: ...


def course_routes(control: CourseControl, *, logger: Any) -> list[Route]:
    """The four routes for one ``CourseRuntime`` (or any object with the same methods)."""

    def guarded(
        handler: Callable[[Request], Awaitable[Response]],
    ) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            try:
                return await handler(request)
            except BodyTooLargeError:
                raise  # the security middleware turns this into the 413 answer
            except _BadRequest as exc:
                return json_error("bad_request", str(exc), 400)
            except CourseConfigError as exc:
                status = 409 if exc.code in CONFLICT_CODES else 400
                return json_error(exc.code, exc.message, status)
            except Exception as exc:
                # Never the exception text: it may hold a path of this machine or a secret.
                logger.error("course route failed: %s (%s)", request.url.path, type(exc).__name__)
                return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)

        return wrapped

    async def view(request: Request) -> Response:
        if request.query_params:
            raise _BadRequest("This route takes no query parameters.")
        return JSONResponse(await run_in_threadpool(control.course_view))

    async def save_sync(request: Request) -> Response:
        body = await _read_body(request, {"operator_repo", "client_id"})
        await run_in_threadpool(
            control.save_course, body.get("operator_repo"), body.get("client_id")
        )
        return JSONResponse(await run_in_threadpool(control.course_view))

    async def save_ops(request: Request) -> Response:
        body = await _read_body(request, {"records_repo", "token"})

        def apply() -> None:
            control.save_ops(body.get("records_repo"), body.get("token"), set_token="token" in body)

        await run_in_threadpool(apply)
        return JSONResponse(await run_in_threadpool(control.course_view))

    async def ops_off(request: Request) -> Response:
        await _read_body(request, set())
        await run_in_threadpool(control.disable_ops)
        return JSONResponse(await run_in_threadpool(control.course_view))

    return [
        Route("/api/course", guarded(view), methods=["GET"]),
        Route("/api/course/sync", guarded(save_sync), methods=["POST"]),
        Route("/api/course/ops", guarded(save_ops), methods=["POST"]),
        Route("/api/course/ops/off", guarded(ops_off), methods=["POST"]),
    ]
