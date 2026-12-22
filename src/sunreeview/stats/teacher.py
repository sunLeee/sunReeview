"""The operator's read path: learner reports and the cohort summary from a records folder.

The operator points the app at a local clone of the records repository (contract 4.1). For
every learner folder this module reads the event files through ``store.rebuild`` into a
temporary in-memory cache, drops cancelled lines, and hands rows to ``stats.metrics``.

Visibility (contract 10.4, 10.1): the operator sees metrics only for a learner who is on the
roster, whose ``profile.json`` is valid and covers every consent item. A learner who is
missing from the roster, has no valid profile, or whose roster status is ``erased`` never has
any metric in an answer; an erased learner is shown as "erased" and nothing else, and their
folder is not even opened. A damaged folder of one learner never stops the others.

Everything is read-only and nothing here prints a path of this machine.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sunreeview.events import Cfg, Event, Ovr, Rev, UnknownEvent
from sunreeview.ids import GITHUB_ID_RE, note_of_card_key
from sunreeview.stats import metrics as mx
from sunreeview.store import cache as ca
from sunreeview.store import rebuild as rb
from sunreeview.store.contentrepo import (
    RecordsRepo,
    RepoFormatError,
    RepoPathError,
    Roster,
    RosterEntry,
    learner_relpath,
)
from sunreeview.store.incremental import NewLine
from sunreeview.store.profile import ProfileError, consent_covers_all_items, consent_is_current

DAY_MS = 86_400_000
DEFAULT_STALE_DAYS = 7
INACTIVE_WARN_DAYS = 3
"""Days without an answer after which a syncing learner gets the inactivity warning."""
DEFAULT_MIN_CONSENT = "0000-00-a"
DECKS_FILE = "ops-decks.json"
DECKS_FILE_MAX = 65_536
ACTIVITY_BUCKETS = (
    ("0", 0, 0),
    ("1-19", 1, 19),
    ("20-49", 20, 49),
    ("50-99", 50, 99),
    ("100+", 100, None),
)

# States of a learner on the operator screen (contract 10.4, plan 4.6.3).
VISIBLE_STATES = frozenset({"syncing", "sharing_paused", "unknown", "consent_outdated", "paused"})

Rows = list[mx.Row]


@dataclass(slots=True)
class _Events:
    rows: Rows
    manual: Any
    undo_lines: int
    cards: list[dict[str, Any]]
    last_ts: int | None
    bad_files: int
    integrity_errors: int
    devices: int


@dataclass(slots=True)
class _Analysis:
    gid: int
    summary: dict[str, Any]
    detail: dict[str, Any] | None = None
    rows: Rows = field(default_factory=list)


def _latest_enrolled(roster: Roster) -> str | None:
    """The newest ``enrolled`` date of the roster as ``YYYY-MM-DD``, or ``None`` when empty."""
    dates = [e.enrolled for e in roster.learners]
    return max(dates).isoformat() if dates else None


class OpsReader:
    """Reads one records folder. ``now_ms`` and ``today`` are injectable for tests."""

    def __init__(
        self,
        records: Path,
        *,
        now_ms: Callable[[], int] | None = None,
        today: Callable[[], date] | None = None,
    ) -> None:
        self.repo = RecordsRepo(records)
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self._today = today or (lambda: datetime.fromtimestamp(self._now_ms() / 1000).date())
        self._cache: dict[int, tuple[Any, _Analysis]] = {}
        self._events_cache: dict[int, tuple[Any, tuple[_Events | None, str]]] = {}
        self.event_reads = 0
        """How many times a learner's event files were read (a test and a debug aid)."""

    def invalidate(self, ids: Iterable[int] | None = None) -> None:
        """Forget the cached result of these learners (all when ``ids`` is ``None``)."""
        if ids is None:
            self._cache.clear()
            self._events_cache.clear()
            return
        for gid in ids:
            self._cache.pop(gid, None)
            self._events_cache.pop(gid, None)

    # ----- configuration -----------------------------------------------------------------

    def _config(self) -> tuple[int, str, Roster, list[str]]:
        warnings: list[str] = []
        stale, min_consent = DEFAULT_STALE_DAYS, DEFAULT_MIN_CONSENT
        try:
            course = self.repo.course()
            stale, min_consent = course.stale_days, course.min_consent
        except (RepoPathError, RepoFormatError, OSError):
            warnings.append("course_unreadable")
        try:
            roster = self.repo.roster()
        except (RepoPathError, RepoFormatError, OSError):
            roster = Roster()
            warnings.append("roster_unreadable")
        return stale, min_consent, roster, warnings

    def course_title(self) -> str | None:
        try:
            return self.repo.course().title
        except (RepoPathError, RepoFormatError, OSError):
            return None

    def deck_info(self) -> dict[str, dict[str, Any]]:
        """Optional operator sidecar ``ops-decks.json``: names and card counts of decks."""
        try:
            raw = self.repo.read_bytes(DECKS_FILE)
            if len(raw) > DECKS_FILE_MAX:
                return {}
            data = json.loads(raw.decode("utf-8"))["decks"]
            out: dict[str, dict[str, Any]] = {}
            for key, val in data.items():
                name, cards = val.get("name"), val.get("cards")
                out[str(key)[:32]] = {
                    "name": name[:80] if isinstance(name, str) else None,
                    "cards": cards if isinstance(cards, int) and 0 <= cards <= 10**6 else None,
                }
            return out
        except (RepoPathError, OSError, ValueError, KeyError, AttributeError, TypeError):
            return {}

    def learner_ids(self, roster: Roster) -> list[int]:
        ids = {e.github_id for e in roster.learners}
        try:
            names = self.repo.list_dir("learners")
        except (RepoPathError, OSError):
            names = []
        for name in names:
            if GITHUB_ID_RE.fullmatch(name):
                ids.add(int(name))
        return sorted(ids)

    # ----- public views ------------------------------------------------------------------

    def learners(self) -> dict[str, Any]:
        stale, min_consent, roster, warnings = self._config()
        analyses = [
            self._analyze(gid, stale, min_consent, roster) for gid in self.learner_ids(roster)
        ]
        counts: dict[str, int] = defaultdict(int)
        for a in analyses:
            counts[a.summary["state"]] += 1
        last = [a.summary["last_active_day"] for a in analyses if a.summary.get("last_active_day")]
        return {
            "today": self._today().isoformat(),
            "as_of": max(last) if last else None,
            "course": {"title": self.course_title(), "stale_days": stale},
            "warnings": warnings,
            "counts": dict(sorted(counts.items())),
            "enrollment": {
                "count": len(roster.learners),
                "latest": _latest_enrolled(roster),
            },
            "learners": [a.summary for a in analyses],
            "self_reported": True,
        }

    def learner(self, gid: int) -> dict[str, Any] | None:
        stale, min_consent, roster, _w = self._config()
        if gid not in self.learner_ids(roster):
            return None
        a = self._analyze(gid, stale, min_consent, roster)
        return {
            "today": self._today().isoformat(),
            "summary": a.summary,
            "detail": a.detail,
            "decks": self.deck_info() if a.detail is not None else {},
            "self_reported": True,
        }

    def cohort(self) -> dict[str, Any]:
        stale, min_consent, roster, warnings = self._config()
        analyses = [self._analyze(g, stale, min_consent, roster) for g in self.learner_ids(roster)]
        visible = [a for a in analyses if a.detail is not None]
        today = self._today()
        hidden: dict[str, int] = defaultdict(int)
        for a in analyses:
            if not a.summary["visible"]:
                hidden[a.summary["state"]] += 1
        dist = []
        for label, lo, hi in ACTIVITY_BUCKETS:
            n = sum(
                1
                for a in visible
                if lo <= a.summary["answers_7d"] and (hi is None or a.summary["answers_7d"] <= hi)
            )
            dist.append({"bucket": label, "learners": n})
        all_rows = [r for a in visible for r in a.rows]
        info = self.deck_info()
        decks: list[dict[str, Any]] = []
        by_deck: dict[str, dict[str, Rows]] = defaultdict(lambda: defaultdict(list))
        for a in visible:
            for r in a.rows:
                by_deck[r.did][str(a.gid)].append(r)
        for deck, per_learner in sorted(by_deck.items()):
            studied = [len({r.card for r in rs}) for rs in per_learner.values()]
            passed = sum(1 for rs in per_learner.values() for r in rs if r.passed)
            n = sum(len(rs) for rs in per_learner.values())
            total = info.get(deck, {}).get("cards")
            mean_studied = round(sum(studied) / len(studied), 1)
            decks.append(
                {
                    "deck": deck,
                    "name": info.get(deck, {}).get("name"),
                    "learners": len(per_learner),
                    "mean_cards_studied": mean_studied,
                    "cards_total": total,
                    "mean_progress": round(mean_studied / total, 4) if total else None,
                    "passed_rate": round(passed / n, 4) if n else None,
                }
            )
        weekly: dict[str, int] = defaultdict(int)
        for r_week, n in (kv for a in visible for kv in mx.weekly(a.rows).items()):
            weekly[r_week] += n
        inactive = [
            {"id": a.gid, "name": a.summary["name"], "days": a.summary["inactive"]["days"]}
            for a in visible
            if a.summary["inactive"]["flag"]
        ]
        return {
            "today": today.isoformat(),
            "warnings": warnings,
            "learners_total": len(analyses),
            "visible": len(visible),
            "hidden": dict(sorted(hidden.items())),
            "active_7d": sum(1 for a in visible if a.summary["answers_7d"] > 0),
            "activity": dist,
            "inactive": inactive,
            "decks": decks,
            "weekly": dict(list(sorted(weekly.items()))[-12:]),
            "retention_by_sched": mx.retention_by_sched(all_rows),
            "hardest_cards": mx.hardest_cards(all_rows),
            "self_reported": True,
        }

    # ----- one learner -------------------------------------------------------------------

    def _files_signature(self, gid: int) -> Any:
        """Size and mtime of the files of one learner: changes only when a fetch changed them."""
        parts: list[Any] = []
        try:
            base = self.repo.resolve(learner_relpath(gid))
            files = [base / "profile.json"]
            events = base / "events"
            if events.is_dir():
                files += [f.path for f in rb.list_event_files(events)]
            for path in files:
                try:
                    st = path.stat()
                    parts.append((path.name, st.st_size, st.st_mtime_ns))
                except OSError:
                    parts.append((path.name, None))
        except (RepoPathError, OSError):
            parts.append("unreadable")
        return tuple(parts)

    def _signature(self, gid: int, entry: RosterEntry | None, stale: int, min_consent: str) -> Any:
        return (
            entry,
            stale,
            min_consent,
            self._today(),
            self._now_ms() // 60_000,
            self._files_signature(gid),
        )

    def _analyze(self, gid: int, stale: int, min_consent: str, roster: Roster) -> _Analysis:
        entry = roster.get(gid)
        sig = self._signature(gid, entry, stale, min_consent)
        cached = self._cache.get(gid)
        if cached is not None and cached[0] == sig:
            return cached[1]
        result = self._analyze_uncached(gid, entry, stale, min_consent)
        self._cache[gid] = (sig, result)
        return result

    @staticmethod
    def _hidden(gid: int, state: str) -> _Analysis:
        """A learner whose records are not shown: the id and the state, nothing else."""
        return _Analysis(gid, {"id": gid, "name": None, "state": state, "visible": False})

    def _analyze_uncached(
        self, gid: int, entry: RosterEntry | None, stale: int, min_consent: str
    ) -> _Analysis:
        # Order of 4.6.3: roster entry, roster status, profile, sync, consent, freshness.
        if entry is None:
            return self._hidden(gid, "pending")
        if entry.status == "erased":
            return self._hidden(gid, "erased")
        try:
            profile = self.repo.profile(gid)
        except (RepoPathError, ProfileError, OSError):
            return self._hidden(gid, "profile_error")
        if profile is None or not consent_covers_all_items(profile):
            return self._hidden(gid, "no_consent")

        now = self._now_ms()
        today = self._today()
        data, health = self._read_events(gid)
        last_ts = data.last_ts if data else None
        reference = last_ts if last_ts is not None else _midnight_ms(entry.enrolled)
        if entry.status == "paused":
            state = "paused"
        elif not profile.sync.enabled:
            state = "sharing_paused"
        elif not consent_is_current(profile, min_consent):
            state = "consent_outdated"
        elif now - reference > stale * DAY_MS:
            state = "unknown"
        else:
            state = "syncing"

        summary: dict[str, Any] = {
            "id": gid,
            "name": profile.login_alias,
            "state": state,
            "visible": True,
            "consent": {"version": profile.consent.version, "current": state != "consent_outdated"},
            "sync_enabled": profile.sync.enabled,
            "health": health,
            "enrolled": entry.enrolled.isoformat(),
            "last_event_ts": last_ts,
            "last_active_day": None,
            "answers_7d": 0,
            "answers_30d": 0,
            "streak": 0,
            "streak_longest": 0,
            "pass_rate": None,
            "new_count": 0,
            "review_count": 0,
            "overdue": 0,
            "leech": 0,
            "inactive": {"flag": False, "days": None},
        }
        if data is None:  # the records of this learner could not be read
            return _Analysis(gid, summary, None)

        rep = mx.learner_report(
            data.rows, data.manual, data.undo_lines, data.cards, today, entry.enrolled
        )
        per_day = mx.daily(data.rows)
        last_day = max(per_day) if per_day else None
        totals = rep["totals"]
        summary.update(
            last_active_day=last_day,
            answers_7d=mx.count_since(per_day, today, 7),
            answers_30d=mx.count_since(per_day, today, 30),
            streak=rep["calendar"]["current"],
            streak_longest=rep["calendar"]["longest"],
            pass_rate=round(totals["passed"] / totals["answers"], 4) if totals["answers"] else None,
            new_count=totals["new"],
            review_count=totals["reviews"],
            overdue=rep["card_states"]["overdue"],
            leech=rep["card_states"]["leech"],
        )
        if state == "syncing":
            summary["inactive"] = self._inactive(last_day, entry.enrolled, today)
        rep["issues"] = {
            "bad_files": data.bad_files,
            "integrity_errors": data.integrity_errors,
        }
        return _Analysis(gid, summary, rep, data.rows)

    @staticmethod
    def _inactive(last_day: str | None, enrolled: date, today: date) -> dict[str, Any]:
        """Warn when a syncing learner has not answered for a few days (or never)."""
        if last_day is None:
            days = (today - enrolled).days
        else:
            days = (today - date.fromisoformat(last_day)).days
        return {"flag": days >= INACTIVE_WARN_DAYS, "days": max(days, 0), "never": last_day is None}

    def _read_events(self, gid: int) -> tuple[_Events | None, str]:
        """Read one learner's events. ``(None, "error")`` when nothing could be read.

        The result is kept while the files of that learner stay as they are, so a fetch that
        changed one learner only costs a re-read of that one.
        """
        sig = self._files_signature(gid)
        cached = self._events_cache.get(gid)
        if cached is not None and cached[0] == sig:
            return cached[1]
        self.event_reads += 1
        try:
            root = self.repo.resolve(f"{learner_relpath(gid)}/events")
            out = self._read_events_at(root)
        except rb.AppUpdateNeeded:
            out = (None, "app_update_needed")
        except Exception:  # one damaged folder must not stop the list
            out = (None, "error")
        self._events_cache[gid] = (sig, out)
        return out

    @staticmethod
    def _read_events_at(root: Path) -> tuple[_Events, str]:
        conn = ca.connect(":memory:")
        try:
            lines: list[NewLine] = []
            report = rb.update_cache(conn, root, parsed=lines)
            cancels: dict[str, list[tuple[int, int]]] = defaultdict(list)
            for dev, lo, hi in conn.execute("SELECT device, lo, hi FROM cancel"):
                cancels[dev].append((lo, hi))
            effective: list[tuple[str, Event]] = []
            seen: set[tuple[str, int]] = set()
            # The cache was empty, so ``lines`` is every stored line: no second parse.
            # The sort is stable, so equal keys keep the file order of the table.
            for nl in sorted(lines, key=lambda x: (x.event.ts, x.device, x.event.seq)):
                dev, e = nl.device, nl.event
                if isinstance(e, UnknownEvent | Cfg) or (dev, e.seq) in seen:
                    continue
                seen.add((dev, e.seq))
                if isinstance(e, Rev | Ovr) and any(lo <= e.seq <= hi for lo, hi in cancels[dev]):
                    continue
                if isinstance(e, Rev | Ovr):
                    effective.append((dev, e))
            rows, manual = mx.build_rows(effective)
            return (
                _Events(
                    rows=rows,
                    manual=manual,
                    undo_lines=_scalar(conn, "SELECT count(*) FROM events WHERE k = 'undo'"),
                    cards=_card_rows(conn),
                    last_ts=_scalar(conn, "SELECT max(ts) FROM events") or None,
                    bad_files=report.bad_lines,
                    integrity_errors=report.integrity_errors,
                    devices=len({d for d, _ in seen}),
                ),
                "partial" if report.bad_lines or report.integrity_errors else "ok",
            )
        finally:
            conn.close()


def _scalar(conn: sqlite3.Connection, sql: str) -> int:
    row = conn.execute(sql).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def _midnight_ms(day: date) -> int:
    return int(datetime(day.year, day.month, day.day).timestamp() * 1000)


def _card_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Folded card states for ``metrics.card_states`` (cards with a schedule state only)."""
    leech_notes = {
        note
        for (note,) in conn.execute('SELECT note FROM tags WHERE name = ? AND "on" = 1', ("leech",))
    }
    out: list[dict[str, Any]] = []
    for key, sched, susp in conn.execute(
        "SELECT card_key, sched, susp FROM cards WHERE has_state = 1"
    ):
        s = json.loads(sched) if sched else {}
        out.append(
            {
                "ty": s.get("ty", 0),
                "qu": s.get("qu", 0),
                "due": s.get("due"),
                "ivl": s.get("ivl", 0),
                "susp": bool(susp),
                "leech": note_of_card_key(key) in leech_notes,
            }
        )
    return out
