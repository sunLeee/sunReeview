"""Button interval labels such as ``10m`` and ``4d``.

Ported from Anki ``answer_button_time`` (rslib/src/scheduler/timespan.rs): the unit is the
largest one that fits, seconds, minutes and days are rounded to whole numbers and hours,
months and years keep one decimal.
"""

from __future__ import annotations

from sunreeview.sched.f32 import f32, round_half_away

_SECOND = 1.0
_MINUTE = 60.0
_HOUR = 3600.0
_DAY = 86400.0
_YEAR = 365.0 * _DAY
_MONTH = _YEAR / 12.0

# Suffixes in the order seconds, minutes, hours, days, months, years.
ANKI_UNITS = ("s", "m", "h", "d", "mo", "y")
KOREAN_UNITS = ("초", "분", "시간", "일", "개월", "년")


def interval_label(seconds: int, units: tuple[str, ...] = ANKI_UNITS) -> str:
    """The short label of an interval in seconds: ``30s``, ``10m``, ``1.5h``, ``3d``, ``1.1mo``."""
    secs = f32(float(abs(seconds)))
    if secs < _MINUTE:
        idx, divisor = 0, _SECOND
    elif secs < _HOUR:
        idx, divisor = 1, _MINUTE
    elif secs < _DAY:
        idx, divisor = 2, _HOUR
    elif secs < f32(_MONTH):
        idx, divisor = 3, _DAY
    elif secs < f32(_YEAR):
        idx, divisor = 4, f32(_MONTH)
    else:
        idx, divisor = 5, f32(_YEAR)
    amount = f32(secs / divisor)
    if idx in (0, 1, 3):  # seconds, minutes and days are whole numbers
        text = str(round_half_away(amount))
    else:
        text = f"{round_half_away(f32(amount * 10.0)) / 10:g}"
    return text + units[idx]
