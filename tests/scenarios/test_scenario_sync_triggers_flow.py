"""Scenarios T1 to T3 of the sync moments (2026-12-17 decision, contract 9.3).

The real ``SyncManager`` and ``SyncTriggers`` talk to the PR flow of the fake GitHub on
127.0.0.1. T1: no login or consent means no request. T2: one sync at open, one at close, and a
failed or slow final sync never keeps the app from closing. T3: the first login sends the lines
made so far, or only the new ones when the learner picks "from now".
"""

from __future__ import annotations

import threading
import time

import pytest
from _fake_github import start_fake_github
from _sync_triggers_helpers import OP, REPO, App

from sunreeview.app.sync_triggers import Schedule, SyncTriggers

ADA, BOB = 31337, 4242


@pytest.fixture
def gh():
    base, state, stop = start_fake_github(with_keys=False)
    state.add_user(OP, "op")
    state.create_repo(OP, "records", {"README.md": "records\n"})
    App.state_base = base
    try:
        yield base, state
    finally:
        stop()


def _join(app: App) -> None:
    for thread in list(app.triggers._threads):
        thread.join(10)
        assert not thread.is_alive()


def test_t1_no_login_or_consent_means_no_request(gh, tmp_path):
    base, state = gh
    app = App(tmp_path, base, state, ADA, "ada")
    app.study(2)
    assert not app.triggers.on_open() and not app.triggers.on_close()
    assert state.requests == [] and app.triggers.runs == []

    app.login()  # logged in but never consented: the app still sends nothing
    sent_before = len(state.requests)
    app2 = SyncTriggersFresh(app)
    assert not app2.on_open() and not app2.on_close()
    assert len(state.requests) == sent_before and state.pulls(REPO) == []


def SyncTriggersFresh(app: App) -> SyncTriggers:  # noqa: N802 - a second app start, same data
    return SyncTriggers(app.mgr, Schedule(app.data / "sunreeview" / "s2.json"))


def test_t2_open_syncs_once_close_sends_last_and_failure_does_not_block(gh, tmp_path):
    base, state = gh
    app = App(tmp_path, base, state, ADA, "ada")
    app.study(2)
    app.login()
    app.consent()

    assert app.triggers.on_open()
    _join(app)
    assert app.triggers.runs == ["open"]
    assert len(state.pulls(REPO)) == 1 and app.lines_on_server("ada") == 2

    app.study(3)  # lines made while the app was open
    assert app.triggers.on_close()
    assert app.triggers.runs == ["open", "close"]
    assert app.lines_on_server("ada") == 5 and len(state.pulls(REPO)) == 1

    # The server is down at close: the lines stay on disk, the call returns and does not raise.
    app.study(1)
    state.fail["*"] = "500"
    assert app.triggers.on_close()
    state.fail.clear()
    assert app.lines_on_server("ada") == 5
    assert app.mgr.sync_status()["unsent_lines"] == 6  # none merged yet, all still local

    # A sync that hangs is abandoned at the time limit.
    class Hanging:
        def sync_status(self):
            return {"logged_in": True, "consented": True, "sync_enabled": True}

        def sync_now(self):
            threading.Event().wait(5)
            return {"ok": True}

    slow = SyncTriggers(Hanging(), Schedule(app.data / "sunreeview" / "s3.json"), close_timeout=0.2)
    started = time.monotonic()
    assert slow.on_close()
    assert time.monotonic() - started < 2


def test_t3_first_login_sends_history_or_only_from_now(gh, tmp_path):
    base, state = gh

    # Default: the lines made before the login go up, byte for byte, from the moved folder.
    ada = App(tmp_path, base, state, ADA, "ada")
    ada.study(4)
    local_dir = ada.data / "local" / "learners" / "1"
    original = b"".join(
        p.read_bytes() for p in sorted(local_dir.glob("records/events/d-*/*.jsonl"))
    )
    ada.login()
    ada.consent("all")
    moved = ada.mgr._layout(ADA)
    assert not local_dir.exists() and ada.binder.calls[:2] == ["detach", "attach"]
    after = b"".join(p.read_bytes() for p in sorted(moved.events_root.glob("d-*/*.jsonl")))
    assert after == original  # the move changed no byte
    assert ada.mgr.sync_now()["ok"]
    assert ada.lines_on_server("ada") == 4

    # "From now": the old lines are sealed and never sent; new lines go up on a new device.
    bob = App(tmp_path, base, state, BOB, "bob")
    bob.study(3)
    bob.login()
    bob.consent("from_now")
    old_device = "d-aaaaaaaaaaaa"
    assert old_device in bob.mgr.sync_status()["sealed_devices"]
    assert bob.binder.device not in (None, old_device)
    assert bob.mgr.sync_now()["ok"]
    assert bob.lines_on_server("bob") == 0
    bob.study(2)
    assert bob.mgr.sync_now()["ok"]
    assert bob.lines_on_server("bob") == 2
