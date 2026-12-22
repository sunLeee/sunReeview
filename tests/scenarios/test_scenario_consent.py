"""Scenario F: study before consent, share after consent, switch sync off and on again.

Contract 10.1 to 10.3, the write rule of 5.3 and the epoch rule of CI-42 (option B). Each test
is one learner's story on real files in ``tmp_path``. The clock is fixed by the helper.

Not covered, because the code has no function for it yet (see the lane notes): sealing the
unsent lines in ``sync-state.json`` (10.3 turn-off step 4), and the client check "the server
epoch is larger than mine" (10.3 turn-on step 4). The tests only claim what the code does.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from _consent_helpers import (
    AT1,
    AT2,
    AT3,
    AT4,
    CARD,
    CARD2,
    DECK,
    DEV_FIRST,
    GITHUB_ID,
    MIN_CONSENT,
    LearnerApp,
)

from sunreeview.store import profile as pf
from sunreeview.store import rebuild as rb


def error_code(call: object) -> str:
    with pytest.raises(pf.ProfileError) as info:
        call()  # type: ignore[operator]  # call is a callable passed as object
    return info.value.code


def server_copy(app: LearnerApp, lines: int) -> dict[str, tuple[int, str]]:
    """What the server confirmed: the first ``lines`` lines of each own file (size, sha256)."""
    out: dict[str, tuple[int, str]] = {}
    for path in sorted(app.layout.events_dir(app.device).glob("*.jsonl")):
        head = b"".join(path.read_bytes().splitlines(keepends=True)[:lines])
        out[path.name] = (len(head), hashlib.sha256(head).hexdigest())
    return out


def test_before_consent_the_learner_studies_but_nothing_is_shared(tmp_path: Path) -> None:
    app = LearnerApp(tmp_path)

    # Study three answers without ever giving consent.
    app.study(CARD)
    app.study(CARD)
    app.study(CARD2)

    # The local cache shows the study state.
    assert app.card_reps() == {CARD: 2, CARD2: 1}
    # The event file exists on disk, but there is no profile.json (10.1 item 5).
    assert list((app.layout.events_dir(DEV_FIRST)).glob("*.jsonl"))
    assert not app.profile_path.exists()
    # The state is K0 and the server gate says no consent; the send plan is empty.
    assert app.state() is pf.ShareState.K0
    assert (
        error_code(lambda: pf.check_accepts_events(app.read_profile(), MIN_CONSENT)) == "E_CONSENT"
    )
    assert app.send_plan() == []


def test_consent_writes_the_contract_profile_and_old_lines_become_upload_targets(
    tmp_path: Path,
) -> None:
    app = LearnerApp(tmp_path)
    app.study(CARD)
    app.study(CARD2)
    assert app.send_plan() == []

    # Consent: profile.json is written in the contract form (5.3).
    app.save_profile(pf.grant_consent(GITHUB_ID, "octocat", AT1, version=MIN_CONSENT))
    on_disk = json.loads(app.profile_path.read_text(encoding="utf-8"))
    assert list(on_disk) == [
        "format_version", "github_id", "login_alias", "created_at",
        "consent", "sync", "enrolled_decks", "rev", "updated_at",
    ]  # fmt: skip
    assert on_disk["consent"]["items"] == list(pf.CONSENT_ITEMS)
    assert on_disk["sync"] == {"enabled": True, "epoch": 1, "at": AT1}
    assert (on_disk["rev"], on_disk["enrolled_decks"]) == (1, [])
    assert app.profile_path.read_text(encoding="utf-8").endswith("}\n")

    # The state is K1 and the lines written before consent are now upload targets.
    assert app.state() is pf.ShareState.K1
    [target] = app.send_plan()
    assert target.endswith(f":0:{app.own_file_size()}")

    # Enrolling a deck raises rev; an old or equal rev is refused as stale.
    first = app.profile
    app.save_profile(pf.enroll_deck(first, DECK, AT2))
    assert app.profile.rev == 2
    assert error_code(lambda: app.save_profile(first)) == "E_STALE"
    assert error_code(lambda: app.save_profile(app.profile)) == "E_STALE"  # same rev again


def consented_learner_with_two_lines(
    tmp_path: Path,
) -> tuple[LearnerApp, dict[str, tuple[int, str]]]:
    """A consented learner whose server copy holds only the first of two answers."""
    app = LearnerApp(tmp_path)
    app.save_profile(pf.grant_consent(GITHUB_ID, "octocat", AT1, version=MIN_CONSENT))
    app.study(CARD)
    app.study(CARD)
    confirmed = server_copy(app, lines=1)
    assert len(app.send_plan(confirmed)) == 1  # the second line is still unsent
    return app, confirmed


def test_sync_off_keeps_studying_locally_but_plans_no_upload(tmp_path: Path) -> None:
    app, confirmed = consented_learner_with_two_lines(tmp_path)

    # Switch sync off: same epoch, and the server gate now says sync is off.
    app.save_profile(pf.turn_sync_off(app.profile, AT2, min_consent=MIN_CONSENT))
    assert app.state() is pf.ShareState.K2
    assert app.profile.sync == pf.Sync(False, 1, AT2)
    gate = error_code(lambda: pf.check_accepts_events(app.profile, MIN_CONSENT))
    assert gate == "E_SYNC_OFF"

    # Study while off: the cache counts the answers, but nothing is planned for upload,
    # not even the line that was unsent when sync was switched off.
    app.study(CARD2)
    app.study(CARD2)
    assert app.card_reps() == {CARD: 2, CARD2: 2}
    assert app.send_plan(confirmed) == []


def test_sync_on_again_raises_the_epoch_and_starts_a_new_device(tmp_path: Path) -> None:
    app, confirmed = consented_learner_with_two_lines(tmp_path)
    app.save_profile(pf.turn_sync_off(app.profile, AT2, min_consent=MIN_CONSENT))
    app.study(CARD2)
    old_file = next(app.layout.events_dir(DEV_FIRST).glob("*.jsonl"))
    old_bytes = old_file.read_bytes()

    # Switching on without a larger epoch is refused and leaves profile.json as it was.
    off = app.profile
    same_epoch = {**pf.turn_sync_on(off, AT3, min_consent=MIN_CONSENT).to_dict()}
    same_epoch["sync"] = {"enabled": True, "epoch": off.sync.epoch, "at": AT3}
    before = app.profile_path.read_bytes()
    assert error_code(lambda: app.save_profile(pf.Profile.from_dict(same_epoch))) == "E_SCHEMA"
    assert app.profile_path.read_bytes() == before

    # The proper switch on: the epoch grows by one, and a new device id starts.
    app.save_profile(pf.turn_sync_on(off, AT3, min_consent=MIN_CONSENT))
    assert app.profile.sync == pf.Sync(True, 2, AT3)
    # The server has never seen this learner: a first submission at epoch 2 is accepted.
    pf.check_write(None, app.profile, folder_id=GITHUB_ID)
    app.start_new_device(b"seconddv")
    app.study(CARD)

    # Only the new device's line is a target; the old files stay as local history.
    [target] = app.send_plan()
    assert target.endswith(f":0:{app.own_file_size()}")
    assert app.device != DEV_FIRST and old_file.read_bytes() == old_bytes
    # The cache folds the old lines too, and a full rebuild gives the same digest.
    assert app.card_reps() == {CARD: 3, CARD2: 1}
    digest = rb.rebuild_digest(app.layout.events_root)
    rb.update_cache(app.conn, app.layout.events_root, full=True)
    assert digest == rb.rebuild_digest(app.layout.events_root)
    assert app.card_reps() == {CARD: 3, CARD2: 1}


def test_server_with_a_larger_epoch_wins_and_this_device_starts_over(tmp_path: Path) -> None:
    app = LearnerApp(tmp_path)
    mine = pf.grant_consent(GITHUB_ID, "octocat", AT1, version=MIN_CONSENT)
    app.save_profile(mine)
    app.study(CARD)
    app.study(CARD2)

    # Another device switched sync off and on twice: the server reports epoch 3 at rev 5.
    theirs = mine
    for at in (AT2, AT3, AT4, "2026-12-20T09:00:00Z"):
        step = pf.turn_sync_off if theirs.sync.enabled else pf.turn_sync_on
        theirs = step(theirs, at, min_consent=MIN_CONSENT)
    assert (theirs.rev, theirs.sync.epoch, theirs.sync.enabled) == (5, 3, True)

    # This device adopts the server profile because its rev is larger.
    assert app.follow_server_profile(theirs.to_bytes()) is True
    assert app.read_profile() == theirs

    # A stale write based on the old local profile is refused.
    stale = pf.enroll_deck(mine, DECK, AT4)
    assert error_code(lambda: app.save_profile(stale)) == "E_STALE"

    # The larger epoch means: the unsent lines are given up and a new device id starts.
    app.start_new_device(b"afterepo")
    app.study(CARD)
    [target] = app.send_plan()
    assert target.endswith(f":0:{app.own_file_size()}") and app.device != DEV_FIRST
    assert app.card_reps() == {CARD: 2, CARD2: 1}
    # An epoch that shrinks is never accepted, even with a newer rev.
    shrunk = pf.Profile.from_dict(
        {**theirs.to_dict(), "rev": 6, "sync": {"enabled": True, "epoch": 2, "at": AT4}}
    )
    assert error_code(lambda: app.save_profile(shrunk)) == "E_SCHEMA"
