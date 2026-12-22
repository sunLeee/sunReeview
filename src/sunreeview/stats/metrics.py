"""Review metrics computed from effective ``rev`` events (plan v2 sections 4.2 to 4.4).

Everything here is a pure function of plain rows: no file, no database, no clock. The reader
(``sunreeview.stats.teacher``) filters the events (undo targets and duplicates are gone, cram
is dropped) and passes them in sorted order ``(ts, device, seq)``. ``today`` is always given by
the caller.

``CATALOG`` lists the 28 metrics of 4.4 with what this module can say about each of them:
``ok`` (computed from ``rev`` events alone), ``partial`` (computed with a stated limit) or
``unavailable`` (it needs data that a records folder does not hold, with the reason).

Only the standard library and ``sunreeview.events`` are used.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import median
from typing import Any

from sunreeview.events import Event, Ovr, Rev, SchedVal

MATURE_DAYS = 21
SESSION_GAP_MS = 30 * 60 * 1000
RUSHING_MS = 1000
IDLE_MS_ASSUMED = 60_000
MIN_RANK_N = 3

CATALOG: tuple[dict[str, Any], ...] = (
    {"no": 1, "key": "daily_reviews", "name": "일별 복습 수", "status": "ok", "reason": None},
    {
        "no": 2,
        "key": "study_time",
        "name": "학습 시간",
        "status": "partial",
        "reason": "답변당 상한은 덱 preset이 필요해 ms 원값을 합산합니다.",
    },
    {
        "no": 3,
        "key": "answer_time",
        "name": "답변 시간",
        "status": "partial",
        "reason": "idle 상한은 preset이 없어 60초로 가정합니다.",
    },
    {
        "no": 4,
        "key": "today_panel",
        "name": "오늘 패널",
        "status": "partial",
        "reason": "병합 지연 때문에 오늘 값은 부분 값입니다.",
    },
    {"no": 5, "key": "retention", "name": "True retention", "status": "ok", "reason": None},
    {"no": 6, "key": "buttons", "name": "버튼 분포", "status": "ok", "reason": None},
    {"no": 7, "key": "hourly", "name": "시간대별 히스토그램", "status": "ok", "reason": None},
    {"no": 8, "key": "calendar", "name": "캘린더 히트맵", "status": "ok", "reason": None},
    {"no": 9, "key": "sessions", "name": "학습 세션", "status": "ok", "reason": None},
    {"no": 10, "key": "new_per_day", "name": "일별 신규 카드", "status": "ok", "reason": None},
    {
        "no": 11,
        "key": "card_timeline",
        "name": "카드별 타임라인",
        "status": "unavailable",
        "reason_code": "not_built",
        "reason": "이 판에서는 만들지 않았습니다. 이벤트만으로 계산할 수 있습니다.",
    },
    {"no": 12, "key": "lapses", "name": "Lapses", "status": "ok", "reason": None},
    {
        "no": 13,
        "key": "interval_growth",
        "name": "간격 성장과 maturity",
        "status": "partial",
        "reason": "현재 간격 분포만 보입니다. 시점별 누적은 만들지 않았습니다.",
    },
    {
        "no": 14,
        "key": "fsrs_trajectory",
        "name": "FSRS 궤적",
        "status": "unavailable",
        "reason_code": "not_built",
        "reason": "이 판에서는 만들지 않았습니다. FSRS parity도 아직 증명되지 않았습니다.",
    },
    {
        "no": 15,
        "key": "calibration",
        "name": "Calibration",
        "status": "unavailable",
        "reason_code": "not_built",
        "reason": "이 판에서는 만들지 않았습니다. rr 필드가 선택 항목입니다.",
    },
    {"no": 16, "key": "early_late", "name": "조기/지연 복습", "status": "ok", "reason": None},
    {
        "no": 17,
        "key": "learning_steps",
        "name": "학습 단계 성과",
        "status": "unavailable",
        "reason_code": "not_built",
        "reason": "이 판에서는 만들지 않았습니다.",
    },
    {"no": 18, "key": "workload", "name": "업무량", "status": "ok", "reason": None},
    {"no": 19, "key": "manual", "name": "수동 개입", "status": "ok", "reason": None},
    {"no": 20, "key": "consistency", "name": "꾸준함", "status": "ok", "reason": None},
    {
        "no": 21,
        "key": "group_retention",
        "name": "덱/노트타입/템플릿별 유지율",
        "status": "partial",
        "reason_code": "needs_deck_content",
        "reason": "덱별만 계산합니다. 노트타입과 템플릿은 덱 콘텐츠가 필요합니다.",
    },
    {
        "no": 22,
        "key": "first_review_delay",
        "name": "첫 복습까지의 시간",
        "status": "unavailable",
        "reason_code": "needs_deck_history",
        "reason": "노트 파일의 첫 commit 시각이 필요합니다. 덱 git 이력이 없습니다.",
    },
    {
        "no": 23,
        "key": "card_states",
        "name": "밀린 양과 카드 상태",
        "status": "partial",
        "reason_code": "needs_deck_content",
        "reason": "복습 기록이 있는 카드만 셉니다. 덱의 전체 카드 수가 필요합니다.",
    },
    {
        "no": 24,
        "key": "typed_accuracy",
        "name": "타이핑 답변 정확도",
        "status": "unavailable",
        "reason_code": "excluded",
        "reason": "자유 입력 텍스트를 수집하지 않아 제외했습니다.",
    },
    {
        "no": 25,
        "key": "completion",
        "name": "학습자별 완료도와 추세",
        "status": "partial",
        "reason_code": "needs_deck_content",
        "reason": "학습한 카드 수만 셉니다. 완료율은 덱의 카드 수가 필요합니다.",
    },
    {
        "no": 26,
        "key": "hardest_cards",
        "name": "가장 어려운 카드",
        "status": "partial",
        "reason_code": "needs_deck_content",
        "reason": "카드 본문과 orphan 보고서는 덱 콘텐츠가 필요합니다. 표본 수 n을 함께 보입니다.",
    },
    {
        "no": 27,
        "key": "content_change",
        "name": "콘텐츠 변경 영향",
        "status": "unavailable",
        "reason_code": "needs_deck_history",
        "reason": "덱 저장소의 commit 순서가 필요합니다. 덱 git 이력이 없습니다.",
    },
    {"no": 28, "key": "devices", "name": "장치 사용", "status": "ok", "reason": None},
)


@dataclass(frozen=True, slots=True)
class Row:
    """One effective, non-cram review answer, ready for the metrics."""

    ts: int
    device: str
    seq: int
    card: str
    rating: int
    rk: int
    fq: str
    did: str
    ms: int
    lastivl: int
    day: str
    off: int
    cat: str  # learn, relearn, young or mature (4.2.2)
    first: bool  # first effective answer of the card
    lateness: int | None  # days after the previous due date (negative: early), 16
    sched: str = "sm2"  # scheduler cohort of the line (4.2.4)

    @property
    def passed(self) -> bool:
        return self.rating >= 2

    @property
    def lapse(self) -> bool:
        return self.fq == "review" and self.rating == 1


def category(rk: int, fac: int, lastivl: int) -> str | None:
    """The review category of 4.2.2, or ``None`` for cram (``rk=3`` with ``fac=0``)."""
    if rk == 3 and fac == 0:
        return None
    if rk == 0:
        return "learn"
    if rk == 2:
        return "relearn"
    return "mature" if lastivl >= MATURE_DAYS else "young"


def _to_date(day: str) -> date | None:
    try:
        return date.fromisoformat(day)
    except ValueError:
        return None


def build_rows(events: Iterable[tuple[str, Event]]) -> tuple[list[Row], Counter[str]]:
    """Turn effective events (sorted, undo targets removed) into rows and manual counts.

    The second result counts ``ovr`` lines by ``op`` and ``sched:<why>`` (metric 19). Lines
    without ``day`` or ``fq`` (import devices) cannot be placed in time and are skipped.
    """
    rows: list[Row] = []
    manual: Counter[str] = Counter()
    last_due: dict[str, str] = {}
    seen: set[str] = set()
    for dev, e in events:
        if isinstance(e, Ovr):
            manual[e.op] += 1
            if isinstance(e.val, SchedVal):
                manual["sched:" + e.val.why] += 1
            if e.op == "sched" and e.after is not None:
                _remember_due(last_due, e.tgt, e.after.due)
            continue
        if not isinstance(e, Rev):
            continue
        cat = category(e.rk, e.fac, e.lastivl)
        due_before = last_due.get(e.card)
        if e.after is not None:
            _remember_due(last_due, e.card, e.after.due)
        if cat is None or e.day is None or e.fq is None or e.did is None:
            continue
        lateness = None
        if e.fq in ("day", "review") and due_before is not None:
            a, b = _to_date(e.day), _to_date(due_before)
            if a is not None and b is not None:
                lateness = (a - b).days
        first = e.card not in seen
        seen.add(e.card)
        rows.append(
            Row(
                ts=e.ts,
                device=dev,
                seq=e.seq,
                card=e.card,
                rating=e.rating,
                rk=e.rk,
                fq=e.fq,
                did=e.did,
                ms=e.ms,
                lastivl=e.lastivl,
                day=e.day,
                off=e.off or 0,
                cat=cat,
                first=first,
                lateness=lateness,
                sched=e.sched,
            )
        )
    return rows, manual


def _remember_due(table: dict[str, str], card: str, due: int | str | None) -> None:
    if isinstance(due, str):
        table[card] = due
    else:
        table.pop(card, None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _window(today: date, n: int) -> tuple[str, str]:
    """Inclusive day strings of the last ``n`` days ending today."""
    return (today - timedelta(days=n - 1)).isoformat(), today.isoformat()


def _in(rows: Iterable[Row], lo: str, hi: str) -> list[Row]:
    return [r for r in rows if lo <= r.day <= hi]


def _hour(r: Row) -> int:
    local = datetime.fromtimestamp((r.ts + r.off * 60_000) / 1000, tz=UTC)
    return local.hour


# ---------------------------------------------------------------------------
# Metrics 1, 2, 4, 10: counts per day
# ---------------------------------------------------------------------------


def daily(rows: Sequence[Row]) -> dict[str, dict[str, int]]:
    """Per day: answers by category, passed answers, ``ms`` and new cards (1, 2, 10)."""
    out: dict[str, dict[str, int]] = {}
    for r in rows:
        d = out.setdefault(
            r.day,
            {"n": 0, "learn": 0, "relearn": 0, "young": 0, "mature": 0, "passed": 0, "ms": 0},
        )
        d["n"] += 1
        d[r.cat] += 1
        d["passed"] += 1 if r.passed else 0
        d["ms"] += r.ms
        d["new"] = d.get("new", 0) + (1 if r.first else 0)
    return out


def daily_series(per_day: Mapping[str, Mapping[str, int]], today: date, n: int) -> list[dict]:
    """The last ``n`` days as a list, empty days included (for the bar chart)."""
    out = []
    for i in range(n - 1, -1, -1):
        day = (today - timedelta(days=i)).isoformat()
        d = per_day.get(day, {})
        out.append(
            {"day": day, "n": d.get("n", 0), "passed": d.get("passed", 0), "new": d.get("new", 0)}
        )
    return out


def count_since(per_day: Mapping[str, Mapping[str, int]], today: date, n: int) -> int:
    lo, hi = _window(today, n)
    return sum(d["n"] for day, d in per_day.items() if lo <= day <= hi)


def today_panel(per_day: Mapping[str, Mapping[str, int]], today: date) -> dict[str, Any]:
    d = per_day.get(today.isoformat(), {})
    return {
        "partial": True,
        "answers": d.get("n", 0),
        "passed": d.get("passed", 0),
        "ms": d.get("ms", 0),
        "mature": d.get("mature", 0),
        "new": d.get("new", 0),
    }


# ---------------------------------------------------------------------------
# Metrics 8, 20: calendar, streaks, consistency
# ---------------------------------------------------------------------------


def streaks(days: Iterable[str], today: date) -> dict[str, int]:
    """Current and longest run of consecutive study days (8).

    The current run only counts when the last study day is today or yesterday, so stale
    data never looks alive.
    """
    parsed = sorted({d for d in (_to_date(x) for x in days) if d is not None})
    longest = run = 0
    prev: date | None = None
    for d in parsed:
        run = run + 1 if prev is not None and (d - prev).days == 1 else 1
        longest = max(longest, run)
        prev = d
    current = 0
    if parsed and (today - parsed[-1]).days <= 1:
        current = run
    return {"current": current, "longest": longest}


def calendar(
    per_day: Mapping[str, Mapping[str, int]], today: date, *, weeks: int = 26, enrolled: date | None
) -> dict[str, Any]:
    """Heat map cells of the last ``weeks`` weeks and the study-day ratios (8)."""
    start = today - timedelta(days=weeks * 7 - 1)
    cells = {
        day: d["n"] for day, d in per_day.items() if start.isoformat() <= day <= today.isoformat()
    }
    ratios = {}
    for n in (7, 30, 90):
        lo, hi = _window(today, n)
        studied = sum(1 for day in per_day if lo <= day <= hi)
        span = n
        if enrolled is not None:
            span = max(1, min(n, (today - enrolled).days + 1))
        ratios[str(n)] = {"days": studied, "span": span, "ratio": _ratio(studied, span)}
    return {
        "start": start.isoformat(),
        "end": today.isoformat(),
        "cells": cells,
        "ratios": ratios,
        **streaks(per_day, today),
    }


def consistency(per_day: Mapping[str, Mapping[str, int]], today: date) -> dict[str, Any]:
    """Study days in the last 7, 30 and 90 days, gaps and weekday counts (20)."""
    parsed = sorted({d for d in (_to_date(x) for x in per_day) if d is not None})
    gaps = [(b - a).days - 1 for a, b in zip(parsed, parsed[1:], strict=False)]
    weekdays = [0] * 7
    for d in parsed:
        weekdays[d.weekday()] += 1
    out = {}
    for n in (7, 30, 90):
        lo, hi = _window(today, n)
        out[f"days_{n}"] = sum(1 for d in per_day if lo <= d <= hi)
    out["longest_gap"] = max(gaps) if gaps else 0
    out["mean_gap"] = round(sum(gaps) / len(gaps), 2) if gaps else None
    out["weekdays"] = weekdays  # Monday first
    return out


# ---------------------------------------------------------------------------
# Metrics 3, 5, 6, 7, 12, 16: answer time, retention, buttons, hours, lapses, lateness
# ---------------------------------------------------------------------------


def answer_time(rows: Sequence[Row]) -> dict[str, Any]:
    ms = [r.ms for r in rows]
    return {
        "n": len(ms),
        "mean_ms": round(sum(ms) / len(ms)) if ms else None,
        "median_ms": round(median(ms)) if ms else None,
        "rushing_ratio": _ratio(sum(1 for m in ms if m < RUSHING_MS), len(ms)),
        "idle_ratio": _ratio(sum(1 for m in ms if m >= IDLE_MS_ASSUMED), len(ms)),
        "idle_cap_ms": IDLE_MS_ASSUMED,
        "idle_cap_assumed": True,
        "total_ms": sum(ms),
    }


def retention(rows: Sequence[Row], today: date) -> dict[str, Any]:
    """True retention by period, young and mature (5)."""
    base = [r for r in rows if r.lastivl >= 1 or r.rk == 1]
    yesterday = (today - timedelta(days=1)).isoformat()
    periods = {
        "today": (today.isoformat(), today.isoformat()),
        "yesterday": (yesterday, yesterday),
        "week": _window(today, 7),
        "month": _window(today, 30),
        "year": _window(today, 365),
        "all": ("0000-00-00", "9999-99-99"),
    }
    out: dict[str, Any] = {}
    for name, (lo, hi) in periods.items():
        picked = _in(base, lo, hi)
        entry: dict[str, Any] = {}
        for label, part in (
            ("young", [r for r in picked if r.cat != "mature"]),
            ("mature", [r for r in picked if r.cat == "mature"]),
            ("all", picked),
        ):
            ok = sum(1 for r in part if r.passed)
            entry[label] = {"passed": ok, "failed": len(part) - ok, "rate": _ratio(ok, len(part))}
        out[name] = entry
    return out


def buttons(rows: Sequence[Row], today: date) -> dict[str, Any]:
    """Again/Hard/Good/Easy counts by stage and period (6)."""
    stages = {"learning": ("learn", "relearn"), "young": ("young",), "mature": ("mature",)}
    out: dict[str, Any] = {}
    for name, n in (("d30", 30), ("d90", 90), ("d365", 365), ("all", None)):
        picked = rows if n is None else _in(rows, *_window(today, n))
        entry: dict[str, Any] = {}
        for stage, cats in (*stages.items(), ("all", None)):
            part = [r for r in picked if cats is None or r.cat in cats]
            counts = [sum(1 for r in part if r.rating == k) for k in (1, 2, 3, 4)]
            entry[stage] = {
                "counts": counts,
                "n": len(part),
                "percent": [round(100 * c / len(part), 1) if part else None for c in counts],
            }
        out[name] = entry
    return out


def hourly(rows: Sequence[Row]) -> dict[str, list[int]]:
    total, passed = [0] * 24, [0] * 24
    for r in rows:
        h = _hour(r)
        total[h] += 1
        passed[h] += 1 if r.passed else 0
    return {"total": total, "passed": passed}


def lapses(rows: Sequence[Row]) -> dict[str, Any]:
    reviews = [r for r in rows if r.fq == "review"]
    n = sum(1 for r in reviews if r.rating == 1)
    per_card = Counter(r.card for r in rows if r.lapse)
    return {
        "lapses": n,
        "review_answers": len(reviews),
        "rate": _ratio(n, len(reviews)),
        "cards_with_lapse": len(per_card),
        "worst": [{"card": c, "lapses": k} for c, k in per_card.most_common(5)],
    }


def lateness(rows: Sequence[Row]) -> dict[str, Any]:
    vals = [r.lateness for r in rows if r.lateness is not None]
    buckets = {"early": 0, "on_time": 0, "late_1_3": 0, "late_4_7": 0, "late_8_plus": 0}
    for v in vals:
        if v < 0:
            buckets["early"] += 1
        elif v == 0:
            buckets["on_time"] += 1
        elif v <= 3:
            buckets["late_1_3"] += 1
        elif v <= 7:
            buckets["late_4_7"] += 1
        else:
            buckets["late_8_plus"] += 1
    return {
        "n": len(vals),
        "early_ratio": _ratio(buckets["early"], len(vals)),
        "mean_late_days": round(
            sum(v for v in vals if v > 0) / max(1, sum(1 for v in vals if v > 0)), 2
        )
        if any(v > 0 for v in vals)
        else None,
        "buckets": buckets,
    }


# ---------------------------------------------------------------------------
# Metrics 9, 28: sessions and devices
# ---------------------------------------------------------------------------


def _split_sessions(rows: Sequence[Row]) -> list[tuple[int, int, int, int]]:
    """Sessions as ``(start ts, end ts, cards, local start hour)``; a gap over 30 minutes splits."""
    out: list[tuple[int, int, int, int]] = []
    cur: list[Row] = []

    def close() -> None:
        if cur:
            out.append((cur[0].ts, cur[-1].ts + cur[-1].ms, len(cur), _hour(cur[0])))

    for r in sorted(rows, key=lambda x: (x.ts, x.device, x.seq)):
        if cur and r.ts - cur[-1].ts > SESSION_GAP_MS:
            close()
            cur = []
        cur.append(r)
    close()
    return out


def sessions(rows: Sequence[Row]) -> dict[str, Any]:
    s = _split_sessions(rows)
    hours = Counter(h for *_x, h in s)
    return {
        "count": len(s),
        "mean_cards": round(sum(x[2] for x in s) / len(s), 1) if s else None,
        "mean_seconds": round(sum((x[1] - x[0]) / 1000 for x in s) / len(s)) if s else None,
        "main_hour": hours.most_common(1)[0][0] if hours else None,
    }


def devices(rows: Sequence[Row]) -> dict[str, Any]:
    """Device ids with their answers and sessions, and how often sessions of two devices overlap.

    The count is of device ids, not of real devices (4.4.2): a sync switch-off adds ids.
    """
    by_dev: dict[str, list[Row]] = {}
    for r in rows:
        by_dev.setdefault(r.device, []).append(r)
    per = {dev: _split_sessions(rs) for dev, rs in sorted(by_dev.items())}
    overlaps = 0
    names = list(per)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            overlaps += sum(1 for x in per[a] for y in per[b] if x[0] <= y[1] and y[0] <= x[1])
    return {
        "device_ids": len(by_dev),
        "per_device": [
            {"answers": len(by_dev[d]), "sessions": len(per[d]), "index": i + 1}
            for i, d in enumerate(per)
        ],
        "overlaps": overlaps,
    }


# ---------------------------------------------------------------------------
# Metrics 10, 18, 19, 21, 25: new cards, workload, manual, decks
# ---------------------------------------------------------------------------


def workload(rows: Sequence[Row], today: date, n: int = 30) -> dict[str, Any]:
    picked = _in(rows, *_window(today, n))
    new = sum(1 for r in picked if r.first)
    reviews = len(picked) - new
    return {
        "days": n,
        "answers": len(picked),
        "new": new,
        "reviews": reviews,
        "reviews_per_new": _ratio(reviews, new),
        "answers_per_day": round(len(picked) / n, 2),
        "seconds_per_answer": round(sum(r.ms for r in picked) / len(picked) / 1000, 1)
        if picked
        else None,
        "new_to_review": _ratio(new, reviews),
    }


def manual_summary(manual: Mapping[str, int], undo_lines: int) -> dict[str, Any]:
    ops = {k: v for k, v in manual.items() if ":" not in k}
    why = {k.split(":", 1)[1]: v for k, v in manual.items() if k.startswith("sched:")}
    return {"ops": ops, "sched_why": why, "undo_lines": undo_lines}


def deck_table(rows: Sequence[Row]) -> list[dict[str, Any]]:
    by_deck: dict[str, list[Row]] = {}
    for r in rows:
        by_deck.setdefault(r.did, []).append(r)
    out = []
    for deck, rs in sorted(by_deck.items()):
        review = [r for r in rs if r.fq == "review"]
        base = [r for r in rs if r.lastivl >= 1 or r.rk == 1]
        ok = sum(1 for r in base if r.passed)
        out.append(
            {
                "deck": deck,
                "answers": len(rs),
                "cards": len({r.card for r in rs}),
                "passed_rate": _ratio(sum(1 for r in rs if r.passed), len(rs)),
                "retention": _ratio(ok, len(base)),
                "lapses": sum(1 for r in rs if r.lapse),
                "lapse_rate": _ratio(sum(1 for r in rs if r.lapse), len(review)),
                "seconds": round(sum(r.ms for r in rs) / 1000),
            }
        )
    return out


def weekly(rows: Sequence[Row]) -> dict[str, int]:
    """Answers per ISO week (``YYYY-Www``), the trend of metric 25."""
    out: Counter[str] = Counter()
    for r in rows:
        d = _to_date(r.day)
        if d is not None:
            iso = d.isocalendar()
            out[f"{iso.year}-W{iso.week:02d}"] += 1
    return dict(sorted(out.items()))


# ---------------------------------------------------------------------------
# Metrics 13, 23: card states (from the folded schedule of each card)
# ---------------------------------------------------------------------------

IVL_BUCKETS = ("0", "1-6", "7-20", "21-59", "60-179", "180+")


def _ivl_bucket(ivl: int) -> str:
    for hi, name in ((0, "0"), (6, "1-6"), (20, "7-20"), (59, "21-59"), (179, "60-179")):
        if ivl <= hi:
            return name
    return "180+"


def card_states(cards: Iterable[Mapping[str, Any]], today: date) -> dict[str, Any]:
    """State counts, overdue count, due-in-days and interval buckets of the folded cards.

    Each card is a mapping with ``ty``, ``qu``, ``due``, ``ivl``, ``susp`` and ``leech``.
    Only cards that have a folded state are here; cards the learner never saw are not known.
    """
    states = {"new": 0, "learning": 0, "young": 0, "mature": 0, "suspended": 0}
    ivl: dict[str, int] = dict.fromkeys(IVL_BUCKETS, 0)
    due_in = [0] * 31  # index 0..29 days ahead, 30 = later
    overdue = leech = 0
    for c in cards:
        if c["leech"]:
            leech += 1
        if c["susp"]:
            states["suspended"] += 1
            continue
        ty = c["ty"]
        if ty == 0:
            states["new"] += 1
            continue
        if ty in (1, 3):
            states["learning"] += 1
        elif c["ivl"] >= MATURE_DAYS:
            states["mature"] += 1
        else:
            states["young"] += 1
        if ty == 2:
            ivl[_ivl_bucket(c["ivl"])] += 1
        due = c["due"]
        if c["qu"] in (2, 3) and isinstance(due, str):
            d = _to_date(due)
            if d is not None:
                delta = (d - today).days
                if delta < 0:
                    overdue += 1
                else:
                    due_in[min(delta, 30)] += 1
    return {
        "states": states,
        "overdue": overdue,
        "leech": leech,
        "due_in": due_in,
        "intervals": ivl,
        "cards": sum(states.values()),
    }


# ---------------------------------------------------------------------------
# One learner: everything the detail screen needs
# ---------------------------------------------------------------------------


def learner_report(
    rows: Sequence[Row],
    manual: Mapping[str, int],
    undo_lines: int,
    cards: Sequence[Mapping[str, Any]],
    today: date,
    enrolled: date | None,
) -> dict[str, Any]:
    per_day = daily(rows)
    return {
        "daily": daily_series(per_day, today, 90),
        "today": today_panel(per_day, today),
        "calendar": calendar(per_day, today, enrolled=enrolled),
        "consistency": consistency(per_day, today),
        "buttons": buttons(rows, today),
        "retention": retention(rows, today),
        "hourly": hourly(rows),
        "answer_time": answer_time(rows),
        "sessions": sessions(rows),
        "devices": devices(rows),
        "lapses": lapses(rows),
        "lateness": lateness(rows),
        "workload": workload(rows, today),
        "manual": manual_summary(manual, undo_lines),
        "decks": deck_table(rows),
        "card_states": card_states(cards, today),
        "weekly": weekly(rows),
        "totals": {
            "answers": len(rows),
            "passed": sum(1 for r in rows if r.passed),
            "new": sum(1 for r in rows if r.first),
            "reviews": sum(1 for r in rows if not r.first),
            "seconds": round(sum(r.ms for r in rows) / 1000),
        },
    }


# ---------------------------------------------------------------------------
# Cohort helpers (metrics 25 and 26)
# ---------------------------------------------------------------------------


def retention_by_sched(rows: Iterable[Row]) -> dict[str, dict[str, Any]]:
    """Pooled true retention per scheduler cohort. ``sm2`` and ``fsrs6`` are never mixed."""
    out: dict[str, list[int]] = {}
    for r in rows:
        if r.lastivl >= 1 or r.rk == 1:
            entry = out.setdefault(r.sched, [0, 0])
            entry[0] += 1 if r.passed else 0
            entry[1] += 1
    return {
        k: {"passed": v[0], "n": v[1], "rate": _ratio(v[0], v[1])} for k, v in sorted(out.items())
    }


def hardest_cards(
    rows: Iterable[Row], *, min_n: int = MIN_RANK_N, top: int = 10
) -> list[dict[str, Any]]:
    """Cards with the highest Again share over all given rows. ``n`` is always reported (26)."""
    stats: dict[str, list[int]] = {}
    for r in rows:
        s = stats.setdefault(r.card, [0, 0, 0, 0])  # n, again, lapses, ms
        s[0] += 1
        s[1] += 1 if r.rating == 1 else 0
        s[2] += 1 if r.lapse else 0
        s[3] += r.ms
    ranked = sorted(
        ((c, s) for c, s in stats.items() if s[0] >= min_n),
        key=lambda x: (-x[1][1] / x[1][0], -x[1][0], x[0]),
    )
    return [
        {
            "card": c,
            "n": s[0],
            "again_rate": _ratio(s[1], s[0]),
            "lapses": s[2],
            "seconds": round(s[3] / s[0] / 1000, 1),
        }
        for c, s in ranked[:top]
    ]
