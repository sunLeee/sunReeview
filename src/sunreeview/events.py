"""Event lines of the sunReeview data contract (section 6).

An event is one JSON line in ``learners/<id>/events/<device>/<YYYY-MM>[.pN].jsonl``.
There are four kinds: ``rev`` (review answer), ``ovr`` (learner override), ``undo``
(compensating event) and ``cfg`` (learner setting).

This module provides

* frozen dataclasses for each kind (``Rev``, ``Ovr``, ``Undo``, ``Cfg``) plus ``After``,
* a strict parser and validator (``parse_line``, ``parse_jsonl``) that rejects with the
  contract's codes (``E_SCHEMA``, ``E_SIZE``, ``E_FORMAT``, ``E_SEQ``, ``E_TS``, ``E_PATH``),
* a byte-deterministic canonical serializer (``serialize_line``),
* the sort key, the ``ts`` writing rule, and the contract limits.

Only the standard library is used. The device id and learner id are not part of a line;
callers pass the device id (taken from the file path) where a rule depends on it.
"""

from __future__ import annotations

import json
import math
import re
import time
from bisect import bisect_left
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

from sunreeview.ids import (
    ANY_DEVICE_ID_RE,
    BS_ITEM_RE,
    CARD_KEY_RE,
    DECK_ID_RE,
    GITHUB_ID_RE,
    NOTE_ID_RE,
    event_id,
)

# ---------------------------------------------------------------------------
# Constants and limits (contract 6.1, 6.2, 6.9, 11.3)
# ---------------------------------------------------------------------------

EVENT_SCHEMA_VERSION = 1
"""Highest event ``v`` this code understands (``course.json`` ``v_max`` is 1)."""

LINE_MAX_BYTES = 4096
"""A line, including its terminating LF, is at most this many bytes."""

MAX_JSON_DEPTH = 4
"""The top-level object has depth 1; anything nested deeper than 4 is rejected."""

FLOAT_DIGITS = 6
FLOAT_ABS_MAX = 1e9
"""Largest magnitude of any float field. Real stability, difficulty and weights are far below."""
SAFE_INT_MAX = 2**53 - 1
TS_MIN = 1_700_000_000_000
TS_FUTURE_MS = 600_000
MAX_BS_ITEMS = 20
MS_MAX = 3_600_000
FAC_MAX = 10_000
OFF_MIN, OFF_MAX = -840, 840
PART_MAX_BYTES = 524_288
PART_MAX_NUMBER = 99

ERROR_CODES = frozenset(
    {
        "E_SCHEMA",
        "E_SIZE",
        "E_FORMAT",
        "E_SEQ",
        "E_TS",
        "E_PATH",
        "E_APPEND",
        "E_AUTHOR",
    }
)


@dataclass(frozen=True, slots=True)
class Limits:
    """The limits of contract 11.3. Operators change them through ``course.json``."""

    line_bytes: int = LINE_MAX_BYTES
    part_bytes: int = PART_MAX_BYTES
    profile_bytes: int = 4096
    devices_per_learner: int = 32
    submit_lines: int = 10_000
    submit_bytes: int = 4 * 1024 * 1024
    learner_bytes: int = 134_217_728
    pending_branch_bytes: int = 262_144
    ts_future_ms: int = TS_FUTURE_MS
    ts_min: int = TS_MIN


DEFAULT_LIMITS = Limits()

SCHEMA_DIR = Path(__file__).resolve().parent / "schema"
SCHEMA_FILES = (
    "common.schema.json",
    "after.schema.json",
    "rev.schema.json",
    "ovr.schema.json",
    "undo.schema.json",
    "cfg.schema.json",
    "event.schema.json",
)


class EventError(ValueError):
    """A line or event broke a contract rule.

    ``code`` is one of the contract's rejection codes (11.3). ``field`` names the
    offending field when known, ``line_no`` the 1-based line of a file when known.
    """

    def __init__(
        self, code: str, detail: str, *, field: str | None = None, line_no: int | None = None
    ) -> None:
        self.code = code
        self.detail = detail
        self.field = field
        self.line_no = line_no
        super().__init__(self._format())

    def _format(self) -> str:
        where = f"line {self.line_no}: " if self.line_no is not None else ""
        name = f"{self.field}: " if self.field else ""
        return f"{where}{self.code}: {name}{self.detail}"

    def at_line(self, line_no: int) -> EventError:
        return EventError(self.code, self.detail, field=self.field, line_no=line_no)


def _err(field: str | None, detail: str, code: str = "E_SCHEMA") -> EventError:
    return EventError(code, detail, field=field)


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

REV_KEYS = (
    "card",
    "rating",
    "rk",
    "fq",
    "did",
    "odid",
    "ms",
    "ivl",
    "lastivl",
    "fac",
    "rr",
    "day",
    "off",
    "sched",
    "cv",
    "bs",
    "lk",
    "pe",
    "after",
)
REV_REQUIRED = ("card", "rating", "rk", "ms", "ivl", "lastivl", "fac", "sched")
REV_REQUIRED_NON_IMPORT = ("fq", "did", "day", "off", "cv", "after")
AFTER_KEYS = (
    "ty",
    "qu",
    "due",
    "ivl",
    "fac",
    "left",
    "s",
    "d",
    "dr",
    "dec",
    "lrt",
    "pos",
    "odue",
)
AFTER_REQUIRED = ("ty", "qu", "due", "ivl", "fac", "left", "s", "d")
# Key order of ``ovr`` follows the example lines of 6.8 (``pe`` before ``after``).
OVR_KEYS = ("op", "tgt", "val", "pe", "after", "day", "off")
UNDO_KEYS = ("tgt", "td", "to")
CFG_KEYS = ("key", "scope", "val")
COMMON_KEYS = ("v", "seq", "ts", "k")

FQ_VALUES = ("new", "learn", "day", "review")
SCHED_VALUES = ("sm2", "fsrs6", "import")
OVR_OPS = ("susp", "bury", "flag", "tag", "sched", "extend")
TAG_NAMES = ("marked", "leech")
SCHED_WHY = ("forget", "setdue", "repos", "resched", "import")
EVENT_KINDS = ("rev", "ovr", "undo", "cfg")

_CARD_OPS = frozenset({"susp", "bury", "flag", "sched"})


@dataclass(frozen=True, slots=True, kw_only=True)
class After:
    """Full scheduling state after an answer or a ``sched`` override (6.4)."""

    ty: int
    qu: int
    due: int | str | None
    ivl: int
    fac: int
    left: int
    s: float | None
    d: float | None
    dr: float | None = None
    dec: float | None = None
    lrt: int | None = None
    pos: int | None = None
    odue: int | None = None
    nulls: frozenset[str] = frozenset()
    """Optional keys that were written as an explicit ``null`` (kept for byte fidelity)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class TagVal:
    n: str
    on: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SchedVal:
    why: str
    rc: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtendVal:
    new: int
    rev: int


OvrVal = bool | int | TagVal | SchedVal | ExtendVal
CfgVal = bool | int | float | str | tuple[float, ...] | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Rev:
    """A review answer (6.3). Fields marked (*) in the contract are optional on import devices."""

    k: ClassVar[str] = "rev"
    v: int = EVENT_SCHEMA_VERSION
    seq: int
    ts: int
    card: str
    rating: int
    rk: int
    ms: int
    ivl: int
    lastivl: int
    fac: int
    sched: str
    fq: str | None = None
    did: str | None = None
    odid: str | None = None
    rr: float | None = None
    day: str | None = None
    off: int | None = None
    cv: str | None = None
    bs: tuple[str, ...] | None = None
    lk: int | None = None
    pe: str | None = None
    after: After | None = None
    nulls: frozenset[str] = frozenset()
    """Keys written as an explicit ``null``. Absent and null are different bytes."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Ovr:
    """A learner override (6.5)."""

    k: ClassVar[str] = "ovr"
    v: int = EVENT_SCHEMA_VERSION
    seq: int
    ts: int
    op: str
    tgt: str
    val: OvrVal
    pe: str | None = None
    after: After | None = None
    day: str | None = None
    off: int | None = None
    nulls: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True, kw_only=True)
class Undo:
    """A compensating event (6.6). ``tgt`` is a ``seq``.

    ``td`` is the target device (any device of the learner, CI-18) and ``to`` the end of
    a ``seq`` range; both are optional and ``to`` needs ``td``.
    """

    k: ClassVar[str] = "undo"
    v: int = EVENT_SCHEMA_VERSION
    seq: int
    ts: int
    tgt: int
    td: str | None = None
    to: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Cfg:
    """A learner setting (6.7). ``val`` ``None`` clears the key."""

    k: ClassVar[str] = "cfg"
    v: int = EVENT_SCHEMA_VERSION
    seq: int
    ts: int
    key: str
    scope: str
    val: CfgVal


@dataclass(frozen=True, slots=True, kw_only=True)
class UnknownEvent:
    """An ``ovr`` op or ``cfg`` key this version does not know (lenient parsing only, 14.2).

    A reader skips it and counts it. It never takes part in folding. ``line`` is the
    key-sorted canonical form of the whole line (``canonical_object_key``). The fold compares
    it to find two different lines with the same key (6.1 rule 4). It is ``b""`` for an
    event that was built by hand and not parsed.
    """

    v: int
    seq: int
    ts: int
    k: str
    what: str
    line: bytes = field(default=b"", repr=False)


Event = Rev | Ovr | Undo | Cfg


# ---------------------------------------------------------------------------
# Low-level value checks
# ---------------------------------------------------------------------------


def _int(value: Any, name: str, lo: int | None = None, hi: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _err(name, "must be an integer")
    if not -SAFE_INT_MAX <= value <= SAFE_INT_MAX:
        raise _err(name, "integer is outside the interoperable range")
    if lo is not None and value < lo:
        raise _err(name, f"must be >= {lo}")
    if hi is not None and value > hi:
        raise _err(name, f"must be <= {hi}")
    return value


def _float(value: Any, name: str, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _err(name, "must be a number")
    if isinstance(value, int):
        _int(value, name)
    x = float(value)
    if not math.isfinite(x):
        raise _err(name, "must be finite")
    if abs(x) > FLOAT_ABS_MAX:
        # Keeps the canonical text short: 1e300 would be 301 digits and break the line limit.
        raise _err(name, f"magnitude must be <= {FLOAT_ABS_MAX:g}")
    x = round(x, FLOAT_DIGITS) + 0.0  # + 0.0 turns -0.0 into 0.0
    if lo is not None and x < lo:
        raise _err(name, f"must be >= {lo}")
    if hi is not None and x > hi:
        raise _err(name, f"must be <= {hi}")
    return x


def _bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise _err(name, "must be a boolean")
    return value


def _str(value: Any, name: str, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise _err(name, f"does not match {pattern.pattern}")
    return value


def _enum(value: Any, name: str, allowed: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise _err(name, f"must be one of {list(allowed)}")
    return value


_DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EVENT_REF_RE = re.compile(r"[di]-[a-z2-7]{12}:[1-9][0-9]*")
_CV_RE = re.compile(r"[0-9a-f]{12}")
_APP_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]{1,20})?")
_SCOPE_RE = re.compile(r"all|d:[a-z2-7]{12}|p:[a-z2-7]{12}")


def _day(value: Any, name: str) -> str:
    text = _str(value, name, _DAY_RE)
    try:
        date(int(text[:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        raise _err(name, "is not a real calendar date") from None
    return text


def _check_keys(
    obj: Mapping[str, Any],
    name: str,
    allowed: Sequence[str],
    required: Sequence[str],
    strict: bool,
) -> None:
    """Reject missing required keys, and unknown keys when ``strict``."""
    for key in required:
        if key not in obj:
            raise _err(f"{name}.{key}" if name else key, "is required")
    if strict:
        for key in obj:
            if key not in allowed:
                raise _err(f"{name}.{key}" if name else key, "unknown key")


def _optional(
    obj: Mapping[str, Any],
    key: str,
    conv: Callable[[Any, str], Any],
    nulls: set[str],
    *,
    path: str = "",
) -> Any:
    """Read an optional, nullable key. Remember an explicit null in ``nulls``."""
    if key not in obj:
        return None
    if obj[key] is None:
        nulls.add(key)
        return None
    return conv(obj[key], f"{path}{key}")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _parse_after(value: Any, name: str, strict: bool) -> After:
    if not isinstance(value, dict):
        raise _err(name, "must be an object")
    _check_keys(value, name, AFTER_KEYS, AFTER_REQUIRED, strict)
    ty = _int(value["ty"], f"{name}.ty", 0, 3)
    qu = _int(value["qu"], f"{name}.qu", 0, 3)
    raw_due = value["due"]
    due: int | str | None
    if raw_due is None:
        due = None
    elif qu in (0, 1):
        # qu 0: position. qu 1: epoch seconds.
        due = _int(raw_due, f"{name}.due", 0)
    else:
        due = _day(raw_due, f"{name}.due")
    nulls: set[str] = set()
    s = None if value["s"] is None else _float(value["s"], f"{name}.s")
    d = None if value["d"] is None else _float(value["d"], f"{name}.d")
    return After(
        ty=ty,
        qu=qu,
        due=due,
        ivl=_int(value["ivl"], f"{name}.ivl", 0),
        fac=_int(value["fac"], f"{name}.fac", 0, FAC_MAX),
        left=_int(value["left"], f"{name}.left", 0),
        s=s,
        d=d,
        dr=_optional(value, "dr", lambda v, n: _float(v, n, 0.0, 1.0), nulls, path=f"{name}."),
        dec=_optional(value, "dec", _float, nulls, path=f"{name}."),
        lrt=_optional(value, "lrt", lambda v, n: _int(v, n, 0), nulls, path=f"{name}."),
        pos=_optional(value, "pos", lambda v, n: _int(v, n, 0), nulls, path=f"{name}."),
        odue=_optional(value, "odue", lambda v, n: _int(v, n, 0), nulls, path=f"{name}."),
        nulls=frozenset(nulls),
    )


def _parse_common(obj: Mapping[str, Any]) -> tuple[int, int, int, str]:
    for key in COMMON_KEYS:
        if key not in obj:
            raise _err(key, "is required")
    v = _int(obj["v"], "v", 1)
    if v > EVENT_SCHEMA_VERSION:
        raise _err("v", f"event schema version {v} is newer than supported", "E_FORMAT")
    seq = _int(obj["seq"], "seq", 1)
    ts = _int(obj["ts"], "ts", 1)
    k = obj["k"]
    if not isinstance(k, str) or k not in EVENT_KINDS:
        raise _err("k", f"must be one of {list(EVENT_KINDS)}")
    return v, seq, ts, k


def _parse_rev(
    obj: Mapping[str, Any], v: int, seq: int, ts: int, *, import_device: bool, strict: bool
) -> Rev:
    allowed = COMMON_KEYS + REV_KEYS
    required = REV_REQUIRED if import_device else REV_REQUIRED + REV_REQUIRED_NON_IMPORT
    _check_keys(obj, "", allowed, required, strict)
    nulls: set[str] = set()

    def star(key: str, conv: Callable[[Any, str], Any]) -> Any:
        """A (*) field: optional or null on import devices, required otherwise."""
        if key not in obj or obj[key] is None:
            if key in obj:
                nulls.add(key)
            if not import_device and key not in ("cv", "after"):
                raise _err(key, "must not be null" if key in obj else "is required")
            return None
        return conv(obj[key], key)

    bs_raw = obj.get("bs")
    bs: tuple[str, ...] | None = None
    if "bs" in obj:
        if not isinstance(bs_raw, list):
            raise _err("bs", "must be a list")
        if len(bs_raw) > MAX_BS_ITEMS:
            raise _err("bs", f"at most {MAX_BS_ITEMS} items")
        bs = tuple(_str(item, "bs[]", BS_ITEM_RE) for item in bs_raw)

    return Rev(
        v=v,
        seq=seq,
        ts=ts,
        card=_str(obj["card"], "card", CARD_KEY_RE),
        rating=_int(obj["rating"], "rating", 1, 4),
        rk=_int(obj["rk"], "rk", 0, 3),
        ms=_int(obj["ms"], "ms", 0, MS_MAX),
        ivl=_int(obj["ivl"], "ivl"),
        lastivl=_int(obj["lastivl"], "lastivl"),
        fac=_int(obj["fac"], "fac", 0, FAC_MAX),
        sched=_enum(obj["sched"], "sched", SCHED_VALUES),
        fq=star("fq", lambda x, n: _enum(x, n, FQ_VALUES)),
        did=star("did", lambda x, n: _str(x, n, DECK_ID_RE)),
        odid=_optional(obj, "odid", lambda x, n: _str(x, n, DECK_ID_RE), nulls),
        rr=_optional(obj, "rr", lambda x, n: _float(x, n, 0.0, 1.0), nulls),
        day=star("day", _day),
        off=star("off", lambda x, n: _int(x, n, OFF_MIN, OFF_MAX)),
        cv=star("cv", lambda x, n: _str(x, n, _CV_RE)),
        bs=bs,
        lk=_lk(obj),
        pe=_optional(obj, "pe", lambda x, n: _str(x, n, _EVENT_REF_RE), nulls),
        after=star("after", lambda x, n: _parse_after(x, n, strict)),
        nulls=frozenset(nulls),
    )


def _lk(obj: Mapping[str, Any]) -> int | None:
    if "lk" not in obj:
        return None
    value = _int(obj["lk"], "lk")
    if value not in (1, 2):
        raise _err("lk", "must be 1 or 2")
    return value


def _parse_ovr_val(op: str, value: Any) -> OvrVal:
    if op in ("susp", "bury"):
        return _bool(value, "val")
    if op == "flag":
        return _int(value, "val", 0, 7)
    if op == "tag":
        if not isinstance(value, dict) or set(value) != {"n", "on"}:
            raise _err("val", 'must be an object with exactly "n" and "on"')
        return TagVal(n=_enum(value["n"], "val.n", TAG_NAMES), on=_bool(value["on"], "val.on"))
    if op == "sched":
        if not isinstance(value, dict) or set(value) != {"why", "rc"}:
            raise _err("val", 'must be an object with exactly "why" and "rc"')
        return SchedVal(
            why=_enum(value["why"], "val.why", SCHED_WHY), rc=_bool(value["rc"], "val.rc")
        )
    # extend
    if not isinstance(value, dict) or set(value) != {"new", "rev"}:
        raise _err("val", 'must be an object with exactly "new" and "rev"')
    return ExtendVal(new=_int(value["new"], "val.new", 0), rev=_int(value["rev"], "val.rev", 0))


def _parse_ovr(
    obj: Mapping[str, Any], v: int, seq: int, ts: int, *, strict: bool
) -> Ovr | UnknownEvent:
    if "op" not in obj:
        raise _err("op", "is required")
    op = obj["op"]
    if not isinstance(op, str):
        raise _err("op", "must be a string")
    if op not in OVR_OPS:
        if strict:
            raise _err("op", f"must be one of {list(OVR_OPS)}")
        return UnknownEvent(
            v=v,
            seq=seq,
            ts=ts,
            k="ovr",
            what=f"ovr op {op[:40]!r}",
            line=canonical_object_key(obj),
        )
    needs_day = op in ("bury", "extend")
    allowed = list(COMMON_KEYS) + ["op", "tgt", "val"]
    required = ["op", "tgt", "val"]
    if op == "sched":
        allowed += ["pe", "after"]
        required += ["after"]
    if needs_day:
        allowed += ["day", "off"]
        required += ["day", "off"]
    _check_keys(obj, "", allowed, required, strict)
    tgt_pattern = {"tag": NOTE_ID_RE, "extend": DECK_ID_RE}.get(op, CARD_KEY_RE)
    nulls: set[str] = set()
    return Ovr(
        v=v,
        seq=seq,
        ts=ts,
        op=op,
        tgt=_str(obj["tgt"], "tgt", tgt_pattern),
        val=_parse_ovr_val(op, obj["val"]),
        pe=_optional(obj, "pe", lambda x, n: _str(x, n, _EVENT_REF_RE), nulls)
        if op == "sched"
        else None,
        after=_parse_after(obj["after"], "after", strict) if op == "sched" else None,
        day=_day(obj["day"], "day") if needs_day else None,
        off=_int(obj["off"], "off", OFF_MIN, OFF_MAX) if needs_day else None,
        nulls=frozenset(nulls),
    )


def _parse_undo(obj: Mapping[str, Any], v: int, seq: int, ts: int, *, strict: bool) -> Undo:
    _check_keys(obj, "", COMMON_KEYS + UNDO_KEYS, ("tgt",), strict)
    tgt = _int(obj["tgt"], "tgt", 1)
    td = None
    to = None
    if "td" in obj:
        td = _str(obj["td"], "td", ANY_DEVICE_ID_RE)
    if "to" in obj:
        if "td" not in obj:
            raise _err("to", "is only allowed together with td")
        to = _int(obj["to"], "to", tgt)
    if td is None and tgt >= seq:
        raise _err("tgt", "must refer to a smaller seq of the same device")
    return Undo(v=v, seq=seq, ts=ts, tgt=tgt, td=td, to=to)


def _cfg_scopes(scope: str) -> str:
    return "all" if scope == "all" else scope[0] + ":"


def _fsrs_params(value: Any) -> tuple[float, ...]:
    if not isinstance(value, list) or len(value) not in (17, 19, 21):
        raise _err("val", "must be a list of 17, 19 or 21 numbers")
    return tuple(_float(x, "val[]") for x in value)


_CFG_SPECS: dict[str, tuple[tuple[str, ...], Callable[[Any], CfgVal]]] = {
    "rollover": (("all",), lambda x: _int(x, "val", 0, 23)),
    "fsrs": (("all",), lambda x: _bool(x, "val")),
    "new_limit": (("d:", "p:"), lambda x: _int(x, "val", 0, 9999)),
    "review_limit": (("d:", "p:"), lambda x: _int(x, "val", 0, 9999)),
    "dr": (("all", "d:", "p:"), lambda x: _float(x, "val", 0.70, 0.99)),
    "fsrs_params": (("all", "p:"), _fsrs_params),
    "app": (("all",), lambda x: _str(x, "val", _APP_RE)),
}
CFG_KEY_NAMES = tuple(_CFG_SPECS)


def _parse_cfg(
    obj: Mapping[str, Any], v: int, seq: int, ts: int, *, strict: bool
) -> Cfg | UnknownEvent:
    if "key" not in obj:
        raise _err("key", "is required")
    key = obj["key"]
    if not isinstance(key, str):
        raise _err("key", "must be a string")
    if key not in _CFG_SPECS:
        if strict:
            raise _err("key", f"must be one of {list(CFG_KEY_NAMES)}")
        return UnknownEvent(
            v=v,
            seq=seq,
            ts=ts,
            k="cfg",
            what=f"cfg key {key[:40]!r}",
            line=canonical_object_key(obj),
        )
    _check_keys(obj, "", COMMON_KEYS + CFG_KEYS, CFG_KEYS, strict)
    scope = _str(obj["scope"], "scope", _SCOPE_RE)
    scopes, conv = _CFG_SPECS[key]
    if _cfg_scopes(scope) not in scopes:
        raise _err("scope", f"{key!r} does not allow scope {scope!r}")
    raw = obj["val"]
    return Cfg(v=v, seq=seq, ts=ts, key=key, scope=scope, val=None if raw is None else conv(raw))


def event_from_dict(
    obj: Mapping[str, Any], *, device_id: str | None = None, strict: bool = True
) -> Event | UnknownEvent:
    """Validate a decoded JSON object and build the event dataclass.

    ``device_id`` is the folder name of the file. It decides whether the optional
    (*) fields of ``rev`` may be omitted: only ``i-`` import devices may omit them. A
    missing ``device_id`` is treated as a normal device (the stricter reading).

    With ``strict=False`` (a reader of newer data, contract 14.2) unknown keys of a
    known event are dropped and an unknown ``ovr`` op or ``cfg`` key yields an
    ``UnknownEvent``. A newer ``v`` is still rejected with ``E_FORMAT``.
    """
    if not isinstance(obj, Mapping):
        raise _err(None, "an event must be a JSON object")
    if device_id is not None and ANY_DEVICE_ID_RE.fullmatch(device_id) is None:
        raise _err("device_id", "is not a valid device id", "E_PATH")
    v, seq, ts, k = _parse_common(obj)
    import_device = device_id is not None and device_id.startswith("i-")
    if k == "rev":
        return _parse_rev(obj, v, seq, ts, import_device=import_device, strict=strict)
    if k == "ovr":
        return _parse_ovr(obj, v, seq, ts, strict=strict)
    if k == "undo":
        return _parse_undo(obj, v, seq, ts, strict=strict)
    return _parse_cfg(obj, v, seq, ts, strict=strict)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _err(None, f"duplicate key {key[:40]!r}")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise _err(None, f"{name} is not allowed")


def _depth(value: Any) -> int:
    """Return the nesting depth of a decoded JSON value (scalars have depth 0)."""
    deepest = 0
    stack: list[tuple[Any, int]] = [(value, 0)]
    while stack:
        node, level = stack.pop()
        if isinstance(node, dict):
            level += 1
            deepest = max(deepest, level)
            stack.extend((child, level) for child in node.values())
        elif isinstance(node, list):
            level += 1
            deepest = max(deepest, level)
            stack.extend((child, level) for child in node)
    return deepest


def parse_line(
    line: bytes | str,
    *,
    device_id: str | None = None,
    strict: bool = True,
    limits: Limits = DEFAULT_LIMITS,
) -> Event | UnknownEvent:
    """Parse and validate one JSONL line (one trailing LF is allowed and ignored).

    Raises ``EventError``. The checks are those of V04 and V05 (6.1): UTF-8 without
    BOM, no CR, one line of at most ``limits.line_bytes`` bytes counting the LF, JSON
    without NaN, Infinity, duplicate keys or nesting deeper than 4, and the field
    rules of 6.2-6.7.
    """
    if isinstance(line, str):
        try:
            raw = line.encode("utf-8")
        except UnicodeEncodeError:
            raise _err(None, "line is not valid UTF-8") from None
    else:
        raw = bytes(line)
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    if len(raw) + 1 > limits.line_bytes:
        raise _err(None, f"line is longer than {limits.line_bytes} bytes", "E_SIZE")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise _err(None, "line starts with a BOM")
    if b"\r" in raw:
        raise _err(None, "line contains CR")
    if b"\n" in raw:
        raise _err(None, "more than one line")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _err(None, "line is not valid UTF-8") from None
    try:
        obj = json.loads(
            text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant
        )
    except EventError:
        raise
    except (ValueError, RecursionError) as exc:
        raise _err(None, f"not valid JSON: {exc}") from None
    if not isinstance(obj, dict):
        raise _err(None, "a line must be a JSON object")
    if _depth(obj) > MAX_JSON_DEPTH:
        raise _err(None, f"nesting is deeper than {MAX_JSON_DEPTH}")
    return event_from_dict(obj, device_id=device_id, strict=strict)


def split_lines(data: bytes) -> tuple[list[bytes], bytes]:
    """Split file bytes into complete lines (LF removed) and the truncated tail.

    A final piece without LF is a "truncated line" (6.1 rule 6); readers ignore it.
    The tail is ``b""`` when the data ends with LF or is empty.
    """
    if not data:
        return [], b""
    pieces = data.split(b"\n")
    return pieces[:-1], pieces[-1]


def truncate_to_last_lf(data: bytes) -> bytes:
    """Return ``data`` cut after its last LF (``b""`` if it has none). Writer helper (6.10)."""
    cut = data.rfind(b"\n")
    return data[: cut + 1]


@dataclass(frozen=True, slots=True)
class ParsedFile:
    events: tuple[Event | UnknownEvent, ...]
    truncated_tail: bytes


def parse_jsonl(
    data: bytes,
    *,
    device_id: str | None = None,
    strict: bool = True,
    limits: Limits = DEFAULT_LIMITS,
) -> ParsedFile:
    """Parse a whole event file. The first bad line raises ``EventError`` with ``line_no``."""
    lines, tail = split_lines(data)
    events: list[Event | UnknownEvent] = []
    for number, raw in enumerate(lines, start=1):
        try:
            events.append(parse_line(raw, device_id=device_id, strict=strict, limits=limits))
        except EventError as exc:
            raise exc.at_line(number) from None
    return ParsedFile(tuple(events), tail)


# ---------------------------------------------------------------------------
# Canonical serialization (6.1 rule 3 and 8)
# ---------------------------------------------------------------------------


def format_float(x: float) -> str:
    """Format a float with at most 6 decimals, never in exponent notation.

    The value is rounded to 6 places first. ``-0.0`` becomes ``0.0``. A float always
    has a ``.`` so it stays distinguishable from an integer.
    """
    if not math.isfinite(x):
        raise _err(None, "NaN and Infinity cannot be serialized")
    r = round(x, FLOAT_DIGITS)
    if r == 0:
        return "0.0"
    text = repr(r)
    if "e" in text or "E" in text:
        text = format(Decimal(text), "f")
    if "." not in text:
        text += ".0"
    return text


def _dumps(value: Any, *, sort: bool = False) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return format_float(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list | tuple):
        return "[" + ",".join(_dumps(x, sort=sort) for x in value) + "]"
    if isinstance(value, dict):
        items = sorted(value.items()) if sort else value.items()
        return "{" + ",".join(f"{_dumps(k)}:{_dumps(v, sort=sort)}" for k, v in items) + "}"
    raise TypeError(f"cannot serialize {type(value).__name__}")


def _emit(
    out: dict[str, Any], key: str, value: Any, nulls: frozenset[str], required: bool = False
) -> None:
    if value is not None or key in nulls or required:
        out[key] = value


def _after_dict(after: After) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in AFTER_KEYS:
        _emit(out, key, getattr(after, key), after.nulls, key in AFTER_REQUIRED)
    return out


def _val_dict(val: OvrVal) -> Any:
    if isinstance(val, TagVal):
        return {"n": val.n, "on": val.on}
    if isinstance(val, SchedVal):
        return {"why": val.why, "rc": val.rc}
    if isinstance(val, ExtendVal):
        return {"new": val.new, "rev": val.rev}
    return val


def event_to_dict(
    ev: Event, *, device_id: str | None = None, fill_required: bool = True
) -> dict[str, Any]:
    """Return the event as an ordered dict in contract key order.

    Optional keys are emitted when set, or when listed in ``nulls``. With
    ``fill_required`` the (*) fields of ``rev`` are emitted as ``null`` for non-import
    devices even when unset, so the result is what the validator expects.
    """
    out: dict[str, Any] = {"v": ev.v, "seq": ev.seq, "ts": ev.ts, "k": ev.k}
    if isinstance(ev, Rev):
        import_device = device_id is not None and device_id.startswith("i-")
        forced = (
            frozenset(REV_REQUIRED_NON_IMPORT)
            if fill_required and not import_device
            else frozenset()
        )
        for key in REV_KEYS:
            value = getattr(ev, key)
            if key == "after" and value is not None:
                value = _after_dict(value)
            elif key == "bs" and value is not None:
                value = list(value)
            _emit(out, key, value, ev.nulls, key in REV_REQUIRED or key in forced)
    elif isinstance(ev, Ovr):
        for key in OVR_KEYS:
            value = getattr(ev, key)
            if key == "val":
                value = _val_dict(value)
            elif key == "after" and value is not None:
                value = _after_dict(value)
            _emit(out, key, value, ev.nulls, key in ("op", "tgt", "val"))
    elif isinstance(ev, Undo):
        for key in UNDO_KEYS:
            _emit(out, key, getattr(ev, key), frozenset(), key == "tgt")
    elif isinstance(ev, Cfg):
        out["key"] = ev.key
        out["scope"] = ev.scope
        out["val"] = list(ev.val) if isinstance(ev.val, tuple) else ev.val
    else:
        raise TypeError(f"cannot serialize {type(ev).__name__}")
    return out


def canonical_json(ev: Event, *, device_id: str | None = None) -> str:
    """Serialize one event to its canonical JSON text (no LF).

    ``ensure_ascii=False``, separators ``(",", ":")``, contract key order, floats
    rounded to 6 decimals. The event is validated first, so an invalid event raises
    ``EventError`` instead of producing a line the validator would reject.
    """
    data = event_to_dict(ev, device_id=device_id)
    event_from_dict(data, device_id=device_id)
    return _dumps(data)


def serialize_line(
    ev: Event, *, device_id: str | None = None, limits: Limits = DEFAULT_LIMITS
) -> bytes:
    """Return the canonical UTF-8 line including the single terminating LF.

    The result is deterministic byte for byte, has no CR, and is at most
    ``limits.line_bytes`` bytes long including the LF (``E_SIZE`` otherwise).
    """
    line = (canonical_json(ev, device_id=device_id) + "\n").encode("utf-8")
    if len(line) > limits.line_bytes:
        raise _err(None, f"line is longer than {limits.line_bytes} bytes", "E_SIZE")
    return line


def canonical_key(ev: Event) -> bytes:
    """Return the key-sorted canonical form used to compare lines for duplicates (6.1 rule 4)."""
    return _dumps(event_to_dict(ev, fill_required=False), sort=True).encode("utf-8")


def canonical_object_key(obj: Mapping[str, Any]) -> bytes:
    """Return the key-sorted canonical form of a whole decoded line, unknown keys included.

    Same form as ``canonical_key`` (sorted keys, compact, floats rounded to 6 decimals). It is
    used for lines of an unknown ``k``, ``ovr`` op or ``cfg`` key (``UnknownEvent.line``).

    A value the serializer refuses (a float that reads as infinity, such as ``1e999``) must not
    stop the lenient reader: the line is skipped and counted like any other unknown line. The
    key then uses plain ``json.dumps`` with sorted keys. It is still the same bytes for the same
    line, which is all the fold needs.
    """
    try:
        return _dumps(dict(obj), sort=True).encode("utf-8")
    except EventError:
        return json.dumps(
            dict(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8", "surrogatepass")


# ---------------------------------------------------------------------------
# Identity, ordering and ts (6.2)
# ---------------------------------------------------------------------------


def sort_key(ev: Event | UnknownEvent, device_id: str) -> tuple[int, bytes, int]:
    """Total order of events: ``(ts, device id as ASCII bytes, seq)``."""
    return (ev.ts, device_id.encode("ascii"), ev.seq)


def make_event_id(device_id: str, ev: Event | UnknownEvent) -> str:
    """Return ``<device_id>:<seq>`` of an event."""
    return event_id(device_id, ev.seq)


def next_ts(
    now_ms: int | None = None, prev_ts: int | None = None, max_cached_ts: int | None = None
) -> int:
    """Return the ``ts`` for a new line (6.2).

    ``max(now, previous ts of this device + 1, max valid ts in the local cache + 1)``.
    """
    candidates = [int(time.time() * 1000) if now_ms is None else now_ms]
    if prev_ts is not None:
        candidates.append(prev_ts + 1)
    if max_cached_ts is not None:
        candidates.append(max_cached_ts + 1)
    return max(candidates)


def check_ts_bounds(
    ts: int, received_ms: int | None = None, limits: Limits = DEFAULT_LIMITS
) -> None:
    """Check the lower and (when ``received_ms`` is given) upper bound of ``ts`` (V08)."""
    if ts < limits.ts_min:
        raise _err("ts", f"is below {limits.ts_min}", "E_TS")
    if received_ms is not None and ts > received_ms + limits.ts_future_ms:
        raise _err("ts", f"is more than {limits.ts_future_ms} ms ahead of receipt", "E_TS")


def validate_device_stream(
    events: Sequence[Event | UnknownEvent],
    device_id: str,
    *,
    received_ms: int | None = None,
    start_seq: int = 1,
    prev_ts: int | None = None,
    limits: Limits = DEFAULT_LIMITS,
) -> None:
    """Check the per-device rules V07, V08 and the structural part of V09.

    ``events`` is the device's lines in file order (parts concatenated). ``seq`` must
    run ``start_seq, start_seq + 1, ...`` without holes (``E_SEQ``). ``ts`` must be
    strictly increasing, at least ``limits.ts_min``, and at most ``received_ms`` plus
    ``limits.ts_future_ms`` when ``received_ms`` is given (``E_TS``).

    V09 (6.6 rule 4, CI-11): every ``undo`` covers a range of one target device. Without
    ``td`` the target is this device and the range is ``tgt`` alone, with ``td`` it is
    ``tgt`` to ``to`` (or ``tgt``) on that device, which may be this one. Inside this
    stream two ranges on the same target device must not overlap (``E_SCHEMA``); that
    includes an ``undo`` without ``td`` and a ``td`` range of this very device. Ranges
    on different target devices never clash, and ranges written by *other* devices are not
    compared (the reader only warns, 6.6 rule 4). An ``undo`` without ``td`` must also
    target a ``rev`` or ``ovr`` with a smaller seq; targets below ``start_seq`` are
    outside the given events and are not checked for this (``E_SCHEMA``).
    """
    if ANY_DEVICE_ID_RE.fullmatch(device_id) is None:
        raise _err("device_id", "is not a valid device id", "E_PATH")
    kinds: dict[int, str] = {}
    ranges: dict[str, list[tuple[int, int]]] = {}
    expected = start_seq
    last_ts = prev_ts
    for ev in events:
        if ev.seq != expected:
            raise _err("seq", f"expected {expected}, got {ev.seq}", "E_SEQ")
        if last_ts is not None and ev.ts <= last_ts:
            raise _err("ts", f"seq {ev.seq}: not greater than the previous ts", "E_TS")
        check_ts_bounds(ev.ts, received_ms, limits)
        if isinstance(ev, Undo):
            _check_undo(ev, device_id, kinds, ranges, start_seq)
        kinds[ev.seq] = ev.k
        last_ts = ev.ts
        expected += 1


def _check_undo(
    ev: Undo,
    device_id: str,
    kinds: Mapping[int, str],
    ranges: dict[str, list[tuple[int, int]]],
    start_seq: int,
) -> None:
    """Check one ``undo`` against the earlier ones of the stream (V09, CI-11).

    ``ranges`` holds, per target device, the disjoint ``(lo, hi)`` ranges already covered
    by earlier undos of this stream, sorted by ``lo``. The range comes from the line (up
    to 2^53), so it is compared as numbers and never walked.
    """
    lo, hi = ev.tgt, ev.to if ev.to is not None else ev.tgt
    if hi < lo:
        raise _err("to", "must not be smaller than tgt", "E_SCHEMA")
    if ev.td is None:
        kind = kinds.get(ev.tgt)
        if kind is None and ev.tgt >= start_seq:
            raise _err("tgt", "target does not exist", "E_SCHEMA")
        if kind is not None and kind not in ("rev", "ovr"):
            raise _err("tgt", "only rev and ovr lines can be undone", "E_SCHEMA")
    taken = ranges.setdefault(device_id if ev.td is None else ev.td, [])
    at = bisect_left(taken, (lo, hi))
    # The ranges are disjoint and sorted, so only the two neighbours can overlap.
    if (at > 0 and taken[at - 1][1] >= lo) or (at < len(taken) and taken[at][0] <= hi):
        raise _err("tgt", "target already has an undo", "E_SCHEMA")
    taken.insert(at, (lo, hi))


# ---------------------------------------------------------------------------
# Files and paths (4.1, 6.9, V01)
# ---------------------------------------------------------------------------

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
PART_FILE_RE = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])(?:\.p([2-9]|[1-9][0-9]))?\.jsonl")
EVENT_PATH_RE = re.compile(
    r"learners/(?P<id>[1-9][0-9]{0,15})/events/(?P<dev>[di]-[a-z2-7]{12})/"
    r"(?P<file>[0-9]{4}-(?:0[1-9]|1[0-2])(?:\.p(?:[2-9]|[1-9][0-9]))?\.jsonl)"
)
PROFILE_PATH_RE = re.compile(r"learners/(?P<id>[1-9][0-9]{0,15})/profile\.json")


@dataclass(frozen=True, slots=True, order=True)
class PartName:
    """A parsed event file name. ``part`` is 1 for ``YYYY-MM.jsonl`` and 2-99 for ``.pN``."""

    year: int
    month: int
    part: int = 1

    def __str__(self) -> str:
        return part_file_name(self.year, self.month, self.part)


def part_file_name(year: int, month: int, part: int = 1) -> str:
    """Return ``YYYY-MM.jsonl`` for part 1 and ``YYYY-MM.pN.jsonl`` for parts 2-99."""
    if not 0 <= year <= 9999 or not 1 <= month <= 12 or not 1 <= part <= PART_MAX_NUMBER:
        raise _err("path", "year, month or part out of range", "E_PATH")
    base = f"{year:04d}-{month:02d}"
    return f"{base}.jsonl" if part == 1 else f"{base}.p{part}.jsonl"


def parse_part_file_name(name: str) -> PartName:
    match = PART_FILE_RE.fullmatch(name)
    if match is None:
        raise _err("path", f"not an event file name: {name!r}", "E_PATH")
    return PartName(int(match.group(1)), int(match.group(2)), int(match.group(3) or 1))


@dataclass(frozen=True, slots=True)
class EventPath:
    github_id: str
    device_id: str
    name: PartName


def parse_event_path(path: str) -> EventPath:
    """Parse ``learners/<id>/events/<device>/<file>`` (the second V01 expression)."""
    match = EVENT_PATH_RE.fullmatch(path) if isinstance(path, str) else None
    if match is None or GITHUB_ID_RE.fullmatch(match.group("id")) is None:
        raise _err("path", f"not an event file path: {path!r}", "E_PATH")
    return EventPath(
        match.group("id"), match.group("dev"), parse_part_file_name(match.group("file"))
    )


def month_of_ts(ts_ms: int) -> tuple[int, int]:
    """Return the UTC ``(year, month)`` of a ``ts``. It picks the monthly file (6.9)."""
    try:
        moment = _EPOCH + timedelta(milliseconds=ts_ms)
    except OverflowError:
        raise _err("ts", "is out of the supported date range", "E_TS") from None
    return moment.year, moment.month


def should_roll_over(
    current_size: int, next_line_bytes: int, limits: Limits = DEFAULT_LIMITS
) -> bool:
    """True when appending the line would reach the part limit, so the next part opens first."""
    return current_size + next_line_bytes >= limits.part_bytes


def schema_path(name: str) -> Path:
    """Return the path of one of the bundled JSON schema files."""
    if name not in SCHEMA_FILES:
        raise KeyError(name)
    return SCHEMA_DIR / name
