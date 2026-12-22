"""JSON routes of the reviewer actions that change the collection (Anki's reviewer keys).

    POST /api/study/undo      {deck?}
    POST /api/study/bury      {card_id, scope: "card"|"note", deck?}
    POST /api/study/suspend   {card_id, scope: "card"|"note", deck?}
    POST /api/study/mark      {card_id}              toggles the mark of the note
    POST /api/study/flag      {card_id, flag: 0..7}  0 removes the flag
    POST /api/study/forget    {card_id, deck?}
    POST /api/study/set_due   {card_id, spec, deck?} ``spec`` is ``3``, ``0``, ``1-7``, ``3!``
    GET  /api/study/card_info?card_id=...

``deck`` is the deck the study screen works on (``null``: all decks). The actions that change
the queue (undo, bury, suspend, forget, set_due) answer with ``next``, the new study state, so
the screen needs no second request. The routes use the plumbing of ``StudyApi`` (guard, lock,
frame URLs). A backend that does not implement ``StudyActions`` gets 501 ``not_implemented``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from collections.abc import Set as AbstractSet
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview.ids import is_card_key
from sunreeview.web.backend import (
    FLAG_MAX,
    ActionOutcome,
    BadRequestError,
    NotImplementedBackendError,
    StudyActions,
    StudyBackend,
)
from sunreeview.web.study_api import StudyApi, _read_json_object, _reject_query

SET_DUE_RE = re.compile(r"\d{1,4}(-\d{1,4})?!?")
# Same bound as the local backend; a larger value is a typo, not a wish to study more.
EXTEND_MAX = 10_000


def _actions_of(backend: StudyBackend) -> StudyActions:
    if not isinstance(backend, StudyActions):
        raise NotImplementedBackendError("This backend does not support study actions yet.")
    return backend


def _check_keys(
    data: dict[str, Any], required: set[str], optional: AbstractSet[str] = frozenset()
) -> None:
    keys = set(data)
    if not required <= keys or not keys <= required | optional:
        wanted = ", ".join(sorted(required)) + (
            " (and optionally " + ", ".join(sorted(optional)) + ")" if optional else ""
        )
        raise BadRequestError("The JSON body must have these keys: " + wanted)


def _card_id(data: dict[str, Any]) -> str:
    value = data["card_id"]
    if not isinstance(value, str) or not is_card_key(value):
        raise BadRequestError("card_id is not a card key.")
    return value


def _deck_id(data: dict[str, Any]) -> str | None:
    value = data.get("deck")
    if value is None:
        return None
    if not isinstance(value, str) or not 0 < len(value) <= 128:
        raise BadRequestError("deck is not valid.")
    return value


def _scope(data: dict[str, Any]) -> str:
    value = data["scope"]
    if value not in ("card", "note"):
        raise BadRequestError('scope must be "card" or "note".')
    return value


def action_routes(study: StudyApi) -> list[Route]:
    """The action routes of ``study``'s backend (mounted by ``web.app.create_app``)."""

    async def with_next(
        outcome: ActionOutcome, backend: StudyBackend, deck_id: str | None
    ) -> Response:
        state = await study._call(backend.next_card, deck_id)
        body = outcome.to_dict()
        body["next"] = study._state_body(state)
        return JSONResponse(body)

    async def undo(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, set(), {"deck"})
        outcome = await study._call(_actions_of(backend).undo)
        return await with_next(outcome, backend, _deck_id(data))

    async def bury(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, {"card_id", "scope"}, {"deck"})
        actions = _actions_of(backend)
        outcome = await study._call(actions.bury, _card_id(data), scope=_scope(data))
        return await with_next(outcome, backend, _deck_id(data))

    async def suspend(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, {"card_id", "scope"}, {"deck"})
        actions = _actions_of(backend)
        outcome = await study._call(actions.suspend, _card_id(data), scope=_scope(data))
        return await with_next(outcome, backend, _deck_id(data))

    async def mark(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, {"card_id"})
        outcome = await study._call(_actions_of(backend).toggle_mark, _card_id(data))
        return JSONResponse(outcome.to_dict())

    async def flag(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, {"card_id", "flag"})
        value = data["flag"]
        if type(value) is not int or not 0 <= value <= FLAG_MAX:
            raise BadRequestError(f"flag must be an integer from 0 to {FLAG_MAX}.")
        outcome = await study._call(_actions_of(backend).set_flag, _card_id(data), value)
        return JSONResponse(outcome.to_dict())

    async def forget(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, {"card_id"}, {"deck"})
        outcome = await study._call(_actions_of(backend).forget, _card_id(data))
        return await with_next(outcome, backend, _deck_id(data))

    async def set_due(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, {"card_id", "spec"}, {"deck"})
        spec = data["spec"]
        if not isinstance(spec, str) or SET_DUE_RE.fullmatch(spec) is None:
            raise BadRequestError('spec must look like "3", "0", "1-7" or "3!".')
        outcome = await study._call(_actions_of(backend).set_due, _card_id(data), spec)
        return await with_next(outcome, backend, _deck_id(data))

    async def extend(request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _check_keys(data, set(), {"new", "review", "deck"})
        counts = {}
        for key in ("new", "review"):
            value = data.get(key, 0)
            if type(value) is not int or not 0 <= value <= EXTEND_MAX:
                raise BadRequestError(f"{key} must be an integer from 0 to {EXTEND_MAX}.")
            counts[key] = value
        if counts["new"] == 0 and counts["review"] == 0:
            raise BadRequestError("new or review must be above 0.")
        result = await study._call(
            _actions_of(backend).extend_limits,
            _deck_id(data),
            new=counts["new"],
            rev=counts["review"],
        )
        state = await study._call(backend.next_card, _deck_id(data))
        body = {"action": "extend", **result, "next": study._state_body(state)}
        return JSONResponse(body)

    async def card_info(request: Request, backend: StudyBackend) -> Response:
        _reject_query(request, {"card_id"})
        values = request.query_params.getlist("card_id")
        if len(values) != 1 or not is_card_key(values[0]):
            raise BadRequestError("card_id is missing or not a card key.")
        info = await study._call(_actions_of(backend).card_info, values[0])
        return JSONResponse(info.to_dict())

    def mount(
        path: str, handler: Callable[[Request, StudyBackend], Awaitable[Response]], method: str
    ) -> Route:
        return Route(path, study._guard(handler), methods=[method])

    return [
        mount("/api/study/undo", undo, "POST"),
        mount("/api/study/bury", bury, "POST"),
        mount("/api/study/suspend", suspend, "POST"),
        mount("/api/study/mark", mark, "POST"),
        mount("/api/study/flag", flag, "POST"),
        mount("/api/study/forget", forget, "POST"),
        mount("/api/study/set_due", set_due, "POST"),
        mount("/api/study/extend", extend, "POST"),
        mount("/api/study/card_info", card_info, "GET"),
    ]
