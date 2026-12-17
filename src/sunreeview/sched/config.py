"""Effective scheduler settings of a deck: the four-layer merge of contract 6.7 and 7.7.

The layers, weakest first, are the teacher preset (``presets/<preset_id>.json`` of the deck
repository), ``cfg all``, ``cfg p:<preset>`` and ``cfg d:<deck>`` of the folded learner state.
Every function here is pure: it reads no file and no clock. The caller passes the folded
``cfg`` register (``fold.State.cfg``, the ``cfg`` cache table) and the parsed preset.

Learner ``cfg`` events carry only the keys of contract 6.7 (``rollover``, ``fsrs``,
``new_limit``, ``review_limit``, ``dr``, ``fsrs_params``). All other values of ``SchedConfig``
(steps, intervals, ease, bonuses) can only come from the preset, so the settings screen writes
them to the preset file and never to the event log.

A preset may list ``"locked": [field, ...]``. The ``cfg`` lines of a locked field are ignored
(contract 12.1). A preset is untrusted input: an invalid value is skipped and reported, it
never raises.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sunreeview.sched.types import SchedConfig

SOURCE_DEFAULT = "default"
SOURCE_TEACHER = "teacher"
SOURCE_LEARNER = "learner"

STEPS_MAX_COUNT = 20
STEP_MAX_MINUTES = 43_200.0  # 30 days


class SettingError(ValueError):
    """A setting value that is not allowed. ``str(exc)`` is a short English reason."""


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _int_range(lo: int, hi: int) -> Callable[[Any], int]:
    def check(value: Any) -> int:
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, bool) or not isinstance(value, int):
            raise SettingError("must be a whole number")
        if not lo <= value <= hi:
            raise SettingError(f"must be {lo}-{hi}")
        return value

    return check


def _float_range(lo: float, hi: float) -> Callable[[Any], float]:
    def check(value: Any) -> float:
        if not _is_number(value):
            raise SettingError("must be a number")
        if not lo <= value <= hi:
            raise SettingError(f"must be {lo}-{hi}")
        return float(value)

    return check


def _steps(value: Any) -> tuple[float, ...]:
    if isinstance(value, str) or not isinstance(value, list | tuple):
        raise SettingError("must be a list of minutes")
    if len(value) > STEPS_MAX_COUNT:
        raise SettingError(f"at most {STEPS_MAX_COUNT} steps")
    out: list[float] = []
    for item in value:
        if not _is_number(item):
            raise SettingError("every step must be a number of minutes")
        if not 0 < item <= STEP_MAX_MINUTES:
            raise SettingError(f"every step must be above 0 and at most {STEP_MAX_MINUTES:g}")
        out.append(float(item))
    return tuple(out)


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise SettingError("must be true or false")
    return value


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """One editable ``SchedConfig`` field.

    ``cfg_key`` is the contract 6.7 key that can override it (``None``: preset only).
    ``cfg_scopes`` lists the scope kinds of that key. ``preset_ok`` says whether the preset may
    carry it (the algorithm switch is the learner's, so ``fsrs_enabled`` is not).
    """

    name: str
    kind: str  # int, float, steps, bool
    lo: float | None
    hi: float | None
    check: Callable[[Any], Any]
    cfg_key: str | None = None
    cfg_scopes: tuple[str, ...] = ()
    preset_ok: bool = True


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("new_per_day", "int", 0, 9999, _int_range(0, 9999), "new_limit", ("d", "p")),
    FieldSpec("review_per_day", "int", 0, 9999, _int_range(0, 9999), "review_limit", ("d", "p")),
    FieldSpec("learn_steps_min", "steps", None, None, _steps),
    FieldSpec("relearn_steps_min", "steps", None, None, _steps),
    FieldSpec("graduating_interval_days", "int", 1, 36500, _int_range(1, 36500)),
    FieldSpec("easy_interval_days", "int", 1, 36500, _int_range(1, 36500)),
    FieldSpec("starting_ease", "int", 1300, 10000, _int_range(1300, 10000)),
    FieldSpec("easy_bonus", "float", 1.0, 5.0, _float_range(1.0, 5.0)),
    FieldSpec("hard_interval", "float", 0.5, 2.0, _float_range(0.5, 2.0)),
    FieldSpec("interval_modifier", "float", 0.5, 2.0, _float_range(0.5, 2.0)),
    FieldSpec("max_interval_days", "int", 1, 36500, _int_range(1, 36500)),
    FieldSpec("lapse_new_interval", "float", 0.0, 1.0, _float_range(0.0, 1.0)),
    FieldSpec("fsrs_enabled", "bool", None, None, _bool, "fsrs", ("all",), preset_ok=False),
    FieldSpec(
        "desired_retention",
        "float",
        0.70,
        0.99,
        _float_range(0.70, 0.99),
        "dr",
        ("all", "d", "p"),
    ),
    FieldSpec("rollover_hour", "int", 0, 23, _int_range(0, 23), "rollover", ("all",), False),
)
FIELD_BY_NAME: dict[str, FieldSpec] = {spec.name: spec for spec in FIELDS}
_CFG_TO_FIELD: dict[str, FieldSpec] = {s.cfg_key: s for s in FIELDS if s.cfg_key}

DEFAULTS = SchedConfig()


@dataclass(frozen=True, slots=True)
class EffectiveConfig:
    """The merged settings of one deck.

    ``sources`` maps every editable field to ``default``, ``teacher`` or ``learner``.
    ``locked`` are the fields the teacher locked. ``warnings`` list preset values that were
    skipped (an untrusted file never raises).
    """

    config: SchedConfig
    sources: dict[str, str]
    locked: frozenset[str]
    warnings: tuple[str, ...] = ()


def validate_value(name: str, value: Any) -> Any:
    """Check one value of a field and return it in its stored form. Raise ``SettingError``."""
    spec = FIELD_BY_NAME.get(name)
    if spec is None:
        raise SettingError("unknown setting")
    return spec.check(value)


def _scope_kind(scope: str) -> str:
    return "all" if scope == "all" else scope.partition(":")[0]


def parse_preset(raw: Mapping[str, Any] | None) -> tuple[dict[str, Any], frozenset[str], list[str]]:
    """The valid field values, the locked field names and the warnings of a preset mapping."""
    if not isinstance(raw, Mapping):
        return {}, frozenset(), []
    values: dict[str, Any] = {}
    warnings: list[str] = []
    for name, value in raw.items():
        if name == "locked":
            continue
        spec = FIELD_BY_NAME.get(name) if isinstance(name, str) else None
        if spec is None or not spec.preset_ok:
            continue
        try:
            values[name] = spec.check(list(value) if isinstance(value, tuple) else value)
        except SettingError as exc:
            warnings.append(f"preset value {name} skipped: {exc}")
    locked_raw = raw.get("locked")
    locked = frozenset(
        item
        for item in (locked_raw if isinstance(locked_raw, list) else [])
        if item in FIELD_BY_NAME
    )
    return values, locked, warnings


def effective_config(
    cfg: Mapping[tuple[str, str], Any],
    *,
    deck_id: str | None = None,
    preset_id: str | None = None,
    preset: Mapping[str, Any] | None = None,
    utc_offset_min: int = 0,
    strict: bool = False,
) -> EffectiveConfig:
    """Merge preset, ``cfg all``, ``cfg p:<preset_id>`` and ``cfg d:<deck_id>`` (in this order).

    ``cfg`` maps ``(key, scope)`` to the folded value. An invalid cfg value (a hand-edited
    file) is skipped like an invalid preset value. If the merged values do not make a valid
    ``SchedConfig`` (for example a graduating interval above the maximum), the preset layer is
    dropped, then the learner layers, so the result is always usable. With ``strict`` the
    combination raises ``SettingError`` instead (used before a write).
    """
    preset_values, locked, warnings = parse_preset(preset)
    scopes = ["all"]
    if preset_id is not None:
        scopes.append(f"p:{preset_id}")
    if deck_id is not None:
        scopes.append(f"d:{deck_id}")

    teacher: dict[str, Any] = dict(preset_values)
    learner: dict[str, Any] = {}
    for scope in scopes:
        for key, spec in _CFG_TO_FIELD.items():
            if (key, scope) not in cfg or spec.name in locked:
                continue
            if _scope_kind(scope) not in spec.cfg_scopes:
                continue
            value = cfg[(key, scope)]
            if value is None:
                continue
            try:
                learner[spec.name] = spec.check(value)
            except SettingError as exc:
                warnings.append(f"cfg {key} {scope} skipped: {exc}")
        fsrs_params = cfg.get(("fsrs_params", scope))
        if isinstance(fsrs_params, list | tuple) and len(fsrs_params) in (17, 19, 21):
            learner["fsrs_params"] = tuple(float(x) for x in fsrs_params)

    base = {"utc_offset_min": utc_offset_min}
    for layers in ((teacher, learner), ({}, learner), (teacher, {}), ({}, {})):
        merged = {**base, **layers[0], **layers[1]}
        try:
            config = SchedConfig(**merged)
        except (ValueError, TypeError) as exc:
            if strict:
                raise SettingError(str(exc)) from exc
            warnings.append(f"settings layer dropped: {exc}")
            continue
        used_teacher = set(layers[0])
        used_learner = set(layers[1])
        break
    else:  # pragma: no cover - the defaults are always valid
        raise AssertionError("default SchedConfig is invalid")

    sources = {
        spec.name: (
            SOURCE_LEARNER
            if spec.name in used_learner
            else SOURCE_TEACHER
            if spec.name in used_teacher
            else SOURCE_DEFAULT
        )
        for spec in FIELDS
    }
    return EffectiveConfig(config, sources, locked, tuple(warnings))


def config_values(config: SchedConfig) -> dict[str, Any]:
    """The editable fields of a ``SchedConfig`` as JSON-ready values (tuples become lists)."""
    out: dict[str, Any] = {}
    for spec in FIELDS:
        value = getattr(config, spec.name)
        out[spec.name] = list(value) if isinstance(value, tuple) else value
    return out


def default_values() -> dict[str, Any]:
    return config_values(DEFAULTS)
