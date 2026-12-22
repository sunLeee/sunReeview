"""Routes of the note editor and the note list: ``/api/notes`` and ``/api/notetypes``.

``NotesBackend`` is a second, optional interface (like ``StatsBackend``). A backend that has
its methods gets the routes, any other answers 501. The security middleware (Host, token,
Origin, body size) wraps every route; nothing here checks those again.

Routes (bodies are JSON, ids are ``note_id`` strings)::

    GET    /api/notes?q&deck&sort&dir&limit&offset   -> {"total", "items": [Note]}
    POST   /api/notes                                -> Note (201)
    GET    /api/notes/{note_id}                      -> Note
    PUT    /api/notes/{note_id}                      -> Note
    DELETE /api/notes/{note_id}                      -> 204
    POST   /api/notes/bulk                           -> {"changed": int}
    POST   /api/notes/decks                          -> {"deck_id", "name", "created"} (201 or 200)
    GET    /api/notes/{note_id}/preview?card=<ord>   -> {"question_html", "answer_html", "css"}
    GET    /api/notetypes                            -> [{"id", "name", "kind", ...}]

Errors are ``{"code", "message"}`` (plus ``error``, the same as ``code``, for the older
screens): 400 for a bad request, 404, 409 and 422. A search that cannot be read is
``422 {"code": "E_SEARCH", "message", "pos"}``. ``POST`` and ``PUT`` add ``"warnings"`` to the
Note when something is worth a hint, for example ``"duplicate_first_field"``.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, runtime_checkable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview.search import SearchError
from sunreeview.web.backend import BackendError, BadRequestError
from sunreeview.web.search_api import search_error_response
from sunreeview.web.security import BodyTooLargeError
from sunreeview.web.study_api import (
    INTERNAL_ERROR_TEXT,
    _read_json_object,
    _reject_query,
)

Q_MAX_CHARS = 2000
NO_STORE = {"Cache-Control": "no-store"}


@runtime_checkable
class NotesBackend(Protocol):
    """Everything the note editor needs. Calls are synchronous and one at a time."""

    def list_notes(
        self,
        q: str = "",
        deck: str | None = None,
        sort: str = "created",
        direction: str = "asc",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]: ...

    def get_note(self, note_id: str) -> dict[str, Any]: ...

    def add_note(
        self, deck_id: str, notetype_id: str, fields: Any, tags: Any = None
    ) -> dict[str, Any]: ...

    def update_note(
        self, note_id: str, *, fields: Any = None, tags: Any = None, deck_id: Any = None
    ) -> dict[str, Any]: ...

    def delete_note(self, note_id: str) -> None: ...

    def bulk(self, note_ids: Any, op: Any, value: Any = None) -> int: ...

    def notetypes(self) -> list[dict[str, Any]]: ...

    def preview(self, note_id: str, card: int = 0) -> dict[str, str]: ...


def resolve_notes_backend(backend: object | None) -> NotesBackend | None:
    """The notes provider of a study backend, or ``None`` when it has none."""
    if backend is None:
        return None
    if isinstance(backend, NotesBackend):
        return backend
    from sunreeview.web.demo_backend import DemoBackend

    if isinstance(backend, DemoBackend):
        from sunreeview.web.demo_notes import demo_notes_for

        return demo_notes_for(backend)
    return None


def notes_error(exc: BackendError) -> JSONResponse:
    body: dict[str, Any] = {"code": exc.code, "error": exc.code, "message": exc.message}
    if exc.detail:
        body.update(exc.detail)
    return JSONResponse(body, status_code=exc.status, headers=NO_STORE)


def _int_param(request: Request, name: str, default: int) -> int:
    values = request.query_params.getlist(name)
    if len(values) > 1:
        raise BadRequestError(f"The {name} parameter was sent twice.")
    if not values:
        return default
    try:
        return int(values[0])
    except ValueError:
        raise BadRequestError(f"{name} must be an integer.") from None


def _str_param(request: Request, name: str, default: str | None, limit: int = 128) -> str | None:
    values = request.query_params.getlist(name)
    if len(values) > 1:
        raise BadRequestError(f"The {name} parameter was sent twice.")
    if not values:
        return default
    if len(values[0]) > limit:
        raise BadRequestError(f"{name} is too long.")
    return values[0]


def _body_keys(data: dict[str, Any], required: set[str], optional: set[str]) -> None:
    keys = set(data)
    if not required <= keys or not keys <= required | optional:
        raise BadRequestError(
            "The JSON body must have the keys: "
            + ", ".join(sorted(required))
            + (" (optional: " + ", ".join(sorted(optional)) + ")" if optional else "")
        )


class NotesApi:
    """The notes routes for one study backend. ``call`` runs a backend method one at a time."""

    def __init__(
        self,
        backend: object | None,
        *,
        call: Callable[..., Awaitable[Any]],
        logger: logging.Logger,
        frame_url: Callable[[str, str], str] | None = None,
    ) -> None:
        self._notes = resolve_notes_backend(backend)
        self._call = call
        # Stores a card frame (html, css) and returns its URL. The frame is served with the
        # card CSP, so the preview gets the card CSS and the theme like the study screen.
        self._frame_url = frame_url
        self._logger = logger

    def routes(self) -> list[Route]:
        return [
            Route("/api/notes", self._guard(self._list), methods=["GET"]),
            Route("/api/notes", self._guard(self._create), methods=["POST"]),
            Route("/api/notes/bulk", self._guard(self._bulk), methods=["POST"]),
            Route("/api/notes/decks", self._guard(self._create_deck), methods=["POST"]),
            Route("/api/notetypes", self._guard(self._notetypes), methods=["GET"]),
            Route("/api/notes/{note_id}/preview", self._guard(self._preview), methods=["GET"]),
            Route("/api/notes/{note_id}", self._guard(self._get), methods=["GET"]),
            Route("/api/notes/{note_id}", self._guard(self._update), methods=["PUT"]),
            Route("/api/notes/{note_id}", self._guard(self._delete), methods=["DELETE"]),
        ]

    def _guard(
        self, handler: Callable[[Request, NotesBackend], Awaitable[Response]]
    ) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            backend = self._notes
            if backend is None:
                return notes_error(_Unavailable("This collection has no note editor yet."))
            try:
                return await handler(request, backend)
            except BackendError as exc:
                return notes_error(exc)
            except SearchError as exc:
                return search_error_response(exc)
            except BodyTooLargeError:
                raise  # the security middleware turns this into the 413 answer
            except Exception:
                # Never the exception text: it may hold a path of this machine.
                self._logger.exception("notes route failed: %s", request.url.path)
                return notes_error(_Internal(INTERNAL_ERROR_TEXT))

        return wrapped

    # ----- routes ---------------------------------------------------------------------

    async def _list(self, request: Request, backend: NotesBackend) -> Response:
        _reject_query(request, {"q", "deck", "sort", "dir", "limit", "offset"})
        q = _str_param(request, "q", "", Q_MAX_CHARS) or ""
        deck = _str_param(request, "deck", None)
        sort = _str_param(request, "sort", "created", 16) or "created"
        direction = _str_param(request, "dir", "asc", 8) or "asc"
        limit = _int_param(request, "limit", 50)
        offset = _int_param(request, "offset", 0)
        body = await self._call(backend.list_notes, q, deck or None, sort, direction, limit, offset)
        return JSONResponse(body, headers=NO_STORE)

    async def _create(self, request: Request, backend: NotesBackend) -> Response:
        data = await _read_json_object(request)
        _body_keys(data, {"deck_id", "notetype_id", "fields"}, {"tags"})
        note = await self._call(
            backend.add_note, data["deck_id"], data["notetype_id"], data["fields"], data.get("tags")
        )
        return JSONResponse(note, status_code=201, headers=NO_STORE)

    async def _create_deck(self, request: Request, backend: NotesBackend) -> Response:
        # Optional part of the interface (like ``bulk`` before it): a backend without
        # ``create_deck`` answers 501 here and the screen hides nothing else.
        make = getattr(backend, "create_deck", None)
        if make is None:
            return notes_error(_Unavailable("This collection cannot make decks here."))
        data = await _read_json_object(request)
        _body_keys(data, {"name"}, set())
        deck = await self._call(make, data["name"])
        return JSONResponse(deck, status_code=201 if deck["created"] else 200, headers=NO_STORE)

    async def _get(self, request: Request, backend: NotesBackend) -> Response:
        _reject_query(request, set())
        note = await self._call(backend.get_note, request.path_params["note_id"])
        return JSONResponse(note, headers=NO_STORE)

    async def _update(self, request: Request, backend: NotesBackend) -> Response:
        data = await _read_json_object(request)
        _body_keys(data, set(), {"fields", "tags", "deck_id"})
        if not data:
            raise BadRequestError("Send at least one of fields, tags and deck_id.")
        note = await self._call(
            _update_call,
            backend,
            request.path_params["note_id"],
            data,
        )
        return JSONResponse(note, headers=NO_STORE)

    async def _delete(self, request: Request, backend: NotesBackend) -> Response:
        _reject_query(request, set())
        await self._call(backend.delete_note, request.path_params["note_id"])
        return Response(status_code=204, headers=NO_STORE)

    async def _bulk(self, request: Request, backend: NotesBackend) -> Response:
        data = await _read_json_object(request)
        _body_keys(data, {"note_ids", "op"}, {"value"})
        changed = await self._call(backend.bulk, data["note_ids"], data["op"], data.get("value"))
        return JSONResponse({"changed": changed}, headers=NO_STORE)

    async def _notetypes(self, request: Request, backend: NotesBackend) -> Response:
        _reject_query(request, set())
        return JSONResponse(await self._call(backend.notetypes), headers=NO_STORE)

    async def _preview(self, request: Request, backend: NotesBackend) -> Response:
        _reject_query(request, {"card"})
        ord_ = _int_param(request, "card", 0)
        body = await self._call(backend.preview, request.path_params["note_id"], ord_)
        if self._frame_url is not None and "question_html" in body and "answer_html" in body:
            css = str(body.get("css", ""))
            body = {
                **body,
                "question_url": self._frame_url(str(body["question_html"]), css),
                "answer_url": self._frame_url(str(body["answer_html"]), css),
            }
        return JSONResponse(body, headers=NO_STORE)


def _update_call(backend: NotesBackend, note_id: str, data: dict[str, Any]) -> dict[str, Any]:
    return backend.update_note(
        note_id, fields=data.get("fields"), tags=data.get("tags"), deck_id=data.get("deck_id")
    )


class _Unavailable(BackendError):
    code = "not_implemented"
    status = 501


class _Internal(BackendError):
    code = "internal_error"
    status = 500
