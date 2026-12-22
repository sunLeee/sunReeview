"""Scenarios C1 to C4 of the sync client (contract 9.4, 9.6, 10.1 to 10.3, 11.3, 11.4).

Real files in ``tmp_path``, the real ``SyncManager``, a local fake GitHub device flow and relay
over real HTTP on ``127.0.0.1`` (see ``_sync_client_helpers``). Clocks and sleeps are injected.
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

from _sync_client_helpers import (
    DEV_A,
    GITHUB_ID,
    FakeServer,
    Learner,
    World,
    seqs_and_ivls,
)

from sunreeview import events as ev
from sunreeview.app.syncstate import DeviceInfo, SyncState
from sunreeview.store.profile import CONSENT_ITEMS


def _assert_private(path: Path) -> None:
    """The auth file exists and, on POSIX, is 0600 (Windows has no mode bits; its ACL decides)."""
    assert path.is_file()
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def _server_file(world: World, learner: Learner, device: str | None = None) -> bytes:
    dev = device or learner.device
    return b"".join(b for p, b in sorted(world.files.items()) if p.startswith(f"events/{dev}/"))


def test_c1_login_consent_and_first_sync(tmp_path: Path) -> None:
    """Device flow with a pending answer, nothing sent before consent, then lines go up."""
    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        assert me.mgr.sync_status()["logged_in"] is False

        # Device flow: too early (no network), slow_down widens the interval, then approved.
        start = me.mgr.login_start()
        assert (start["user_code"], start["interval"]) == ("WDJB-MJHT", 5)
        assert me.mgr.login_poll()["status"] == "pending"
        assert world.token_polls == 0  # asked before `interval` passed: no request
        world.slow_down_once = True
        me.clock.advance(5)
        assert me.mgr.login_poll()["status"] == "pending"
        me.clock.advance(5)  # the interval is 10 now
        assert me.mgr.login_poll()["status"] == "pending" and world.token_polls == 1
        me.clock.advance(10)
        world.approved = True
        poll = me.mgr.login_poll()
        assert poll["status"] == "ok" and poll["github_id"] == GITHUB_ID
        auth = tmp_path / "sunreeview" / "sync-auth.json"
        _assert_private(auth)

        # Offline study. No consent yet: nothing is created and nothing is sent.
        me.study(1, 2, 3)
        posts_before = len(world.posts())
        result = me.mgr.sync_now()
        assert result["ok"] and result["skipped"] == "no_consent" and result["state"] == "K0"
        assert not (me.layout.records_dir / "profile.json").exists()
        assert len(world.posts()) == posts_before == 0
        assert world.files == {} and world.profile is None

        # The consent screen: nine items, a real line, the bytes that would go.
        text = me.mgr.consent_text()
        assert [i["id"] for i in text["items"]] == list(CONSENT_ITEMS) and len(text["items"]) == 9
        assert all(i["ko"] and i["en"] for i in text["items"])
        sample = ev.parse_line(text["sample_line"].encode(), device_id=DEV_A)
        assert isinstance(sample, ev.Rev)
        local = me.own_files()
        [(path, data)] = local.items()
        assert text["preview"]["unsent_lines"] == 3 and text["preview"]["unsent_bytes"] == len(data)
        assert text["preview"]["head"][0] == data.split(b"\n")[0].decode()
        assert me.mgr.grant_consent(["card_id"])["ok"] is False  # all nine or nothing

        me.consent()
        profile = json.loads((me.layout.records_dir / "profile.json").read_bytes())
        assert profile["sync"] == {"enabled": True, "epoch": 1, "at": profile["sync"]["at"]}
        assert profile["consent"]["items"] == list(CONSENT_ITEMS)

        # First sync: the profile and the whole file go up, the offset is recorded.
        result = me.mgr.sync_now()
        assert result["ok"] and result["sent_lines"] == 3 and result["profile_sent"]
        assert world.files[path] == data
        assert world.profile is not None and world.profile["rev"] == 1
        state = SyncState.load(me.layout.sync_state_path)
        assert (state.files[path].size, state.files[path].sha256) == (len(data), _sha(data))
        assert me.mgr.sync_status()["unsent_lines"] == 0

        # Nothing new: no request. Two more lines: only the tail goes, from the old offset.
        count = len(world.relay_log)
        again = me.mgr.sync_now()
        assert again["ok"] and again["sent_lines"] == 0 and again["requests"] == 0
        assert [m for m, _ in world.relay_log[count:]] == ["GET"]  # the state read only
        me.study(4, 5)
        assert me.mgr.sync_now()["sent_lines"] == 2
        assert world.sync_bodies[-1]["files"][0]["base"]["size"] == len(data)
        assert _server_file(world, me) == me.own_files()[path]

        # No secret is stored next to the learning records.
        for found in me.layout.data_dir.rglob("*"):
            if found.is_file():
                assert world.access_token.encode() not in found.read_bytes()
                assert world.refresh_token.encode() not in found.read_bytes()


def test_c2_relay_down_then_back(tmp_path: Path) -> None:
    """503 for a while: study goes on, lines stay, and every line arrives exactly once."""
    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        me.consent()
        me.study(1, 2)
        assert me.mgr.sync_now()["ok"]

        world.down = True
        me.study(3, 4)
        before = me.own_files()
        down = me.mgr.sync_now()
        assert not down["ok"] and down["error"]["code"] == "E_BUSY"
        assert len(me.clock.sleeps) == 5  # 1, 2, 4, 8, 16 seconds, +-50%
        for attempt, wait in enumerate(me.clock.sleeps):
            assert 2**attempt * 0.5 <= wait <= 2**attempt * 1.5
        me.study(5)  # learning continues while the relay is away
        assert me.mgr.sync_status()["unsent_lines"] == 3
        assert all(me.own_files()[p].startswith(b) for p, b in before.items())

        world.down = False
        assert me.mgr.sync_now()["sent_lines"] == 3
        [(path, data)] = me.own_files().items()
        assert world.files[path] == data
        assert [s for s, _ in seqs_and_ivls(world.files[path], DEV_A)] == [1, 2, 3, 4, 5]

        # A lost answer (applied, then 503): the retry is recognised, nothing is doubled.
        me.study(6)
        world.apply_then_fail = 1
        lost = me.mgr.sync_now()
        assert lost["ok"] and world.files[path] == me.own_files()[path]
        assert [s for s, _ in seqs_and_ivls(world.files[path], DEV_A)] == [1, 2, 3, 4, 5, 6]

        # 429 with Retry-After is obeyed to the second; a 409 means read the state again.
        me.study(7)
        me.clock.sleeps.clear()
        world.sync_failures, world.retry_after = [429], "7"
        reads = sum(1 for m, p in world.relay_log if p == "/v1/state")
        world.force_409 = 1
        done = me.mgr.sync_now()
        assert done["ok"] and me.clock.sleeps == [7.0]
        assert sum(1 for m, p in world.relay_log if p == "/v1/state") == reads + 2
        assert world.files[path] == me.own_files()[path]


def test_c3_device_fork_moves_lines_to_a_new_device(tmp_path: Path) -> None:
    """Another install wrote the same device id: the unsent lines move, nothing is lost."""
    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        me.consent()
        me.study(1, 2, 3)
        assert me.mgr.sync_now()["ok"]
        [(path, shared)] = me.own_files().items()

        # The other install (a restored backup) took seq 3 for a different answer and went on.
        keep = b"\n".join(shared.split(b"\n")[:2]) + b"\n"
        server_copy = keep + _line(3, 90, shared) + _line(4, 91, shared)
        world.files[path] = server_copy

        me.study(4, 5)  # seq 4 and 5 here: unsent, and seq 3 here is not on the server any more
        result = me.mgr.sync_now()
        assert result["ok"] and result["forked"]
        new_device = me.device
        assert new_device != DEV_A and result["new_device_id"] == new_device

        # The old file holds the server's bytes; the unsent lines are in the new device.
        assert me.own_files(DEV_A)[path] == server_copy
        assert world.files[path] == server_copy
        [(new_path, new_data)] = me.own_files(new_device).items()
        assert world.files[new_path] == new_data
        assert seqs_and_ivls(new_data, new_device) == [(1, 3), (2, 4), (3, 5)]
        assert me.mgr.sync_status()["unsent_lines"] == 0

        # Writing goes on under the new id, and it syncs with a plain tail.
        me.study(6)
        assert me.mgr.sync_now()["sent_lines"] == 1
        assert seqs_and_ivls(world.files[new_path], new_device)[-1] == (4, 6)
        assert result["state"] == "K1"
        info = DeviceInfo.load(me.layout.data_dir / "device.json")
        assert info.device_id == new_device and info.pending_fork_id is None


def test_c4_off_on_seal_epoch_and_relogin(tmp_path: Path) -> None:
    """Switch sync off and on, follow another device's epoch, and survive a revoked token."""
    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        me.consent()
        me.study(1, 2)
        assert me.mgr.sync_now()["ok"]
        [(path_a, synced)] = me.own_files().items()
        me.study(3, 4)  # unsent when sync goes off

        off = me.mgr.set_sync(False)
        assert off["ok"] and off["state"] == "K2" and off["epoch"] == 1
        assert me.mgr.sync_status()["sealed_devices"] == [DEV_A]
        pushed = me.mgr.sync_now()  # only the profile goes
        assert pushed["ok"] and pushed["sent_lines"] == 0 and pushed["profile_sent"]
        assert world.profile is not None and world.profile["sync"]["enabled"] is False
        assert world.profile["rev"] == 2 and world.files[path_a] == synced
        me.study(5)  # still written locally, never sent
        assert me.mgr.sync_now()["sent_lines"] == 0 and world.files[path_a] == synced

        # Switch on: epoch + 1 and a new device id. The sealed file never leaves.
        on = me.mgr.set_sync(True)
        assert on["ok"] and on["state"] == "K1" and on["epoch"] == 2
        second = me.device
        assert second != DEV_A
        me.study(6, 7)
        assert me.mgr.sync_now()["sent_lines"] == 2
        assert world.files[path_a] == synced
        assert world.profile["sync"]["epoch"] == 2 and world.profile["rev"] == 3
        assert seqs_and_ivls(_server_file(world, me), second) == [(1, 6), (2, 7)]
        assert len(me.own_files(DEV_A)[path_a]) > len(synced)  # sealed lines stay on this disk

        # Another device switched sync off and on twice: its epoch is larger. Seal, new id.
        me.study(8)
        remote = dict(world.profile, rev=9)
        remote["sync"] = {"enabled": True, "epoch": 4, "at": remote["sync"]["at"]}
        world.profile = remote
        followed = me.mgr.sync_now()
        assert followed["ok"] and followed["sent_lines"] == 0 and me.device not in (DEV_A, second)
        status = me.mgr.sync_status()
        assert status["epoch"] == 4 and second in status["sealed_devices"]
        assert status["unsent_lines"] == 0

        # A revoked token: 401, no refresh is tried, the learner must log in again.
        third = me.device
        me.study(9)
        world.revoked = True
        denied = me.mgr.sync_now()
        assert not denied["ok"] and denied["relogin_required"]
        assert denied["error"]["code"] == "E_AUTH"
        assert world.refreshes == 0
        status = me.mgr.sync_status()
        assert status["relogin_required"] and not status["logged_in"]
        assert me.own_files(third)  # the local line is still there
        _assert_private(tmp_path / "sunreeview" / "sync-auth.json")

        world.revoked = False
        me.login()
        assert me.mgr.sync_status()["relogin_required"] is False
        assert me.mgr.sync_now()["sent_lines"] == 1
        assert seqs_and_ivls(_server_file(world, me, third), third)[-1] == (1, 9)


def _sha(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _line(seq: int, ivl: int, model: bytes) -> bytes:
    """A line of the other install: ``model`` is a line of this device, re-numbered."""
    from _sync_client_helpers import make_rev

    ts = ev.parse_line(model.split(b"\n")[0], device_id=DEV_A).ts + 100_000 + seq
    return ev.serialize_line(make_rev(seq, ts, ivl), device_id=DEV_A)


def test_c5_rejection_erasure_and_logout(tmp_path: Path) -> None:
    """A 422 is shown and not retried, erasure and logout work."""
    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        me.consent()
        me.study(1, 2)

        world.sync_failures = [422]
        rejected = me.mgr.sync_now()
        error = rejected["error"]
        assert not rejected["ok"] and (error["code"], error["status"]) == ("E_SCHEMA", 422)
        assert (error["path"], error["line"]) == ("events/x", 12)
        assert len(world.sync_bodies) == 1 and me.clock.sleeps == []  # no retry
        assert world.files == {} and me.mgr.sync_status()["unsent_lines"] == 2
        assert me.mgr.sync_status()["last_error"]["code"] == "E_SCHEMA"

        assert me.mgr.sync_now()["sent_lines"] == 2
        assert me.mgr.sync_status()["last_error"] is None

        # Erasure while the relay is down stays open and is sent by the next sync (T11).
        world.down = True
        asked = me.mgr.request_erasure()
        assert not asked["ok"] and me.mgr.sync_status()["state"] == "K4"
        assert world.erasures == 0
        world.down = False
        assert me.mgr.sync_now()["erasure_sent"] and world.erasures == 1
        assert world.profile is not None and world.profile["sync"]["enabled"] is False
        assert me.mgr.sync_now()["erasure_sent"] is False and world.erasures == 1

        me.mgr.logout()
        status = me.mgr.sync_status()
        assert status["logged_in"] is False and status["github_id"] is None
        assert me.own_files()  # local learning records stay


def test_c6_expired_token_and_old_token_file_need_a_login_without_refresh(tmp_path: Path) -> None:
    """A token past its expires_at ends the login with no refresh request; records stay."""
    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        me.consent()
        me.study(1, 2)
        assert me.mgr.sync_now()["sent_lines"] == 2

        # The old token file holds a refresh token: it is read without a problem and dropped.
        auth = tmp_path / "sunreeview" / "sync-auth.json"
        stored = json.loads(auth.read_text())
        assert "refresh_token" not in stored  # a new login never writes one
        stored.update(refresh_token="ghr_old", refresh_expires_at=1.0e12)
        auth.write_text(json.dumps(stored))
        me.study(3)
        assert me.mgr.sync_now()["sent_lines"] == 1

        # Eight hours later the token (it has an expires_at) is expired: log in again.
        me.study(4)
        me.clock.advance(8 * 3600 + 1)
        denied = me.mgr.sync_now()
        assert not denied["ok"] and denied["relogin_required"]
        assert world.refreshes == 0
        status = me.mgr.sync_status()
        assert status["relogin_required"] and not status["logged_in"]
        assert "refresh_token" not in json.loads(auth.read_text())
        assert me.own_files()  # the local lines are still there

        me.login()
        assert me.mgr.sync_status()["relogin_required"] is False
        assert me.mgr.sync_now()["sent_lines"] == 1
        assert world.refreshes == 0


def test_c6_device_fork_with_the_real_study_backend_open(tmp_path: Path) -> None:
    """A device fork with the real study backend open moves the lines and rebinds it."""
    from _local_helpers import TZ, Clock, answer_all, write_v11_apkg
    from _sync_client_helpers import make_rev

    from sunreeview.app import adopt
    from sunreeview.app.local_backend import LocalBackend

    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        adopt.adopt_local(tmp_path, GITHUB_ID)  # the study code opens the id folder
        clock = Clock()
        backend = LocalBackend(tmp_path, now=clock, tz_offset_minutes=TZ)
        try:
            backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
            me.mgr.local_binder = backend
            me.consent()
            assert backend.device_id == DEV_A
            for _ in range(3):
                clock.advance(30)
                answer_all(backend, [3])
            assert me.mgr.sync_now()["ok"]
            [(path, shared)] = me.own_files().items()

            # A restored backup of this install took seq 3 for another answer and went on.
            def other(seq: int) -> bytes:
                model = ev.parse_line(shared.split(b"\n")[0], device_id=DEV_A)
                return ev.serialize_line(
                    make_rev(seq, model.ts + 100_000 + seq, 90 + seq), device_id=DEV_A
                )

            server_copy = b"\n".join(shared.split(b"\n")[:2]) + b"\n" + other(3) + other(4)
            world.files[path] = server_copy

            clock.advance(30)
            answer_all(backend, [3, 3])  # unsent lines on the old id
            result = me.mgr.sync_now()
            assert result["ok"] and result["forked"], result["error"]
            new_device = result["new_device_id"]
            assert new_device != DEV_A and backend.device_id == new_device
            assert me.own_files(DEV_A)[path] == server_copy

            # The reopened backend writes on the new id and the next sync is a plain tail.
            clock.advance(30)
            answer_all(backend, [3])
            assert me.mgr.sync_status()["unsent_lines"] == 1
            assert me.mgr.sync_now()["sent_lines"] == 1
            assert world.files[path] == server_copy
        finally:
            backend.close()


def test_c7_cache_after_a_sync_keeps_the_aliases_and_the_deck_cards(tmp_path: Path) -> None:
    """Lines of another device arrive: the cache is refreshed with the study code's inputs."""
    from _local_helpers import TZ, Clock, answer_all, write_v11_apkg
    from _sync_client_helpers import CARD, make_rev

    from sunreeview import ids
    from sunreeview.app import adopt
    from sunreeview.app.local_backend import LocalBackend
    from sunreeview.store import cache as ca

    def cache_view(path: Path) -> tuple[int, str | None, str | None]:
        """Deck-only card rows and the two hashes the cache keeps of its inputs."""
        conn = ca.connect(path)
        try:
            cards = conn.execute("SELECT count(*) FROM cards WHERE has_state = 0").fetchone()[0]
            return cards, ca.get_meta(conn, "aliases_sha"), ca.get_meta(conn, "deck_sha")
        finally:
            conn.close()

    world = World()
    with FakeServer(world) as server:
        me = Learner(tmp_path, server)
        me.login()
        adopt.adopt_local(tmp_path, GITHUB_ID)
        clock = Clock()
        backend = LocalBackend(tmp_path, now=clock, tz_offset_minutes=TZ)
        try:
            backend.import_file(write_v11_apkg(tmp_path / "in.apkg"))
            me.mgr.local_binder = backend
            me.consent()
            clock.advance(30)
            answer_all(backend, [3])
            # A card that moved to another note id (a teacher tool wrote aliases.json).
            moved = ids.Aliases(cards={CARD: "n5xk2r7tq3abcdef-t00000001"})
            backend.store.repo.write_aliases(moved)
            backend.rebuild_cache()
            before = cache_view(me.layout.cache_path)
            assert before[0] > 0 and before[1] is not None

            other = "d-bbbbbbbbbbbb"
            line = ev.serialize_line(make_rev(1, 1_797_471_500_000, 5), device_id=other)
            world.files[f"events/{other}/2026-12.jsonl"] = line
            result = me.mgr.sync_now()
            assert result["ok"] and result["received_files"] == 1
            assert result["cache_updated"] is True
            assert cache_view(me.layout.cache_path) == before
        finally:
            backend.close()
