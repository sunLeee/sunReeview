"""Single-precision helpers: Anki's Rust scheduler computes intervals in ``f32``.

Python floats are doubles. To get the same rounding at ``x.5`` boundaries (for example
``10 * 2.35``), the scheduler rounds every intermediate result to ``f32`` with ``f32()``.
"""

from __future__ import annotations

import math
import struct


def f32(value: float) -> float:
    """Round ``value`` to the nearest IEEE 754 single-precision float."""
    try:
        return struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def round_half_away(value: float) -> int:
    """Rust ``f32::round`` followed by an integer cast: halves round away from zero."""
    if value >= 0:
        return math.floor(value + 0.5)
    return -math.floor(-value + 0.5)
