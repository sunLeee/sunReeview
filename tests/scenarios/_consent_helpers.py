"""Helpers of the consent scenarios (scenario F): events, a fixed clock, a small app shell.

``LearnerApp`` is a thin stand-in for the app. It only joins real modules (event writer,
cache, profile rules, upload planning) the way the contract describes. It holds no rule of
its own except where a comment says that the code has no such function yet.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sunreeview import events as ev
from sunreeview.ids import new_device_id
from sunreeview.store import cache as ca
from sunreeview.store import profile as pf
from sunreeview.store import rebuild as rb
from sunreeview.store.append import append_new_and_update_cache
from sunreeview.store.eventlog import EventLogWriter, LocalLayout

GITHUB_ID = 1234567
MIN_CONSENT = "2026-12-a"
DECK = "m5xk2r7tq3ab"
NOTE = "e4ajq7ngxz5k2mrw"
CARD = NOTE + "-t9f3a1c07"
CARD2 = NOTE + "-t5d0e77b2"
T0 = 1_797_471_000_000  # 2026-12-17, above the lower bound of 6.2
AT1 = "2026-12-17T01:23:45Z"
AT2 = "2026-12-17T01:30:00Z"
AT3 = "2026-12-18T08:00:00Z"
AT4 = "2026-12-19T09:00:00Z"
DEV_FIRST = "d-aaaaaaaaaaaa"
DEV_SECOND = "d-bbbbbbbbbbbb"


def review(seq: int, ts: int, card: str = CARD, rating: int = 3) -> ev.Rev:
    """A valid review line of one card."""
    after = ev.After(ty=2, qu=2, due="2026-12-18", ivl=1, fac=0, left=0, s=2.0, d=3.0)
    return ev.Rev(
        seq=seq,
        ts=ts,
        card=card,
        rating=rating,
        rk=1,
        ms=1000,
        ivl=1,
        lastivl=0,
        fac=0,
        sched="fsrs6",
        fq="review",
        did=DECK,
        day="2026-12-17",
        off=540,
        cv="a1b2c3d4e5f6",
        after=after,
    )


class LearnerApp:
    """One learner's app data folder with a fixed clock."""

    def __init__(self, tmp_path: Path) -> None:
        self.layout = LocalLayout.for_user(tmp_path, str(GITHUB_ID))
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        self.profile_path = self.layout.data_dir / "profile.json"
        self.conn: sqlite3.Connection = ca.connect(self.layout.cache_path)
        self.device = DEV_FIRST
        self._now = T0

    def _clock(self) -> int:
        self._now += 1000
        return self._now

    def study(self, card: str = CARD, rating: int = 3) -> None:
        """Answer a card: append the line, then update the cache (6.10 rule 5)."""
        with EventLogWriter(self.layout, self.device, clock=self._clock, durable=False) as writer:
            out = append_new_and_update_cache(
                writer, lambda seq, ts: review(seq, ts, card, rating), self.conn
            )
        assert out.cache_updated

    def card_reps(self) -> dict[str, int]:
        """What the cache shows: the answer count of each card."""
        rows = self.conn.execute("SELECT card_key, reps FROM cards ORDER BY card_key")
        return {key: reps for key, reps in rows}

    def save_profile(self, profile: pf.Profile) -> None:
        """Write profile.json, after the same check the server makes (5.3 rule 3, V11)."""
        stored = self.read_profile()
        pf.check_write(stored, profile, folder_id=GITHUB_ID)
        self.profile_path.write_bytes(profile.to_bytes())

    def read_profile(self) -> pf.Profile | None:
        if not self.profile_path.exists():
            return None
        return pf.Profile.loads(self.profile_path.read_bytes())

    @property
    def profile(self) -> pf.Profile:
        """The profile on disk (the test fails if there is none)."""
        stored = self.read_profile()
        assert stored is not None
        return stored

    def own_file_size(self) -> int:
        """Bytes of the own device's (single) event file."""
        [path] = self.layout.events_dir(self.device).glob("*.jsonl")
        return path.stat().st_size

    def state(self) -> pf.ShareState:
        return pf.derive_state(self.read_profile(), min_consent=MIN_CONSENT)

    def send_plan(self, server_files: dict[str, tuple[int, str]] | None = None) -> list[str]:
        """The files with bytes to send for the own device, as ``name:offset:length``.

        The code has no single "what may leave this machine" function. This applies the
        server gate of V13 first (no consent or sync off means nothing is planned) and then
        the upload comparison of 9.4.
        """
        try:
            pf.check_accepts_events(self.read_profile(), MIN_CONSENT)
        except pf.ProfileError:
            return []
        plan = rb.plan_upload(self.layout.events_dir(self.device), server_files or {})
        return [f"{name}:{offset}:{len(data)}" for name, offset, data in plan.tails]

    def start_new_device(self, entropy: bytes) -> None:
        """Write on a new device id from now on (10.3 turn-on step 2).

        The old device files stay as read-only local history. The code has no function that
        keeps the new id in a stored place yet (CI-17), so the app shell only remembers it.
        """
        self.device = new_device_id(entropy)

    def follow_server_profile(self, server_bytes: bytes) -> bool:
        """Take the server's profile when it wins (5.3 rule 2) and report a larger epoch.

        The code has no function that compares the server epoch with the local one (10.3
        turn-on step 4), so the comparison is written out here. A True result means the
        caller must seal the unsent lines and start a new device id.
        """
        local = self.profile_path.read_bytes()
        winner = pf.pick_winner(local, server_bytes)
        if winner == local:
            return False
        before = pf.Profile.loads(local)
        after = pf.Profile.loads(winner)
        self.save_profile(after)
        return after.sync.epoch > before.sync.epoch
