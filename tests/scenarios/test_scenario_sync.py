"""Scenarios C and D: several devices of one learner, offline answers and a device id fork.

Each "install" is a separate data directory with its own writer, its own cache and its own
device id. The "server" is a plain dict of file bytes that only moves bytes the way the sync
procedure of contract 9.4 does: ``plan_upload`` decides what to send and
``receive_remote_file`` stores what comes back. Clocks are passed in, never read.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from sunreeview import events as ev
from sunreeview.store import append as ap
from sunreeview.store import cache as ca
from sunreeview.store import fold as fo
from sunreeview.store import rebuild as rb
from sunreeview.store.eventlog import EventLogWriter, LocalLayout, resolve_device_fork

DEV_A = "d-aaaaaaaaaaaa"
DEV_B = "d-bbbbbbbbbbbb"
DEV_C = "d-cccccccccccc"
DEV_NEW = "d-nnnnnnnnnnnn"

NOTE = "e4ajq7ngxz5k2mrw"
CARD = NOTE + "-t9f3a1c07"
SIB = NOTE + "-t5d0e77b2"
DECK = "m5xk2r7tq3ab"
DAY = "2026-12-17"
T0 = 1_797_471_000_000  # a fixed morning of 2026-12-17


def make_rev(seq: int, ts: int, *, card: str, ivl: int, ms: int = 1000, pe: str | None = None):
    """A review line whose visible schedule is told apart by ``ivl``."""
    after = ev.After(
        ty=2, qu=2, due=f"2026-12-{17 + ivl:02d}", ivl=ivl, fac=0, left=0, s=2.0, d=3.0
    )
    return ev.Rev(
        seq=seq, ts=ts, card=card, rating=3, rk=1, ms=ms, ivl=ivl, lastivl=0, fac=0,
        sched="fsrs6", fq="review", did=DECK, day=DAY, off=540, cv="a1b2c3d4e5f6",
        pe=pe, after=after,
    )  # fmt: skip


@dataclass
class Server:
    """The server side of 9.4: the bytes of every device file, nothing else."""

    files: dict[tuple[str, str], bytes] = field(default_factory=dict)

    def of_device(self, dev: str) -> dict[str, bytes]:
        return {name: data for (d, name), data in self.files.items() if d == dev}

    def digests(self, dev: str) -> dict[str, tuple[int, str]]:
        return {n: (len(b), rb._sha(b)) for n, b in self.of_device(dev).items()}

    def pairs(self, order: str = "forward") -> list[tuple[str, ev.Event]]:
        """Every parsed line of the server, in the file order asked for."""
        keys = sorted(self.files, reverse=order == "reverse")
        out = []
        for dev, name in keys:
            for raw in self.files[(dev, name)].split(b"\n")[:-1]:
                parsed = ev.parse_line(raw, device_id=dev)
                assert not isinstance(parsed, ev.UnknownEvent)
                out.append((dev, parsed))
        return out

    def write_folder(self, root: Path, order: str) -> Path:
        """Lay the server's files out as a records folder, creating them in ``order``."""
        for dev, name in sorted(self.files, reverse=order == "reverse"):
            (root / dev).mkdir(parents=True, exist_ok=True)
            (root / dev / name).write_bytes(self.files[(dev, name)])
        return root


@dataclass
class Install:
    """One device of the learner: data directory, device id and cache."""

    layout: LocalLayout
    device: str
    conn: object = field(default_factory=ca.connect)

    @classmethod
    def new(cls, tmp_path: Path, name: str, device: str) -> Install:
        install = cls(LocalLayout(tmp_path / name), device)
        rb.update_cache(install.conn, install.layout.events_root)
        return install

    def refresh(self) -> rb.RebuildReport:
        return rb.update_cache(self.conn, self.layout.events_root)

    def answer(self, clock_ms: int, card: str, ivl: int, ms: int = 1000, *, cached: bool = True):
        """Answer a card at ``clock_ms`` the way the app does: ts rule, pe, then cache update."""
        max_ts = self.conn.execute("SELECT max(ts) FROM events").fetchone()[0] if cached else None
        row = self.conn.execute(
            "SELECT device || ':' || seq FROM events WHERE k = 'rev'"
            " AND json_extract(body, '$.card') = ? ORDER BY ts DESC, device DESC, seq DESC",
            (card,),
        ).fetchone()
        pe = row[0] if row else None
        with EventLogWriter(self.layout, self.device, clock=lambda: clock_ms, durable=False) as w:
            out = ap.append_new_and_update_cache(
                w, lambda s, t: make_rev(s, t, card=card, ivl=ivl, ms=ms, pe=pe), self.conn,
                max_cached_ts=max_ts,
            )  # fmt: skip
        assert out.cache_updated
        return out.appended

    def push(self, server: Server) -> None:
        """9.4 steps 4 to 7: send the tail of every own file whose server copy is a prefix."""
        plan = rb.plan_upload(self.layout.events_dir(self.device), server.digests(self.device))
        assert not plan.diverged, plan.diverged
        for name, offset, tail in plan.tails:
            old = server.files.get((self.device, name), b"")
            assert len(old) == offset
            server.files[(self.device, name)] = old + tail

    def pull(self, server: Server) -> None:
        """9.4 step 8: store the server's copy of every other device file, then update the cache."""
        for (dev, name), data in server.files.items():
            if dev != self.device:
                rb.receive_remote_file(self.layout.events_root, self.device, dev, name, data)
        self.refresh()

    def sync(self, server: Server) -> None:
        self.push(server)
        self.pull(server)

    def digest(self) -> str:
        return ca.cache_digest(self.conn)

    def card(self, key: str) -> dict:
        row = self.conn.execute(
            "SELECT sched, reps FROM cards WHERE card_key = ?", (key,)
        ).fetchone()
        return {**json.loads(row[0]), "reps": row[1]}

    def forks(self) -> list[tuple[str, str, str]]:
        return sorted(self.conn.execute("SELECT card, event, prev FROM forks"))


def two_devices_answer_offline(tmp_path: Path) -> tuple[Server, Install, Install]:
    """A answers a card, B gets it, then both answer it offline and sync (later answer: B)."""
    server = Server()
    a = Install.new(tmp_path, "a", DEV_A)
    b = Install.new(tmp_path, "b", DEV_B)
    a.answer(T0, CARD, ivl=3)
    a.sync(server)
    b.sync(server)
    # Both are offline now. B's clock is 10 seconds later than A's.
    a.answer(T0 + 10_000, CARD, ivl=6)
    b.answer(T0 + 20_000, CARD, ivl=1)
    for install in (a, b, a):
        install.sync(server)
    return server, a, b


def test_two_devices_answer_one_card_offline_and_the_later_answer_wins_on_both(
    tmp_path: Path,
) -> None:
    server, a, b = two_devices_answer_offline(tmp_path)

    # Both devices show the same state: the later answer (B, ivl 1) decides the schedule.
    assert a.digest() == b.digest()
    assert a.card(CARD)["ivl"] == b.card(CARD)["ivl"] == 1
    # Every answer counts, even the one whose schedule lost (7.6).
    assert a.card(CARD)["reps"] == 3
    # The concurrent answer is recorded in the fork diagnostics, the same on both devices.
    assert a.forks() == b.forks() == [(CARD, f"{DEV_B}:1", f"{DEV_A}:2")]

    # Reading the same lines in another order changes nothing.
    expected = a.digest()
    for order in ("forward", "reverse"):
        pairs = server.pairs(order)
        for stream in (pairs, pairs[::-1], sorted(pairs, key=lambda p: p[0], reverse=True)):
            state = fo.fold(stream)
            assert fo.digest(state) == expected
            assert state.sched[CARD].ivl == 1
        folder = server.write_folder(tmp_path / f"records-{order}", order)
        assert rb.rebuild_digest(folder) == expected


def test_equal_timestamps_are_settled_by_device_id_whatever_the_reading_order(
    tmp_path: Path,
) -> None:
    server = Server()
    a = Install.new(tmp_path, "a", DEV_A)
    b = Install.new(tmp_path, "b", DEV_B)
    # Two devices without a shared past answer the same card in the very same millisecond.
    a.answer(T0, CARD, ivl=5)
    b.answer(T0, CARD, ivl=2)
    a.sync(server)
    b.sync(server)
    a.sync(server)

    # The sort key is (ts, device id, seq): the larger device id is "later" and wins.
    assert a.digest() == b.digest()
    assert a.card(CARD)["ivl"] == b.card(CARD)["ivl"] == 2
    assert a.card(CARD)["reps"] == 2
    assert a.forks() == [(CARD, f"{DEV_B}:1", f"{DEV_A}:1")]
    # The result does not depend on which device file is read first.
    for order in ("forward", "reverse"):
        folder = server.write_folder(tmp_path / f"records-{order}", order)
        assert rb.rebuild_digest(folder) == a.digest()


def test_a_cloned_install_forks_its_device_id_and_no_unsent_line_is_lost(tmp_path: Path) -> None:
    server = Server()
    x = Install.new(tmp_path, "x", DEV_A)
    # Shared past: three answers (the second is a sibling card) already on the server.
    x.answer(T0, CARD, ivl=3)
    x.answer(T0 + 1_000, SIB, ivl=3)
    x.answer(T0 + 2_000, CARD, ivl=4)
    x.sync(server)
    # The user restores a backup of the data directory on a second machine: same device id.
    shutil.copytree(x.layout.data_dir, tmp_path / "y")
    y = Install(LocalLayout(tmp_path / "y"), DEV_A)
    y.refresh()
    # The original goes on and syncs.
    x.answer(T0 + 10_000, SIB, ivl=5)
    x.answer(T0 + 20_000, CARD, ivl=9)
    x.sync(server)
    # The clone answers too, undoes one of its own answers and one answer of the shared past.
    with EventLogWriter(y.layout, DEV_A, clock=lambda: T0 + 11_000, durable=False) as w:
        w.append(make_rev(4, T0 + 11_000, card=CARD, ivl=7, ms=2000))
        w.append(make_rev(5, T0 + 12_000, card=CARD, ivl=8, ms=3000, pe=f"{DEV_A}:4"))
        w.append(ev.Undo(seq=6, ts=T0 + 13_000, tgt=4))  # undo of its own unsent answer
        w.append(ev.Undo(seq=7, ts=T0 + 14_000, tgt=2))  # undo of an answer already sent
    y.refresh()

    # Syncing the clone is refused: the server's file is not a prefix of the local one.
    plan = rb.plan_upload(y.layout.events_dir(DEV_A), server.digests(DEV_A))
    assert plan.diverged == ("2026-12.jsonl",) and not plan.tails

    # The unsent lines move to a new device id; the old files go back to the server's bytes.
    result = resolve_device_fork(
        y.layout, DEV_A, server.of_device(DEV_A), new_device_id_=DEV_NEW, durable=False
    )
    assert result.forked and result.new_device_id == DEV_NEW
    assert (result.moved_lines, result.retargeted_undos, result.dropped_lines) == (4, 1, 0)
    assert (y.layout.events_dir(DEV_A) / "2026-12.jsonl").read_bytes() == server.files[
        (DEV_A, "2026-12.jsonl")
    ]

    # From now on the clone is a new device; both installs sync and meet at the same state.
    y.device = DEV_NEW
    for install in (y, x, y):
        install.sync(server)
    assert x.digest() == y.digest() == rb.rebuild_digest(server.write_folder(tmp_path / "s", "x"))
    # Nothing is lost: CARD keeps 3 shared/original answers and the clone's second answer,
    # the clone's own undone answer is gone, and SIB lost its first answer to the clone's undo.
    assert x.card(CARD)["reps"] == 4
    assert x.card(SIB)["reps"] == 1
    assert x.card(CARD)["ivl"] == 9  # the original's last answer is still the latest in time
    total_ms = x.conn.execute("SELECT sum(ms) FROM deck_ms").fetchone()[0]
    assert total_ms == 3 * 1000 + 3000 + 1000  # CARD: 3 answers + the clone's; SIB: one


def test_a_new_device_rebuilds_the_cache_from_the_server_files_and_matches(tmp_path: Path) -> None:
    server, a, b = two_devices_answer_offline(tmp_path)
    forks_before = a.forks()

    # A new laptop downloads every device file of the learner and builds its cache.
    c = Install.new(tmp_path, "c", DEV_C)
    c.pull(server)
    assert c.digest() == a.digest() == b.digest()
    assert c.card(CARD) == a.card(CARD)

    # Its clock is far behind the others, yet its first answer is the latest (ts rule 6.2).
    stored = c.answer(T0 - 3_600_000, CARD, ivl=12)
    assert stored.ts > T0 + 20_000
    for install in (c, a, b):
        install.sync(server)

    # It was made on top of the latest state, so everybody agrees and no new fork appears.
    assert a.digest() == b.digest() == c.digest()
    assert a.card(CARD)["ivl"] == 12 and a.card(CARD)["reps"] == 4
    assert a.forks() == c.forks() == forks_before
