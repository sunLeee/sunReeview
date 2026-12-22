"""The one error guard every web route runs inside.

Each API module decides which of its own errors become which JSON answer and what the
500 body looks like; this module owns the rest: the body-too-large re-raise, the 500 fallback
and the single log line for an unexpected failure.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse, Response

from sunreeview.web.backend import BackendError
from sunreeview.web.security import BodyTooLargeError

INTERNAL_ERROR_TEXT = "Something went wrong. Please try again."


def json_error(code: str, message: str, status: int, detail: dict[str, Any] | None = None):
    body: dict[str, Any] = {"error": code, "message": message, "detail": detail}
    return JSONResponse(body, status_code=status)


def backend_error_response(exc: BackendError) -> JSONResponse:
    return json_error(exc.code, exc.message, exc.status, exc.detail)


def internal_error_response() -> JSONResponse:
    return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)


async def guarded(
    call: Callable[[], Awaitable[Response]],
    *,
    logger: logging.Logger,
    route: str,
    path: str,
    known: Callable[[Exception], Response | None],
    internal: Callable[[], Response] = internal_error_response,
) -> Response:
    """Await ``call()``; turn the errors ``known`` recognises into their answer.

    ``known`` returns the response for an error of the module, or None for any other error,
    which is logged and answered with ``internal()`` (the 500 body).
    """
    try:
        return await call()
    except BodyTooLargeError:
        raise  # the security middleware turns this into the 413 answer
    except Exception as exc:
        response = known(exc)
        if response is not None:
            return response
        # Only the exception type: its text or traceback may hold a path of this machine or a
        # secret (the same rule the course and sync routes already kept).
        logger.error("%s route failed: %s (%s)", route, path, type(exc).__name__)
        return internal()
