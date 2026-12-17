"""Parsing of stored event lines for readers of possibly newer data (contract 14.2, 8.3 rule 7).

Only the standard library and ``sunreeview.events`` are used.
"""

from __future__ import annotations

import json

from sunreeview.events import (
    DEFAULT_LIMITS,
    Event,
    EventError,
    Limits,
    UnknownEvent,
    canonical_object_key,
    parse_line,
)

__all__ = ["parse_stored_line"]


def parse_stored_line(
    raw: bytes, device_id: str, limits: Limits = DEFAULT_LIMITS
) -> Event | UnknownEvent:
    """Parse one line the way a reader of possibly newer data does (14.2, 8.3 rule 7).

    Unknown keys of a known event are dropped, an unknown ``ovr`` op or ``cfg`` key and an
    unknown ``k`` give an ``UnknownEvent`` (skipped and counted by the fold). A newer ``v``
    raises ``EventError`` with code ``E_FORMAT``.
    """
    try:
        return parse_line(raw, device_id=device_id, strict=False, limits=limits)
    except EventError as exc:
        if exc.code == "E_SCHEMA" and exc.field == "k":
            unknown = _unknown_kind(raw)
            if unknown is not None:
                return unknown
        raise


def _unknown_kind(raw: bytes) -> UnknownEvent | None:
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    k = obj.get("k")
    if not isinstance(k, str) or not 1 <= len(k) <= 16 or not k.isascii() or not k.isalnum():
        return None
    return UnknownEvent(
        v=obj["v"],
        seq=obj["seq"],
        ts=obj["ts"],
        k=k,
        what=f"k:{k}",
        line=canonical_object_key(obj),
    )
