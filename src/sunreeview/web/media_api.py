"""Image upload route of the note editor: ``POST /api/media``.

The body is one raw image (``application/octet-stream``); the file name the browser knows goes
in ``?name=`` (optional). The route checks, in this order:

1. The name has no folder part, no control character and no ``..`` (400).
2. The extension, if any, is one of ``png jpg jpeg gif webp`` (415). SVG is not allowed: it can
   carry script.
3. The size is 1 byte to ``MAX_MEDIA_BYTES`` (400 and 413).
4. The leading bytes (magic bytes) are those of an allowed image, and they agree with the
   extension (415).

The stored name is made from the content only: ``<sha1 hex>.<ext>``. Two uploads of the same
image give the same name, and the name the client sent never reaches the disk. The reply is
``{"name": "<stored name>"}``; a field refers to it as ``<img src="<name>">``.

``MediaBackend`` is an optional interface. A backend with an ``add_media(name, data)`` method
gets the route; any other answers 501. The security middleware (Host, token, Origin, size cap
from ``upload_limits``) wraps the route; nothing here relaxes it.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, runtime_checkable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview.web.backend import BackendError
from sunreeview.web.security import BodyTooLargeError, error_response
from sunreeview.web.study_api import INTERNAL_ERROR_TEXT, json_error

MEDIA_UPLOAD_PATH = "/api/media"
# Guess: 8 MiB covers a phone photo. The editor can ask for a smaller picture itself.
MAX_MEDIA_BYTES = 8 * 1024 * 1024
NAME_MAX_CHARS = 255
ALLOWED_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "gif", "webp"})


@runtime_checkable
class MediaBackend(Protocol):
    """A backend that can store a new media file."""

    def add_media(self, name: str, data: bytes) -> None:
        """Store ``data`` under ``name`` (already normalized). A file with this name and the
        same content is not an error."""
        ...


def sniff_image(data: bytes) -> str | None:
    """The canonical extension of an allowed image from its magic bytes, else None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def stored_name(data: bytes, ext: str) -> str:
    """The content-based name: the same bytes always give the same name."""
    return f"{hashlib.sha1(data, usedforsecurity=False).hexdigest()}.{ext}"


def _check_client_name(raw: str) -> str | None:
    """Validate the client's file name; return its lowercase extension or None."""
    if len(raw) > NAME_MAX_CHARS or ".." in raw or "/" in raw or "\\" in raw:
        raise _Refused("bad_name", "The file name is not allowed.", 400)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise _Refused("bad_name", "The file name is not allowed.", 400)
    stem, dot, ext = raw.rpartition(".")
    if not dot or not stem:
        return None
    ext = ext.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise _Refused("unsupported_media_type", "Only png, jpg, gif and webp images.", 415)
    return "jpg" if ext == "jpeg" else ext


class _Refused(Exception):
    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(code)
        self.code = code
        self.message = message
        self.status = status


class MediaApi:
    """The upload route for one backend (or none: the route answers 501)."""

    def __init__(
        self,
        backend: object | None,
        *,
        call: Callable[..., Awaitable[Any]],
        logger: logging.Logger,
    ) -> None:
        self._media = backend if isinstance(backend, MediaBackend) else None
        self._call = call
        self._logger = logger

    def routes(self) -> list[Route]:
        return [Route(MEDIA_UPLOAD_PATH, self._upload, methods=["POST"])]

    async def _upload(self, request: Request) -> Response:
        if self._media is None:
            return json_error("not_implemented", "This collection cannot store images yet.", 501)
        try:
            return await self._store(request, self._media)
        except _Refused as exc:
            return json_error(exc.code, exc.message, exc.status)
        except BodyTooLargeError:
            raise  # the security middleware turns this into the 413 answer
        except BackendError as exc:
            return JSONResponse(
                {"error": exc.code, "message": exc.message, "detail": exc.detail},
                status_code=exc.status,
            )
        except Exception:
            # Never the exception text: it may hold a path of this machine.
            self._logger.exception("media route failed")
            return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)

    async def _store(self, request: Request, backend: MediaBackend) -> Response:
        if set(request.query_params.keys()) - {"name"}:
            raise _Refused(
                "bad_request", "The request has a parameter this route does not know.", 400
            )
        media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type != "application/octet-stream":
            raise _Refused(
                "unsupported_media_type", "Send the image as application/octet-stream.", 415
            )
        claimed = _check_client_name(request.query_params.get("name", ""))
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_MEDIA_BYTES:
                return error_response("body_too_large", 413)
            chunks.append(chunk)
        data = b"".join(chunks)
        if not data:
            raise _Refused("bad_request", "The uploaded file is empty.", 400)
        kind = sniff_image(data)
        if kind is None or (claimed is not None and claimed != kind):
            raise _Refused(
                "unsupported_media_type", "The file is not a png, jpg, gif or webp image.", 415
            )
        name = stored_name(data, kind)
        await self._call(backend.add_media, name, data)
        return JSONResponse({"name": name})
