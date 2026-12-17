"""Spec tests for ``profile.json`` (contract 5.3), consent (10.1) and the state machine (10.2).

Test names carry the contract's T numbers (section 17). Covered here: T24 (events after
sync is switched off), T25 (the epoch rule behind it) and T28 (events before consent), at
the profile level. The server and the transport are other modules.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Any

import pytest

from sunreeview.store import profile as pf

AT1 = "2026-12-17T01:23:45Z"
AT2 = "2026-12-17T01:24:10Z"
AT3 = "2026-12-17T01:30:00Z"
AT4 = "2026-12-18T08:00:00Z"
MIN = "2026-12-a"
NEW_MIN = "2027-01-a"

CONTRACT_PROFILE: dict[str, Any] = {
    "format_version": 1,
    "github_id": 1234567,
    "login_alias": "octocat",
    "created_at": "2026-12-17T01:23:45Z",
    "consent": {
        "version": "2026-12-a",
        "at": "2026-12-17T01:24:10Z",
        "items": [
            "card_id",
            "rating",
            "timestamp",
            "duration",
            "sched_state",
            "device_id",
            "utc_offset",
            "app_version",
            "deck_version",
        ],
    },
    "sync": {"enabled": True, "epoch": 1, "at": "2026-12-17T01:24:10Z"},
    "enrolled_decks": [{"deck": "m5xk2r7tq3ab", "at": "2026-12-17T01:30:00Z"}],
    "rev": 2,
    "updated_at": "2026-12-17T01:30:00Z",
}


def example() -> pf.Profile:
    return pf.Profile.from_dict(CONTRACT_PROFILE)


def variant(**path_changes: Any) -> dict[str, Any]:
    """Copy the contract example and set top-level keys."""
    data = json.loads(json.dumps(CONTRACT_PROFILE))
    data.update(path_changes)
    return data


def fresh(at: str = AT1) -> pf.Profile:
    return pf.grant_consent(1234567, "octocat", at, version=MIN)


# ---------------------------------------------------------------------------
# Format (5.3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"format_version": 2},
        {"login_alias": "<script>"},
        {"enrolled_decks": [{"deck": "m5xk2r7tq3ab", "at": AT3}] * 2},
    ],
)
def test_profile_rejects_bad_values(change: dict[str, Any]) -> None:
    with pytest.raises(pf.ProfileError) as info:
        pf.Profile.from_dict(variant(**change))
    assert info.value.code in {"E_SCHEMA", "E_FORMAT"}


def test_loads_rejects_duplicate_keys_nan_bom_bad_utf8_and_oversize() -> None:
    text = example().dumps()
    with pytest.raises(pf.ProfileError):
        pf.Profile.loads(text.replace('"rev": 2', '"rev": 2, "rev": 3'))
    with pytest.raises(pf.ProfileError):
        pf.Profile.loads(text.replace('"rev": 2', '"rev": NaN'))
    with pytest.raises(pf.ProfileError):
        pf.Profile.loads(b"\xef\xbb\xbf" + text.encode())
    with pytest.raises(pf.ProfileError):
        pf.Profile.loads(b"\xff\xfe")
    with pytest.raises(pf.ProfileError):
        pf.Profile.loads("[1]")
    with pytest.raises(pf.ProfileError):
        pf.Profile.loads("{")
    padded = text + " " * pf.PROFILE_MAX_BYTES
    with pytest.raises(pf.ProfileError) as info:
        pf.Profile.loads(padded)
    assert info.value.code == "E_SIZE"
    assert pf.Profile.loads(padded, max_bytes=len(padded)) == example()


# ---------------------------------------------------------------------------
# State machine (10.2)
# ---------------------------------------------------------------------------


def test_every_listed_transition_works_and_every_other_event_is_refused() -> None:
    events = {t.event for t in pf.TRANSITIONS}
    allowed = {(t.src, t.event): t.dst for t in pf.TRANSITIONS}
    for state in pf.ShareState:
        for event in events | {"made_up"}:
            if (state, event) in allowed:
                assert pf.next_state(state, event) is allowed[(state, event)]
            else:
                with pytest.raises(pf.TransitionError):
                    pf.next_state(state, event)


def test_normal_path_of_10_2() -> None:
    min_c = MIN
    # K0 -T1-> K1
    assert pf.derive_state(None, min_consent=min_c) is pf.ShareState.K0
    p = fresh()
    assert pf.derive_state(p, min_consent=min_c) is pf.ShareState.K1
    assert (p.rev, p.sync, p.enrolled_decks) == (1, pf.Sync(True, 1, AT1), ())
    assert p.consent.items == pf.CONSENT_ITEMS
    # K1 -T2-> K2
    off = pf.turn_sync_off(p, AT2, min_consent=min_c)
    assert pf.derive_state(off, min_consent=min_c) is pf.ShareState.K2
    assert (off.rev, off.sync) == (2, pf.Sync(False, 1, AT2))
    # K2 -T3-> K1: the epoch grows
    on = pf.turn_sync_on(off, AT3, min_consent=min_c)
    assert pf.derive_state(on, min_consent=min_c) is pf.ShareState.K1
    assert (on.rev, on.sync) == (3, pf.Sync(True, 2, AT3))
    # K1 -T4-> K3: the operator raises min_consent
    assert pf.derive_state(on, min_consent=NEW_MIN) is pf.ShareState.K3
    # K3 -T5-> K1
    again = pf.reconsent(on, AT4, min_consent=NEW_MIN, version=NEW_MIN)
    assert pf.derive_state(again, min_consent=NEW_MIN) is pf.ShareState.K1
    assert again.consent == pf.Consent(NEW_MIN, AT4, pf.CONSENT_ITEMS)
    assert (again.rev, again.sync.epoch, again.sync.enabled) == (4, 2, True)
    # K1 -T7-> K4 -T9-> K5 -T12-> K0
    asked = pf.request_erasure(again, AT4, min_consent=NEW_MIN)
    assert pf.derive_state(asked, min_consent=NEW_MIN, erasure_requested=True) is pf.ShareState.K4
    assert not asked.sync.enabled and asked.rev == 5
    assert (
        pf.derive_state(None, min_consent=NEW_MIN, erasure_requested=True, roster_status="erased")
        is pf.ShareState.K5
    )
    rejoin = pf.grant_consent(1234567, "octocat", AT4, version=NEW_MIN)
    assert pf.derive_state(rejoin, min_consent=NEW_MIN) is pf.ShareState.K1
    assert (rejoin.rev, rejoin.sync.epoch) == (1, 1)  # a new profile starts over


# ---------------------------------------------------------------------------
# Write rule (5.3, V11)
# ---------------------------------------------------------------------------


def code_of(call: Any) -> str:
    with pytest.raises(pf.ProfileError) as info:
        call()
    return str(info.value.code)


def test_epoch_rules() -> None:
    """CI-42 option B: the epoch never shrinks; off to on must grow it; other growth is fine."""
    p = fresh()
    off = pf.turn_sync_off(p, AT2, min_consent=MIN)
    on = pf.turn_sync_on(off, AT3, min_consent=MIN)
    pf.check_write(p, off, folder_id=1234567)  # off: same epoch
    pf.check_write(off, on, folder_id=1234567)  # on again: epoch + 1
    # Off to on without the epoch growing.
    cheat = replace(on, sync=pf.Sync(True, 1, AT3))
    assert code_of(lambda: pf.check_write(off, cheat, folder_id=1234567)) == "E_SCHEMA"
    # Off to on with an epoch that shrinks.
    low = replace(on, sync=pf.Sync(True, 1, AT3))
    stored_high = replace(off, sync=pf.Sync(False, 5, AT2))
    assert code_of(lambda: pf.check_write(stored_high, low, folder_id=1234567)) == "E_SCHEMA"
    # The epoch grows by more than 1 on a switch on: accepted, the server cannot see the gap.
    jump = replace(on, sync=pf.Sync(True, 3, AT3))
    pf.check_write(off, jump, folder_id=1234567)
    # The epoch grows while sync stays off: accepted.
    odd = replace(off, rev=5, sync=pf.Sync(False, 2, AT3))
    pf.check_write(p, odd, folder_id=1234567)
    # Stored on/1, new off/2: a turn off and on and off that the server never saw. Accepted.
    off_two = replace(off, rev=6, sync=pf.Sync(False, 2, AT4))
    pf.check_write(p, off_two, folder_id=1234567)
    # Stored on/1, new on/3: two offline cycles. Accepted.
    pf.check_write(p, replace(on, sync=pf.Sync(True, 3, AT3)), folder_id=1234567)
    # The epoch shrinks, whatever the sync flags are.
    back = replace(off, rev=9, sync=pf.Sync(False, 1, AT4))
    assert code_of(lambda: pf.check_write(on, back, folder_id=1234567)) == "E_SCHEMA"
    back_on = replace(on, rev=9, sync=pf.Sync(True, 1, AT4))
    assert code_of(lambda: pf.check_write(on, back_on, folder_id=1234567)) == "E_SCHEMA"
    # Another learner's file.
    other = replace(on, github_id=99)
    assert code_of(lambda: pf.check_write(off, other, folder_id=99)) == "E_SCHEMA"
    # A turn off and on that the server never saw: stored on/1, new on/2.
    pf.check_write(p, on, folder_id=1234567)


# ---------------------------------------------------------------------------
# Server gate (V13, T24, T28)
# ---------------------------------------------------------------------------


def test_T28_events_before_consent_are_e_consent() -> None:
    assert code_of(lambda: pf.check_accepts_events(None, MIN)) == "E_CONSENT"


def test_T28_outdated_consent_is_e_consent_and_current_consent_passes() -> None:
    p = fresh()
    pf.check_accepts_events(p, MIN)
    pf.check_accepts_events(p, "2026-11-z")  # older minimum is fine
    assert code_of(lambda: pf.check_accepts_events(p, NEW_MIN)) == "E_CONSENT"
    partial = pf.Profile.from_dict(
        {**p.to_dict(), "consent": {**p.to_dict()["consent"], "items": ["card_id", "rating"]}}
    )
    assert code_of(lambda: pf.check_accepts_events(partial, MIN)) == "E_CONSENT"
    assert not pf.consent_covers_all_items(partial)
    assert pf.consent_is_current(p, MIN) and not pf.consent_is_current(p, NEW_MIN)


def test_T24_events_after_sync_is_switched_off_are_e_sync_off() -> None:
    p = fresh()
    off = pf.turn_sync_off(p, AT2, min_consent=MIN)
    assert code_of(lambda: pf.check_accepts_events(off, MIN)) == "E_SYNC_OFF"
    # Writing the profile itself stays allowed while sync is off (10.3 step 3).
    pf.check_write(p, off, folder_id=1234567)
    on = pf.turn_sync_on(off, AT3, min_consent=MIN)
    pf.check_accepts_events(on, MIN)


def test_T25_epoch_goes_up_exactly_once_per_off_on_cycle() -> None:
    p = fresh()
    seen = [p.sync.epoch]
    for i in range(4):
        at = f"2026-12-{18 + i}T00:00:00Z"
        p = pf.turn_sync_off(p, at, min_consent=MIN)
        seen.append(p.sync.epoch)
        p = pf.turn_sync_on(p, at, min_consent=MIN)
        seen.append(p.sync.epoch)
    assert seen == [1, 1, 2, 2, 3, 3, 4, 4, 5]
    # Another device compares its known epoch with the one it reads: it must seal and
    # start a new device id when the stored epoch is higher.
    local_epoch = 1
    assert p.sync.epoch > local_epoch


# ---------------------------------------------------------------------------
# Concurrent writers (5.3 rule 2)
# ---------------------------------------------------------------------------


def test_pick_winner_prefers_rev_then_updated_at_then_digest() -> None:
    base = fresh()
    low = replace(base, rev=2, updated_at=AT2)
    high = replace(base, rev=3, updated_at=AT1)
    assert pf.pick_winner(low.to_bytes(), high.to_bytes()) == high.to_bytes()
    assert pf.pick_winner(high.to_bytes(), low.to_bytes()) == high.to_bytes()
    early = replace(base, rev=3, updated_at=AT1)
    late = replace(base, rev=3, updated_at=AT2)
    assert pf.pick_winner(early.to_bytes(), late.to_bytes()) == late.to_bytes()
    assert pf.pick_winner(late.to_bytes(), early.to_bytes()) == late.to_bytes()
    a = replace(base, rev=3, updated_at=AT2, login_alias="aaa")
    b = replace(base, rev=3, updated_at=AT2, login_alias="bbb")
    want = max((a.to_bytes(), b.to_bytes()), key=lambda raw: hashlib.sha256(raw).digest())
    assert pf.pick_winner(a.to_bytes(), b.to_bytes()) == want
    assert pf.pick_winner(b.to_bytes(), a.to_bytes()) == want
    assert pf.pick_winner(a.to_bytes(), a.to_bytes()) == a.to_bytes()
    with pytest.raises(pf.ProfileError):
        pf.pick_winner(a.to_bytes(), b"not json")
