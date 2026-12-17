"""Deck management routes: delete (to the trash), trash list, restore, purge, rename, reset.

``DeckManagementBackend`` is an optional interface. ``StudyBackend`` stays as it is: a backend
that implements these methods gets working routes, any other answers 501.

Routes (the Origin and token rules of the security middleware apply to all of them)::

    POST   /api/decks/{id}/delete            move the deck and its sub decks to the trash
    GET    /api/trash                        list the trash
    POST   /api/trash/{id}/restore           put a trash item back
    DELETE /api/trash/{id}?confirm=permanent remove a trash item for good
    POST   /api/decks/{id}/rename            body {"name": "A::B"}
    POST   /api/decks/{id}/reset             body {"confirm": true}: all cards become new

Errors are ``{"error", "message", "detail"}``. Ids are checked here and again in the backend.
Nothing here returns a file path of this machine.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, runtime_checkable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview.web.backend import BackendError, BadRequestError
from sunreeview.web.security import BodyTooLargeError
from sunreeview.web.study_api import (
    INTERNAL_ERROR_TEXT,
    _is_json_type,
    _read_json_object,
    _reject_query,
    json_error,
)

DECK_ID_RE = re.compile(r"[a-z2-7]{12}")
TRASH_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}-[0-9]{8}T[0-9]{6}Z(?:-[0-9]{1,3})?")
DECK_NAME_MAX = 500
CONFIRM_PERMANENT = "permanent"


class ConflictError(BackendError):
    """The request is fine but clashes with the current state (for example a taken name)."""

    code = "conflict"
    status = 409


class DeckManagementUnavailableError(BackendError):
    code = "not_implemented"
    status = 501


@runtime_checkable
class DeckManagementBackend(Protocol):
    """Optional part of a backend. All calls are synchronous and one at a time."""

    def delete_deck(self, deck_id: str) -> dict[str, Any]:
        """Move the deck, its sub decks and their notes to the trash. Return
        ``{trash_id, name, decks, notes, cards}``. Raise ``NotFoundError`` for an unknown deck."""
        ...

    def list_trash(self) -> list[dict[str, Any]]:
        """Items newest first: ``{trash_id, name, deleted_at, notes, decks, broken}``."""
        ...

    def restore_trash(self, trash_id: str) -> dict[str, Any]:
        """Put an item back. A name that is taken gets a safe new name. Return
        ``{name, renamed, decks, notes_restored, notes_skipped}``."""
        ...

    def purge_trash(self, trash_id: str) -> dict[str, Any]:
        """Remove an item for good. The learning history is not touched."""
        ...

    def rename_deck(self, deck_id: str, new_name: str) -> dict[str, Any]:
        """Rename the deck (``A::B`` moves it). Sub decks follow. Raise ``ConflictError`` when
        the name is taken. Return ``{deck_id, name}``."""
        ...

    def reset_deck(self, deck_id: str) -> dict[str, Any]:
        """Make every card of the deck and its sub decks new again. Return ``{cards_reset}``."""
        ...


def clean_deck_name(raw: Any) -> str:
    """Check a deck name from a request: text, no control characters, no empty part."""
    if not isinstance(raw, str):
        raise BadRequestError("name must be a string.")
    name = raw.strip()
    if not name or len(name) > DECK_NAME_MAX:
        raise BadRequestError("name must have 1 to 500 characters.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise BadRequestError("name must not contain control characters.")
    if any(not part.strip() for part in name.split("::")):
        raise BadRequestError("name must not have an empty part between '::'.")
    return name


def _deck_id(request: Request) -> str:
    value = request.path_params["id"]
    if DECK_ID_RE.fullmatch(value) is None:
        raise BadRequestError("The deck id is not valid.")
    return value


def _trash_id(request: Request) -> str:
    value = request.path_params["id"]
    if TRASH_ID_RE.fullmatch(value) is None:
        raise BadRequestError("The trash id is not valid.")
    return value


async def _optional_object(request: Request) -> dict[str, Any]:
    """A JSON object body, or ``{}`` when the body is empty."""
    if not (await request.body()).strip():
        return {}
    if not _is_json_type(request):
        raise BadRequestError("Send the body as application/json.")
    return await _read_json_object(request)


class DeckApi:
    """The routes for one backend. ``call`` runs a method under the lock of the study routes."""

    def __init__(self, backend: Any, *, call: Callable[..., Any], logger: Any) -> None:
        self.backend = backend
        self._call = call
        self._logger = logger

    def routes(self) -> list[Route]:
        return [
            Route("/api/decks/{id}/delete", self._guard(self._delete), methods=["POST"]),
            Route("/api/decks/{id}/rename", self._guard(self._rename), methods=["POST"]),
            Route("/api/decks/{id}/reset", self._guard(self._reset), methods=["POST"]),
            Route("/api/trash", self._guard(self._list), methods=["GET"]),
            Route("/api/trash/{id}/restore", self._guard(self._restore), methods=["POST"]),
            Route("/api/trash/{id}", self._guard(self._purge), methods=["DELETE"]),
        ]

    def _guard(
        self, handler: Callable[[Request, DeckManagementBackend], Awaitable[Response]]
    ) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            if self.backend is None:
                return json_error(
                    "backend_unavailable", "No collection is open in this app yet.", 503
                )
            try:
                if not isinstance(self.backend, DeckManagementBackend):
                    raise DeckManagementUnavailableError("This collection cannot manage decks yet.")
                return await handler(request, self.backend)
            except BackendError as exc:
                return JSONResponse(
                    {"error": exc.code, "message": exc.message, "detail": exc.detail},
                    status_code=exc.status,
                )
            except BodyTooLargeError:
                raise
            except Exception:
                self._logger.exception("deck route failed: %s", request.url.path)
                return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)

        return wrapped

    async def _delete(self, request: Request, backend: DeckManagementBackend) -> Response:
        _reject_query(request, set())
        deck_id = _deck_id(request)
        data = await _optional_object(request)
        if data:
            raise BadRequestError("This route takes no body fields.")
        return JSONResponse(await self._call(backend.delete_deck, deck_id))

    async def _list(self, request: Request, backend: DeckManagementBackend) -> Response:
        _reject_query(request, set())
        items = await self._call(backend.list_trash)
        return JSONResponse({"items": items}, headers={"Cache-Control": "no-store"})

    async def _restore(self, request: Request, backend: DeckManagementBackend) -> Response:
        _reject_query(request, set())
        trash_id = _trash_id(request)
        if await _optional_object(request):
            raise BadRequestError("This route takes no body fields.")
        return JSONResponse(await self._call(backend.restore_trash, trash_id))

    async def _purge(self, request: Request, backend: DeckManagementBackend) -> Response:
        _reject_query(request, {"confirm"})
        trash_id = _trash_id(request)
        if request.query_params.get("confirm") != CONFIRM_PERMANENT:
            raise BadRequestError(
                "Deleting for good cannot be undone. Send ?confirm=permanent to confirm."
            )
        return JSONResponse(await self._call(backend.purge_trash, trash_id))

    async def _rename(self, request: Request, backend: DeckManagementBackend) -> Response:
        _reject_query(request, set())
        deck_id = _deck_id(request)
        data = await _read_json_object(request)
        if set(data) != {"name"}:
            raise BadRequestError("The JSON body must have exactly these keys: name")
        name = clean_deck_name(data["name"])
        return JSONResponse(await self._call(backend.rename_deck, deck_id, name))

    async def _reset(self, request: Request, backend: DeckManagementBackend) -> Response:
        _reject_query(request, set())
        deck_id = _deck_id(request)
        data = await _read_json_object(request)
        if set(data) != {"confirm"} or data["confirm"] is not True:  # not ``1``: 1 == True
            raise BadRequestError('Resetting cannot be undone. Send {"confirm": true} to confirm.')
        return JSONResponse(await self._call(backend.reset_deck, deck_id))
