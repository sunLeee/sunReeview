"""A synthetic, deterministic records folder for the operator dashboard demo.

``build_demo_records(out, today)`` writes what a clone of the records repository holds
(contract 4.1): ``course.json``, ``roster.yml``, ``learners/<id>/profile.json`` and event
files, for six learners:

* 101 active (two devices, FSRS-6, studies almost every day, a few undos and a leech),
* 102 occasional (studies about every third day),
* 103 inactive (stopped five days ago),
* 104 waiting for consent (on the roster, no profile, no data),
* 105 sync switched off (data up to the day it was switched off),
* 106 erased (on the roster as erased, no folder).

The output is a pure function of ``today``: the same date gives the same bytes. Dates are
relative to ``today`` so the demo always looks current. The scheduler is a simple stand-in; it
only has to produce valid, plausible lines.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import random
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sunreeview import events as ev
from sunreeview.store.contentrepo import Course, Roster, RosterEntry
from sunreeview.store.profile import CONSENT_ITEMS, Consent, EnrolledDeck, Profile, Sync

MIN_CONSENT = "2026-12-a"
DECK_A = "m5xk2r7tq3ab"
DECK_B = "n5xk2r7tq3ab"
DECKS = {DECK_A: ("한국사 기초", 36), DECK_B: ("영어 어휘", 24)}
TEMPLATE = "t9f3a1c07"
UTC_OFFSET_MIN = 540

LEARNERS = (
    # id, alias, kind
    (101, "hana", "active"),
    (102, "jun", "occasional"),
    (103, "min", "inactive"),
    (104, "sora", "pending_consent"),
    (105, "dae", "sync_off"),
    (106, "yuri", "erased"),
)


def _note_id(i: int) -> str:
    digest = hashlib.sha256(f"demo-note-{i}".encode()).digest()
    return base64.b32encode(digest).decode("ascii").lower()[:16]


def _cards() -> list[tuple[str, str]]:
    """``(card_key, deck_id)`` of the demo decks, in a fixed order."""
    out: list[tuple[str, str]] = []
    i = 0
    for deck, (_name, count) in DECKS.items():
        for _ in range(count):
            out.append((f"{_note_id(i)}-{TEMPLATE}", deck))
            i += 1
    return out


@dataclass
class _Card:
    key: str
    deck: str
    ty: int = 0
    ivl: int = 0
    due: str | None = None
    lapses: int = 0
    seen: bool = False


class _Device:
    """Lines of one device with a strictly increasing ``seq`` and ``ts``."""

    def __init__(self, dev: str) -> None:
        self.dev = dev
        self.seq = 0
        self.ts = 0
        self.lines: dict[str, list[bytes]] = {}

    def add(self, make, want_ts: int) -> int:
        self.seq += 1
        self.ts = max(want_ts, self.ts + 1)
        e = make(self.seq, self.ts)
        moment = datetime.fromtimestamp(self.ts / 1000, tz=UTC)
        name = f"{moment.year:04d}-{moment.month:02d}.jsonl"
        self.lines.setdefault(name, []).append(ev.serialize_line(e, device_id=self.dev))
        return self.seq


def _utc_ms(day: date, hour: int, minute: int) -> int:
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)
    return int((local - timedelta(minutes=UTC_OFFSET_MIN)).timestamp() * 1000)


class _Sim:
    """A learner who answers cards day by day with a stand-in scheduler."""

    def __init__(self, gid: int, sched: str, skill: float) -> None:
        self.gid = gid
        self.rng = random.Random(f"sunreeview-demo-ops-{gid}")
        self.sched = sched
        self.skill = skill
        self.cards = [_Card(k, d) for k, d in _cards()]
        self.devices: dict[str, _Device] = {}

    def device(self, name: str) -> _Device:
        if name not in self.devices:
            digest = hashlib.sha256(f"{self.gid}-{name}".encode()).digest()
            dev_id = "d-" + base64.b32encode(digest).decode("ascii").lower()[:12]
            self.devices[name] = _Device(dev_id)
        return self.devices[name]

    def pick(self, day: date, count: int) -> list[_Card]:
        today = day.isoformat()
        due = [c for c in self.cards if c.ty in (1, 2, 3) and c.due is not None and c.due <= today]
        new = [c for c in self.cards if not c.seen]
        self.rng.shuffle(due)
        chosen = due[:count]
        room = min(4, count - len(chosen)) if due else min(6, count)
        chosen += new[: max(0, room)]
        return chosen

    def rating(self, c: _Card) -> int:
        p = self.skill - (0.1 if c.ty != 2 else 0.0) - min(c.lapses, 3) * 0.05
        r = self.rng.random()
        if r > p:
            return 1
        return self.rng.choices([2, 3, 4], [0.12, 0.7, 0.18])[0]

    def answer(self, d: _Device, c: _Card, day: date, ts: int, *, rating: int | None = None):
        rating = rating or self.rating(c)
        first = not c.seen
        fq = "new" if first else ("review" if c.ty == 2 else "learn")
        lastivl = c.ivl if c.ty == 2 else 0
        lk = None
        if rating == 1:
            if c.ty == 2:
                c.lapses += 1
            c.ty = 1 if first or c.ty != 2 else 3
            c.ivl = max(1, c.ivl // 2) if c.ty == 3 else 0
            qu, ivl_log, due = 1, -600, int(ts / 1000) + 600
            c.due = day.isoformat()  # learning cards come back the same day
            if c.lapses >= 3 and self.sched == "fsrs6":
                lk = 1
        else:
            grow = {2: 1.2, 3: 2.2, 4: 3.1}[rating]
            c.ivl = 1 if c.ty in (0, 1, 3) and c.ivl == 0 else max(1, round(max(c.ivl, 1) * grow))
            c.ty, qu, ivl_log = 2, 2, c.ivl
            c.due = (day + timedelta(days=c.ivl)).isoformat()
            due = c.due
        c.seen = True
        s = d_ = None
        if self.sched == "fsrs6":
            s, d_ = round(max(c.ivl, 0.5) * 1.1, 4), round(5 - 0.3 * (rating - 3), 4)
        after = ev.After(
            ty=c.ty,
            qu=qu,
            due=due,
            ivl=c.ivl,
            fac=2500 if self.sched == "sm2" else 0,
            left=1 if qu == 1 else 0,
            s=s,
            d=d_,
        )
        ms = int(self.rng.triangular(1500, 25_000, 6000))
        rk = 0 if fq in ("new", "learn") else 1
        did = c.deck

        def make(seq: int, t: int) -> ev.Rev:
            return ev.Rev(
                seq=seq,
                ts=t,
                card=c.key,
                rating=rating,
                rk=rk,
                fq=fq,
                did=did,
                ms=ms,
                ivl=ivl_log,
                lastivl=lastivl,
                fac=2500 if self.sched == "sm2" else 600,
                day=day.isoformat(),
                off=UTC_OFFSET_MIN,
                sched=self.sched,
                cv="a1b2c3d4e5f6",
                lk=lk,
                after=after,
            )

        seq = d.add(make, ts)
        return seq, ms

    def study_day(
        self, day: date, *, device: str, hour: int, count: int, undo_chance: float = 0.0
    ) -> None:
        d = self.device(device)
        t = _utc_ms(day, hour, self.rng.randrange(0, 30))
        for c in self.pick(day, count):
            if self.rng.random() < undo_chance:
                before = (c.ty, c.ivl, c.due, c.lapses, c.seen)
                seq, ms = self.answer(d, c, day, t)
                c.ty, c.ivl, c.due, c.lapses, c.seen = before
                d.add(lambda s, u, target=seq: ev.Undo(seq=s, ts=u, tgt=target), t + 500)
                t = d.ts + 2000
            seq, ms = self.answer(d, c, day, t)
            t = d.ts + ms + self.rng.randrange(800, 4000)
            if c.ty != 2 and c.lapses >= 3 and self.rng.random() < 0.5:
                d.add(
                    lambda s, u, key=c.key: ev.Ovr(seq=s, ts=u, op="susp", tgt=key, val=True),
                    t,
                )
                t = d.ts + 1000


def _write_events(root: Path, gid: int, sim: _Sim) -> None:
    for device in sim.devices.values():
        folder = root / "learners" / str(gid) / "events" / device.dev
        folder.mkdir(parents=True, exist_ok=True)
        for name, lines in device.lines.items():
            (folder / name).write_bytes(b"".join(lines))


def _profile(gid: int, alias: str, today: date, *, sync: bool, off_day: date | None) -> Profile:
    start = f"{(today - timedelta(days=70)).isoformat()}T01:00:00Z"
    sync_at = start if off_day is None else f"{off_day.isoformat()}T09:00:00Z"
    return Profile(
        github_id=gid,
        login_alias=alias,
        created_at=start,
        consent=Consent(version=MIN_CONSENT, at=start, items=CONSENT_ITEMS),
        sync=Sync(enabled=sync, epoch=1, at=sync_at),
        enrolled_decks=tuple(EnrolledDeck(deck=k, at=start) for k in DECKS),
        rev=1 if sync else 2,
        updated_at=sync_at,
    )


def build_demo_records(out: Path, today: date) -> Path:
    """Write the demo records folder below ``out`` (created if missing) and return it."""
    out.mkdir(parents=True, exist_ok=True)
    enrolled = today - timedelta(days=70)
    (out / "course.json").write_text(
        Course(
            course_id="c7q2m4x5ab3k",
            title="데모 과정",
            transport="unset",
            relay_url=None,
            records_repo=None,
            deck_repos=(),
            enrollment_mode="pending",
            v_max=1,
            min_app="0.1.0",
            min_consent=MIN_CONSENT,
            stale_days=7,
            merge_interval_s=3600,
        ).dumps(),
        encoding="utf-8",
        newline="\n",
    )
    entries = [
        RosterEntry(
            gid,
            enrolled,
            "erased" if kind == "erased" else "active",
            today - timedelta(days=9) if kind == "erased" else None,
        )
        for gid, _alias, kind in LEARNERS
    ]
    (out / "roster.yml").write_text(Roster(tuple(entries)).dumps(), encoding="utf-8", newline="\n")
    decks = {k: {"name": name, "cards": n} for k, (name, n) in DECKS.items()}
    (out / "ops-decks.json").write_text(
        json.dumps({"decks": decks}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    for gid, alias, kind in LEARNERS:
        if kind in ("pending_consent", "erased"):
            continue
        sim = _Sim(gid, "fsrs6" if kind == "active" else "sm2", {"active": 0.88}.get(kind, 0.8))
        off_day: date | None = None
        for back in range(60, -1, -1):
            day = today - timedelta(days=back)
            rng = sim.rng
            if kind == "active":
                if rng.random() < 0.92:
                    sim.study_day(
                        day, device="laptop", hour=21, count=rng.randrange(10, 22), undo_chance=0.03
                    )
                    if rng.random() < 0.3:
                        sim.study_day(day, device="phone", hour=8, count=rng.randrange(3, 8))
            elif kind == "occasional":
                if back <= 2 and back != 2:
                    continue
                if back == 2 or rng.random() < 0.33:
                    sim.study_day(day, device="laptop", hour=20, count=rng.randrange(6, 16))
            elif kind == "inactive":
                if back >= 5 and rng.random() < 0.7:
                    sim.study_day(day, device="laptop", hour=22, count=rng.randrange(8, 18))
                elif back == 5:
                    sim.study_day(day, device="laptop", hour=22, count=8)
            elif kind == "sync_off":
                off_day = today - timedelta(days=10)
                if day <= off_day and rng.random() < 0.6:
                    sim.study_day(day, device="laptop", hour=19, count=rng.randrange(6, 14))
        _write_events(out, gid, sim)
        folder = out / "learners" / str(gid)
        profile = _profile(gid, alias, today, sync=kind != "sync_off", off_day=off_day)
        (folder / "profile.json").write_text(profile.dumps(), encoding="utf-8", newline="\n")
    return out


@contextlib.contextmanager
def make_demo_records_dir(today: date | None = None) -> Iterator[Path]:
    """A temporary demo records folder, removed when the block ends."""
    with tempfile.TemporaryDirectory(prefix="sunreeview-demo-ops-") as tmp:
        yield build_demo_records(Path(tmp), today or date.today())
