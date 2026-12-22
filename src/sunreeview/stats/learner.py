"""Learner statistics read from the cache (release 0.1 "today" and the P0 charts).

Every function takes an open cache connection and only reads. "Today" is passed in as the
learner's local date string, never read from the clock, so the same cache and the same date
always give the same numbers.

Where each value comes from:

* ``deck_day`` (bucket counts per deck and day) and ``deck_ms`` (time per deck and day):
  daily counts, time, streaks, heat map. They are sums over the effective ``rev`` events, so
  an undone answer is already out. They need no scan of the events.
* ``events`` (the ``rev`` line text): everything that needs the rating, that is accuracy,
  the button split and retention. A line counts only when no ``cancel`` range covers it and
  it has ``fq``, ``did`` and ``day`` (the same rule as ``deck_day``). Cram answers
  (``rk`` 3 with ``fac`` 0) are left out here, as the contract asks for metrics (6.3). They
  stay in ``deck_day``, which is the app's own counter of answers.
* ``cards`` (the schedule register per card): card states, the queue left today and the
  forecast.

The cache has no deck per card (that comes from the deck checkout). A caller may pass
``card_decks``; without it the deck of a card is the ``did`` of its last effective answer, so
a card that was never answered belongs to no deck and only shows up under "all".
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Container, Mapping
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

DAILY_DAYS = 30
HEATMAP_WEEKS = 12
FORECAST_DAYS = 30
RETENTION_DAYS = 30
MATURE_IVL = 21
BUTTON_NAMES = ("again", "hard", "good", "easy")
_REVIEW_FQ = ("day", "review")
_TS_SLACK_MS = 2 * 86_400_000

# The same filter for every scan of ``rev`` lines.
_REV_FILTER = (
    "e.k = 'rev'"
    " AND json_extract(e.body, '$.day') IS NOT NULL"
    " AND json_extract(e.body, '$.did') IS NOT NULL"
    " AND json_extract(e.body, '$.fq') IS NOT NULL"
    " AND NOT (json_extract(e.body, '$.rk') = 3 AND json_extract(e.body, '$.fac') = 0)"
    " AND NOT EXISTS (SELECT 1 FROM cancel c"
    " WHERE c.device = e.device AND e.seq BETWEEN c.lo AND c.hi)"
)


def local_today(now: datetime | None = None) -> tuple[str, int]:
    """The local date (``YYYY-MM-DD``) and the UTC offset in minutes of this machine now."""
    moment = (now or datetime.now(UTC)).astimezone()
    offset = moment.utcoffset() or timedelta(0)
    return moment.date().isoformat(), int(offset.total_seconds() // 60)


def learner_stats(
    conn: sqlite3.Connection,
    today: str,
    tz_offset_min: int = 0,
    *,
    deck: str | None = None,
    card_decks: Mapping[str, str] | None = None,
    live_cards: Container[str] | None = None,
) -> dict[str, Any]:
    """All learner statistics of one deck (``None``: every deck) as a JSON-ready dict.

    ``live_cards`` is the card universe of the deck checkout. Cards outside it are orphans
    (contract 7.8, for example cards of a deleted deck): their answers stay in the counts of
    the past, but they are not part of the card states, the queue and the forecast.
    """
    day0 = date.fromisoformat(today)
    daily_start = day0 - timedelta(days=DAILY_DAYS - 1)
    heat_start = _monday(day0) - timedelta(weeks=HEATMAP_WEEKS - 1)
    count_rows = _bucket_counts(conn, min(daily_start, heat_start), day0, deck)
    rating_rows = _rating_rows(conn, daily_start, tz_offset_min, deck)
    decks_of = _card_decks(conn, deck, card_decks)
    cards = _read_cards(conn, deck, decks_of, live_cards)
    return {
        "deck": "all" if deck is None else deck,
        "today": _today_summary(conn, day0, deck, count_rows, rating_rows, cards, tz_offset_min),
        "daily": _daily(count_rows, daily_start, day0),
        "streak": _streak(conn, day0, deck),
        "heatmap": _heatmap(count_rows, heat_start, day0),
        "buttons": _buttons(rating_rows),
        "states": _states(cards, day0),
        "forecast": _forecast(cards, day0, tz_offset_min),
        "retention": _retention(rating_rows),
    }


# ---------------------------------------------------------------------------
# Reading the cache
# ---------------------------------------------------------------------------


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _bucket_counts(
    conn: sqlite3.Connection, start: date, end: date, deck: str | None
) -> dict[str, dict[str, int]]:
    """``{day: {bucket: n}}`` from ``deck_day`` for ``start`` to ``end`` inclusive."""
    out: dict[str, dict[str, int]] = {}
    rows = conn.execute(
        "SELECT day, bucket, SUM(n) FROM deck_day"
        " WHERE day BETWEEN ? AND ? AND (? IS NULL OR deck = ?) GROUP BY day, bucket",
        (start.isoformat(), end.isoformat(), deck, deck),
    )
    for day, bucket, n in rows:
        out.setdefault(day, {})[bucket] = n
    return out


def _rating_rows(
    conn: sqlite3.Connection, start: date, tz_offset_min: int, deck: str | None
) -> list[tuple[str, int, str, int]]:
    """``(day, rating, fq, count)`` of the effective answers since ``start``.

    The ``ts`` bound only lets SQLite use the time index; the ``day`` filter is exact.
    """
    local_midnight = datetime(
        start.year, start.month, start.day, tzinfo=timezone(timedelta(minutes=tz_offset_min))
    )
    ts_min = int(local_midnight.timestamp() * 1000) - _TS_SLACK_MS
    sql = (
        "SELECT json_extract(e.body, '$.day') AS d, json_extract(e.body, '$.rating'),"
        " json_extract(e.body, '$.fq'), COUNT(*) FROM events e"
        f" WHERE e.ts >= ? AND {_REV_FILTER} AND d >= ?"
        " AND (? IS NULL OR json_extract(e.body, '$.did') = ?) GROUP BY 1, 2, 3"
    )
    return [tuple(r) for r in conn.execute(sql, (ts_min, start.isoformat(), deck, deck))]


def _card_decks(
    conn: sqlite3.Connection, deck: str | None, given: Mapping[str, str] | None
) -> Mapping[str, str] | None:
    """The deck of each card, only when a deck filter needs it."""
    if deck is None or given is not None:
        return given
    sql = (
        "SELECT json_extract(e.body, '$.card'), json_extract(e.body, '$.did') FROM events e"
        f" WHERE {_REV_FILTER} ORDER BY e.ts, e.device, e.seq"
    )
    return dict(conn.execute(sql))  # the last answer of a card wins


def _read_cards(
    conn: sqlite3.Connection,
    deck: str | None,
    decks_of: Mapping[str, str] | None,
    live_cards: Container[str] | None = None,
) -> list[tuple[dict[str, Any] | None, bool, str | None]]:
    """``(schedule, suspended, buried_day)`` of each card in the deck (all cards for None)."""
    out: list[tuple[dict[str, Any] | None, bool, str | None]] = []
    for key, sched, susp, bury_day in conn.execute(
        "SELECT card_key, sched, susp, bury_day FROM cards"
    ):
        if live_cards is not None and key not in live_cards:
            continue
        if deck is not None and (decks_of or {}).get(key) != deck:
            continue
        out.append((None if sched is None else json.loads(sched), bool(susp), bury_day))
    return out


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------


def _passed(rows: list[tuple[str, int, str, int]]) -> tuple[int, int]:
    total = sum(n for _, _, _, n in rows)
    return sum(n for _, rating, _, n in rows if rating > 1), total


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _today_summary(
    conn: sqlite3.Connection,
    day0: date,
    deck: str | None,
    count_rows: dict[str, dict[str, int]],
    rating_rows: list[tuple[str, int, str, int]],
    cards: list[tuple[dict[str, Any] | None, bool, str | None]],
    tz_offset_min: int,
) -> dict[str, Any]:
    day = day0.isoformat()
    buckets = count_rows.get(day, {})
    answers = sum(buckets.values())
    ms_total = conn.execute(
        "SELECT COALESCE(SUM(ms), 0) FROM deck_ms WHERE day = ? AND (? IS NULL OR deck = ?)",
        (day, deck, deck),
    ).fetchone()[0]
    passed, judged = _passed([r for r in rating_rows if r[0] == day])
    return {
        "day": day,
        "answers": answers,
        "new": buckets.get("new", 0),
        "learn": buckets.get("learn", 0),
        "review": buckets.get("review", 0),
        "passed": passed,
        "judged": judged,  # answers behind ``accuracy`` (cram answers are not in it)
        "accuracy": _rate(passed, judged),
        "ms_total": ms_total,
        "ms_avg": round(ms_total / answers) if answers else None,
        "queue": _queue(cards, day0, tz_offset_min),
    }


def _queue(
    cards: list[tuple[dict[str, Any] | None, bool, str | None]], day0: date, tz_offset_min: int
) -> dict[str, int]:
    """Cards waiting today. Not capped by the daily limits (those need the deck options)."""
    today = day0.isoformat()
    end_of_day = datetime(day0.year, day0.month, day0.day, tzinfo=UTC) + timedelta(
        days=1, minutes=-tz_offset_min
    )
    end_secs = int(end_of_day.timestamp())
    out = {"new": 0, "learn": 0, "review": 0}
    for sched, susp, bury_day in cards:
        if susp or bury_day == today:
            continue
        qu = 0 if sched is None else sched["qu"]
        due = None if sched is None else sched["due"]
        if qu == 0:
            out["new"] += 1
        elif qu == 1 and isinstance(due, int) and due < end_secs:
            out["learn"] += 1
        elif qu == 3 and isinstance(due, str) and due <= today:
            out["learn"] += 1
        elif qu == 2 and isinstance(due, str) and due <= today:
            out["review"] += 1
    return out


def _daily(count_rows: dict[str, dict[str, int]], start: date, end: date) -> list[dict[str, Any]]:
    out = []
    for offset in range((end - start).days + 1):
        day = (start + timedelta(days=offset)).isoformat()
        b = count_rows.get(day, {})
        out.append(
            {
                "day": day,
                "n": sum(b.values()),
                "new": b.get("new", 0),
                "learn": b.get("learn", 0),
                "review": b.get("review", 0),
            }
        )
    return out


def _streak(conn: sqlite3.Connection, day0: date, deck: str | None) -> dict[str, Any]:
    """Run of consecutive study days. Today without an answer yet does not break a run."""
    days = sorted(
        date.fromisoformat(d)
        for (d,) in conn.execute(
            "SELECT DISTINCT day FROM deck_day WHERE n > 0 AND day <= ?"
            " AND (? IS NULL OR deck = ?)",
            (day0.isoformat(), deck, deck),
        )
    )
    longest = run = 0
    previous: date | None = None
    for d in days:
        run = run + 1 if previous is not None and (d - previous).days == 1 else 1
        longest = max(longest, run)
        previous = d
    current = 0
    if days and (day0 - days[-1]).days <= 1:
        current = run  # ``run`` is the run that ends at the last study day
    return {
        "current": current,
        "longest": longest,
        "last_day": days[-1].isoformat() if days else None,
    }


def _heatmap(count_rows: dict[str, dict[str, int]], start: date, day0: date) -> dict[str, Any]:
    """Weeks from Monday to Sunday, one column each. Days after today are ``None``."""
    counts: list[int | None] = []
    for offset in range(HEATMAP_WEEKS * 7):
        day = start + timedelta(days=offset)
        counts.append(None if day > day0 else sum(count_rows.get(day.isoformat(), {}).values()))
    return {"start": start.isoformat(), "weeks": HEATMAP_WEEKS, "counts": counts}


def _buttons(rows: list[tuple[str, int, str, int]]) -> dict[str, Any]:
    counts = dict.fromkeys(BUTTON_NAMES, 0)
    for _, rating, _, n in rows:
        counts[BUTTON_NAMES[rating - 1]] += n
    total = sum(counts.values())
    share = {k: round(v / total, 4) if total else 0.0 for k, v in counts.items()}
    return {"days": DAILY_DAYS, "total": total, "counts": counts, "share": share}


def _retention(rows: list[tuple[str, int, str, int]]) -> dict[str, Any]:
    """True retention: share of review answers (not new, not learning steps) that were not Again."""
    passed, total = _passed([r for r in rows if r[2] in _REVIEW_FQ])
    return {
        "days": RETENTION_DAYS,
        "answers": total,
        "passed": passed,
        "rate": _rate(passed, total),
    }


def _states(
    cards: list[tuple[dict[str, Any] | None, bool, str | None]], day0: date
) -> dict[str, int]:
    out: dict[str, int] = dict.fromkeys(
        ("new", "learning", "young", "mature", "suspended", "buried"), 0
    )
    today = day0.isoformat()
    for sched, susp, bury_day in cards:
        if susp:
            out["suspended"] += 1
        elif bury_day == today:
            out["buried"] += 1
        elif sched is None or sched["ty"] == 0:
            out["new"] += 1
        elif sched["ty"] in (1, 3):
            out["learning"] += 1
        else:
            out["mature" if sched["ivl"] >= MATURE_IVL else "young"] += 1
    out["total"] = sum(out.values())
    return out


def _forecast(
    cards: list[tuple[dict[str, Any] | None, bool, str | None]], day0: date, tz_offset_min: int
) -> list[dict[str, Any]]:
    """Cards due on each of the next 30 days. Today also holds everything overdue."""
    counts = [0] * FORECAST_DAYS
    for sched, susp, _ in cards:
        if susp or sched is None or sched["qu"] not in (1, 2, 3):
            continue
        due = sched["due"]
        if isinstance(due, int):  # a learning step: epoch seconds
            local = datetime.fromtimestamp(due + tz_offset_min * 60, UTC)
            due_day = local.date()
        elif isinstance(due, str):
            due_day = date.fromisoformat(due)
        else:
            continue
        index = max(0, (due_day - day0).days)
        if index < FORECAST_DAYS:
            counts[index] += 1
    return [{"day": (day0 + timedelta(days=i)).isoformat(), "n": n} for i, n in enumerate(counts)]
