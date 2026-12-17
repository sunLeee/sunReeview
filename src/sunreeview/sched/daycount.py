"""Day boundaries of the scheduler: the learner's local date and the rollover hour.

A "day" starts at ``rollover_hour`` local time. Due dates are local date strings
(``YYYY-MM-DD``, contract 6.4), so no collection-creation epoch is needed.
"""

from __future__ import annotations

import datetime as dt

from sunreeview.sched.types import SchedConfig


def learner_today(now_epoch: int, cfg: SchedConfig) -> dt.date:
    """The scheduling date at ``now_epoch``: local time minus the rollover hour."""
    local = dt.datetime.fromtimestamp(0, dt.UTC) + dt.timedelta(
        seconds=now_epoch + cfg.utc_offset_min * 60 - cfg.rollover_hour * 3600
    )
    return local.date()


def secs_until_rollover(now_epoch: int, today: dt.date, cfg: SchedConfig) -> int:
    """Seconds from ``now_epoch`` until the day after ``today`` starts (never negative)."""
    return max(0, cfg.next_day_start_epoch(today) - now_epoch)


def due_date(today: dt.date, days: int) -> str:
    """The ``YYYY-MM-DD`` string of ``today`` plus ``days``."""
    return (today + dt.timedelta(days=days)).isoformat()


def days_until(due: str, today: dt.date) -> int:
    """Days from ``today`` to the date string ``due`` (negative when overdue)."""
    try:
        return (dt.date.fromisoformat(due) - today).days
    except ValueError as exc:
        raise ValueError(f"due is not a YYYY-MM-DD date: {due!r}") from exc
