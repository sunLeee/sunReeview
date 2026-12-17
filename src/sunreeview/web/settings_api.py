"""Routes of the study settings screen: ``GET`` and ``POST`` ``/api/settings``.

The screen itself is ``/static/options.html?deck=<deck_id>`` (link it from the deck list or
the settings dialog). A backend takes part by providing the optional ``SettingsBackend``
methods. Without them every route answers 501.

``GET /api/settings?deck=<id>`` returns the effective values of the deck and where each value
comes from (``default``, ``teacher`` or ``learner``). ``POST /api/settings`` takes
``{"deck": id, "changes": {field: value | null}}``. ``null`` resets a field to what the
layer below gives. All values are checked first. Then the writes happen: a ``cfg`` line for the
fields that contract 6.7 allows (limits, retention, FSRS switch, rollover) and a preset
update for the others (steps, intervals, ease). An invalid value writes nothing at all.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview.sched import config as sc
from sunreeview.web.backend import BackendError, BadRequestError
from sunreeview.web.security import BodyTooLargeError
from sunreeview.web.study_api import (
    INTERNAL_ERROR_TEXT,
    _read_json_object,
    _reject_query,
    _require_keys,
    json_error,
)

_ID_RE = re.compile(r"^[a-z2-7]{12}$")
# Contract 12.1 point 5: until the FSRS parity gate has passed, the screen warns.
FSRS_PARITY_GATE_PASSED = False


class SettingsUnavailableError(BackendError):
    code = "settings_unavailable"
    status = 501


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsInputs:
    """What the merge needs for one deck: the folded ``cfg`` register and the teacher preset.

    ``preset_id`` is ``None`` for a deck without a preset (then the preset-only fields cannot
    be saved). ``preset`` is the parsed preset JSON, ``None`` if the file does not exist.
    """

    deck_id: str
    deck_name: str
    preset_id: str | None
    preset: Mapping[str, Any] | None
    cfg: Mapping[tuple[str, str], Any] = field(default_factory=dict)
    utc_offset_min: int = 0


@runtime_checkable
class SettingsBackend(Protocol):
    """Optional part of a backend. All calls are synchronous and one at a time."""

    def settings_inputs(self, deck_id: str) -> SettingsInputs:
        """Raise ``NotFoundError`` for an unknown deck."""
        ...

    def write_cfg(self, key: str, scope: str, val: Any) -> None:
        """Append one ``cfg`` event (contract 6.7). ``val`` ``None`` clears the key."""
        ...

    def write_preset(self, preset_id: str, values: Mapping[str, Any]) -> None:
        """Update the preset: a field with value ``None`` is removed, the rest is set."""
        ...


def _cfg_target(spec: sc.FieldSpec, deck_id: str) -> tuple[str, str]:
    """The ``(key, scope)`` a learner edit of a cfg-capable field is written to."""
    assert spec.cfg_key is not None
    scope = "all" if "d" not in spec.cfg_scopes else f"d:{deck_id}"
    return spec.cfg_key, scope


def build_view(inputs: SettingsInputs) -> dict[str, Any]:
    """The JSON body of ``GET /api/settings``."""
    eff = sc.effective_config(
        inputs.cfg,
        deck_id=inputs.deck_id,
        preset_id=inputs.preset_id,
        preset=inputs.preset,
        utc_offset_min=inputs.utc_offset_min,
    )
    meta = {
        spec.name: {
            "kind": spec.kind,
            "min": spec.lo,
            "max": spec.hi,
            "writes": "cfg" if spec.cfg_key else "preset",
        }
        for spec in sc.FIELDS
    }
    return {
        "deck_id": inputs.deck_id,
        "deck_name": inputs.deck_name,
        "preset_id": inputs.preset_id,
        "values": sc.config_values(eff.config),
        "sources": eff.sources,
        "defaults": sc.default_values(),
        "locked": sorted(eff.locked),
        "meta": meta,
        "fsrs_parity_warning": not FSRS_PARITY_GATE_PASSED,
        "warnings": list(eff.warnings),
    }


@dataclass(frozen=True, slots=True)
class PlannedWrites:
    cfg: tuple[tuple[str, str, Any], ...]
    preset: dict[str, Any]


def plan_changes(inputs: SettingsInputs, changes: Mapping[str, Any]) -> PlannedWrites:
    """Check ``changes`` and decide the writes. Raise ``BadRequestError`` and write nothing
    if any value is wrong, locked, has no place to be saved, or breaks the merged config."""
    errors: dict[str, str] = {}
    cfg_writes: list[tuple[str, str, Any]] = []
    preset_writes: dict[str, Any] = {}
    new_cfg = dict(inputs.cfg)
    new_preset = copy.deepcopy(dict(inputs.preset)) if inputs.preset is not None else None
    _, locked, _ = sc.parse_preset(inputs.preset)

    for name, raw in changes.items():
        spec = sc.FIELD_BY_NAME.get(name) if isinstance(name, str) else None
        if spec is None:
            errors[str(name)[:40]] = "unknown setting"
            continue
        if name in locked:
            errors[name] = "locked by the teacher"
            continue
        try:
            value = None if raw is None else spec.check(raw)
        except sc.SettingError as exc:
            errors[name] = str(exc)
            continue
        stored = list(value) if isinstance(value, tuple) else value
        if spec.cfg_key is not None:
            key, scope = _cfg_target(spec, inputs.deck_id)
            if new_cfg.get((key, scope)) == stored or (
                stored is None and (key, scope) not in new_cfg
            ):
                continue
            cfg_writes.append((key, scope, stored))
            if stored is None:
                new_cfg.pop((key, scope), None)
            else:
                new_cfg[(key, scope)] = stored
        else:
            if inputs.preset_id is None:
                errors[name] = "this deck has no preset to save the value in"
                continue
            current = (inputs.preset or {}).get(name)
            if current == stored or (stored is None and name not in (inputs.preset or {})):
                continue
            preset_writes[name] = stored
            new_preset = new_preset if new_preset is not None else {}
            if stored is None:
                new_preset.pop(name, None)
            else:
                new_preset[name] = stored

    if not errors:
        try:
            sc.effective_config(
                new_cfg,
                deck_id=inputs.deck_id,
                preset_id=inputs.preset_id,
                preset=new_preset,
                utc_offset_min=inputs.utc_offset_min,
                strict=True,
            )
        except sc.SettingError as exc:
            errors["_combination"] = str(exc)
    if errors:
        raise BadRequestError("Some values are not allowed.", detail={"fields": errors})
    return PlannedWrites(tuple(cfg_writes), preset_writes)


class SettingsApi:
    """The two routes. ``call`` runs a backend method under the lock of the study routes."""

    def __init__(self, backend: Any, *, call: Callable[..., Any], logger: Any) -> None:
        self.backend = backend
        self._call = call
        self._logger = logger

    def routes(self) -> list[Route]:
        return [
            Route("/api/settings", self._get, methods=["GET"]),
            Route("/api/settings", self._post, methods=["POST"]),
        ]

    async def _run(self, request: Request, handler: Callable[..., Any]) -> Response:
        if self.backend is None:
            return json_error("backend_unavailable", "No collection is open in this app yet.", 503)
        try:
            if not isinstance(self.backend, SettingsBackend):
                raise SettingsUnavailableError("This collection has no editable settings yet.")
            return await handler(request, self.backend)
        except BackendError as exc:
            return JSONResponse(
                {"error": exc.code, "message": exc.message, "detail": exc.detail},
                status_code=exc.status,
            )
        except BodyTooLargeError:
            raise
        except Exception:
            self._logger.exception("settings route failed: %s", request.url.path)
            return json_error("internal_error", INTERNAL_ERROR_TEXT, 500)

    async def _get(self, request: Request) -> Response:
        return await self._run(request, self._do_get)

    async def _post(self, request: Request) -> Response:
        return await self._run(request, self._do_post)

    async def _do_get(self, request: Request, backend: SettingsBackend) -> Response:
        _reject_query(request, {"deck"})
        decks = request.query_params.getlist("deck")
        if len(decks) != 1 or not _ID_RE.fullmatch(decks[0]):
            raise BadRequestError("The deck parameter is required and must be a deck id.")
        inputs = await self._call(backend.settings_inputs, decks[0])
        return JSONResponse(build_view(inputs))

    async def _do_post(self, request: Request, backend: SettingsBackend) -> Response:
        data = await _read_json_object(request)
        _require_keys(data, {"deck", "changes"})
        deck, changes = data["deck"], data["changes"]
        if not isinstance(deck, str) or not _ID_RE.fullmatch(deck):
            raise BadRequestError("deck must be a deck id.")
        if not isinstance(changes, dict) or not changes or len(changes) > 32:
            raise BadRequestError("changes must be an object with 1 to 32 settings.")
        body = await self._call(self._apply, backend, deck, changes)
        return JSONResponse(body)

    @staticmethod
    def _apply(backend: SettingsBackend, deck: str, changes: dict[str, Any]) -> dict[str, Any]:
        inputs = backend.settings_inputs(deck)
        planned = plan_changes(inputs, changes)
        if planned.preset and inputs.preset_id is not None:
            backend.write_preset(inputs.preset_id, planned.preset)
        for key, scope, val in planned.cfg:
            backend.write_cfg(key, scope, val)
        return build_view(backend.settings_inputs(deck))
