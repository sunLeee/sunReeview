"""Build a synthetic records folder for the cache, rebuild and verify tests (contract 6, 8).

Usage::

    uv run python tests/fixtures/make_records.py [OUT_DIR]

``OUT_DIR`` defaults to ``tests/fixtures/records``. The folder holds
``events/<device id>/<YYYY-MM>[.pN].jsonl`` for three devices: two normal devices that
answer the same cards without knowing each other (concurrent answers, ``ts`` ties, T27),
and one import device. It covers every event kind, undo and consecutive undo, ``bs`` bury and
``lk`` leech side effects, a part rollover (``.p2``) and a month change.

The output is a pure function of ``seed``: the same seed gives the same bytes. The tests build
it again and compare it with the committed copy.
"""

from __future__ import annotations

import random
import shutil
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sunreeview import events as ev
from sunreeview.store.eventlog import EventLogWriter, LocalLayout

SEED = 20261217
DEV_LAPTOP = "d-laptopaaaa22"
DEV_PHONE = "d-phonebbbb222"
DEV_IMPORT = "i-importzzzz22"
GITHUB_ID = "1234567"

DECK = "m5xk2r7tq3ab"
DECK_SUB = "n5xk2r7tq3ab"
NOTES = [
    "e4ajq7ngxz5k2mrw",
    "f4ajq7ngxz5k2mrw",
    "g4ajq7ngxz5k2mrw",
    "h4ajq7ngxz5k2mrw",
    "i4ajq7ngxz5k2mrw",
    "j4ajq7ngxz5k2mrw",
]
TEMPLATES = ["t9f3a1c07", "t5d0e77b2"]
CARDS = [f"{n}-{t}" for n in NOTES for t in TEMPLATES]
DAYS = ["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]


def _ms(year: int, month: int, day: int, hour: int = 8) -> int:
    return int(datetime(year, month, day, hour, tzinfo=UTC).timestamp() * 1000)


T_START = _ms(2026, 11, 29)
STEP_MS = 3_600_000 * 4  # a step is four hours: five days cross the month boundary
SMALL_PART_BYTES = 6_144  # forces a few .pN files without large data

_LIMITS = ev.DEFAULT_LIMITS


def _after(rng: random.Random, rating: int, day: str) -> ev.After:
    if rating == 1:
        return ev.After(ty=3, qu=1, due=1_797_558_600, ivl=1, fac=0, left=1001, s=0.9, d=4.1)
    ivl = rng.choice([1, 2, 4, 7, 15])
    return ev.After(
        ty=2,
        qu=2,
        due=day,
        ivl=ivl,
        fac=0,
        left=0,
        s=round(rng.uniform(1.0, 30.0), 4),
        d=round(rng.uniform(1.0, 9.0), 4),
        lrt=1_797_471_123,
    )


def _rev(rng: random.Random, seq: int, ts: int, card: str, day: str, pe: str | None) -> ev.Rev:
    rating = rng.choice([1, 2, 3, 3, 3, 4])
    fq = rng.choice(["new", "learn", "day", "review", "review"])
    bs = None
    if fq == "new" and rng.random() < 0.5:
        bs = (TEMPLATES[1] if card.endswith(TEMPLATES[0]) else TEMPLATES[0],)
    lk = 1 if rating == 1 and rng.random() < 0.2 else None
    return ev.Rev(
        seq=seq,
        ts=ts,
        card=card,
        rating=rating,
        rk=0 if fq in ("new", "learn") else 1,
        fq=fq,
        did=rng.choice([DECK, DECK_SUB]),
        ms=rng.randint(800, 20_000),
        ivl=rng.choice([1, 3, 6, -600]),
        lastivl=rng.choice([0, 1, 3]),
        fac=0,
        day=day,
        off=540,
        sched="fsrs6",
        cv="a1b2c3d4e5f6",
        bs=bs,
        lk=lk,
        pe=pe,
        after=_after(rng, rating, day),
    )


def _day_of(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000, tz=UTC).strftime("%Y-%m-%d")


def build_records(out: Path, *, seed: int = SEED, steps: int = 70) -> Path:
    """Write the synthetic records folder below ``out`` (``out/events/...``) and return it."""
    rng = random.Random(seed)
    if out.exists():
        shutil.rmtree(out)
    work = out.parent / (out.name + ".build")
    if work.exists():
        shutil.rmtree(work)
    layout = LocalLayout.for_user(work, GITHUB_ID)
    now = [T_START]
    limits = replace(_LIMITS, part_bytes=SMALL_PART_BYTES)
    last_write: dict[str, str] = {}  # card -> event id of the last sched write this device knew
    seen_seqs: dict[str, list[int]] = {DEV_LAPTOP: [], DEV_PHONE: []}
    writers = {
        dev: EventLogWriter(layout, dev, limits=limits, clock=lambda: now[0], durable=False)
        for dev in (DEV_LAPTOP, DEV_PHONE)
    }
    # Both devices share one lock path, so they cannot be open together: write in turns.
    plan: list[tuple[str, int]] = []
    for step in range(steps):
        ts = T_START + step * STEP_MS // 2
        who = rng.choice([DEV_LAPTOP, DEV_PHONE, DEV_LAPTOP, DEV_PHONE, "both"])
        for dev in (DEV_LAPTOP, DEV_PHONE) if who == "both" else (who,):
            plan.append((dev, ts))  # "both" gives equal ts on two devices (T08)

    def run(dev: str) -> None:
        with writers[dev] as writer:
            for who, ts in plan:
                if who != dev:
                    continue
                now[0] = ts
                kind = rng.random()
                day = _day_of(ts)
                if writer.last_seq == 0:
                    writer.append_new(
                        lambda seq, t: ev.Cfg(seq=seq, ts=t, key="rollover", scope="all", val=4)
                    )
                    writer.append_new(
                        lambda seq, t: ev.Cfg(seq=seq, ts=t, key="app", scope="all", val="0.1.0")
                    )
                card = rng.choice(CARDS)
                if kind < 0.55:
                    pe = last_write.get(card)
                    writer.append_new(
                        lambda seq, t, c=card, d=day, p=pe: _rev(rng, seq, t, c, d, p)
                    )
                    last_write[card] = f"{dev}:{writer.last_seq}"
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.62:
                    note = rng.choice(NOTES)
                    writer.append_new(
                        lambda seq, t, n=note: ev.Ovr(
                            seq=seq,
                            ts=t,
                            op="tag",
                            tgt=n,
                            val=ev.TagVal(n="marked", on=rng.random() < 0.7),
                        )
                    )
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.68:
                    writer.append_new(
                        lambda seq, t, c=card: ev.Ovr(
                            seq=seq, ts=t, op="susp", tgt=c, val=rng.random() < 0.5
                        )
                    )
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.74:
                    writer.append_new(
                        lambda seq, t, c=card, d=day: ev.Ovr(
                            seq=seq, ts=t, op="bury", tgt=c, val=rng.random() < 0.7, day=d, off=540
                        )
                    )
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.78:
                    writer.append_new(
                        lambda seq, t, c=card: ev.Ovr(
                            seq=seq, ts=t, op="flag", tgt=c, val=rng.randint(0, 7)
                        )
                    )
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.82:
                    writer.append_new(
                        lambda seq, t, d=day: ev.Ovr(
                            seq=seq,
                            ts=t,
                            op="extend",
                            tgt=DECK,
                            val=ev.ExtendVal(new=rng.randint(0, 20), rev=rng.randint(0, 50)),
                            day=d,
                            off=540,
                        )
                    )
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.86:
                    pe = last_write.get(card)
                    writer.append_new(
                        lambda seq, t, c=card, p=pe: ev.Ovr(
                            seq=seq,
                            ts=t,
                            op="sched",
                            tgt=c,
                            val=ev.SchedVal(why="forget", rc=rng.random() < 0.5),
                            pe=p,
                            after=ev.After(
                                ty=0, qu=0, due=1024, ivl=0, fac=0, left=0, s=None, d=None
                            ),
                        )
                    )
                    last_write[card] = f"{dev}:{writer.last_seq}"
                    seen_seqs[dev].append(writer.last_seq)
                elif kind < 0.94 and seen_seqs[dev]:
                    target = seen_seqs[dev].pop(rng.randrange(len(seen_seqs[dev])))
                    writer.append_new(lambda seq, t, g=target: ev.Undo(seq=seq, ts=t, tgt=g))
                else:
                    writer.append_new(
                        lambda seq, t: ev.Cfg(
                            seq=seq,
                            ts=t,
                            key="new_limit",
                            scope=f"d:{DECK}",
                            val=rng.randint(0, 40),
                        )
                    )

    run(DEV_LAPTOP)
    run(DEV_PHONE)

    _write_import_device(layout.events_dir(DEV_IMPORT))
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(layout.records_dir, out)
    shutil.rmtree(work)
    return out


def _write_import_device(folder: Path) -> None:
    """An import device: ``rev`` lines without the optional fields, and a ranged undo."""
    folder.mkdir(parents=True, exist_ok=True)
    t0 = _ms(2026, 11, 28)
    lines: list[ev.Event] = []
    for i, card in enumerate(CARDS[:4], start=1):
        lines.append(
            ev.Rev(
                seq=i,
                ts=t0 + i,
                card=card,
                rating=3,
                rk=1,
                ms=0,
                ivl=10,
                lastivl=5,
                fac=2500,
                sched="import",
            )
        )
    lines.append(ev.Undo(seq=5, ts=t0 + 5, tgt=3, td=DEV_IMPORT, to=4))
    data = b"".join(ev.serialize_line(e, device_id=DEV_IMPORT) for e in lines)
    (folder / "2026-11.jsonl").write_bytes(data)


def main(argv: list[str]) -> int:
    default = Path(__file__).resolve().parent / "records"
    out = Path(argv[1]) if len(argv) > 1 else default
    build_records(out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
