"""Spec tests for ``profile.json`` (contract 5.3), consent (10.1) and the state machine (10.2).

Test names carry the contract's T numbers (section 17). Covered here: T24 (events after
sync is switched off), T25 (the epoch rule behind it) and T28 (events before consent), at
the profile level. The server and the transport are other modules.
"""

from __future__ import annotations

import hashlib
import json
import random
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


def test_consent_vocabulary_is_the_nine_items_of_5_3() -> None:
    assert pf.CONSENT_ITEMS == tuple(CONTRACT_PROFILE["consent"]["items"])
    assert len(pf.CONSENT_ITEMS) == 9 == len(set(pf.CONSENT_ITEMS))
    assert set(pf.CONSENT_ITEM_SOURCES) == set(pf.CONSENT_ITEMS)
    assert pf.CONSENT_ITEM_SOURCES["card_id"] == "rev.card, ovr.tgt"
    assert pf.CONSENT_ITEM_SOURCES["deck_version"] == "rev.cv"
    assert not set(pf.NOT_COLLECTED) & set(pf.CONSENT_ITEMS)
    assert "free_text" in pf.NOT_COLLECTED and "ip_address" in pf.NOT_COLLECTED


def test_contract_example_parses_and_serializes_to_the_same_object() -> None:
    profile = example()
    assert profile.github_id == 1234567 and profile.rev == 2
    assert profile.sync == pf.Sync(True, 1, AT2)
    assert profile.enrolled_decks == (pf.EnrolledDeck("m5xk2r7tq3ab", AT3),)
    assert profile.to_dict() == CONTRACT_PROFILE
    text = profile.dumps()
    assert json.loads(text) == CONTRACT_PROFILE
    assert text.endswith("\n") and "\r" not in text
    assert pf.Profile.loads(text) == profile
    assert pf.Profile.loads(text.encode()) == profile
    assert profile.dumps() == pf.Profile.loads(text).dumps()  # deterministic
    assert len(text.encode()) <= pf.PROFILE_MAX_BYTES


def test_profile_has_exactly_the_contract_keys_and_no_free_text() -> None:
    assert tuple(example().to_dict()) == pf._TOP_KEYS
    flat = json.dumps(example().to_dict())
    assert "device" not in flat.replace("device_id", "")  # no device list
    assert "settings" not in flat


@pytest.mark.parametrize(
    "change",
    [
        {"format_version": 2},
        {"format_version": True},
        {"github_id": 0},
        {"github_id": -1},
        {"github_id": "1234567"},
        {"github_id": True},
        {"github_id": 10**16},
        {"login_alias": ""},
        {"login_alias": "a" * 40},
        {"login_alias": "bad name"},
        {"login_alias": "<script>"},
        {"login_alias": "a_b"},
        {"created_at": "2026-12-17"},
        {"created_at": "2026-12-17T01:23:45+00:00"},
        {"created_at": "2026-12-17 01:23:45Z"},
        {"created_at": "2026-13-17T01:23:45Z"},
        {"created_at": "2026-12-17T25:23:45Z"},
        {"updated_at": "2026-02-30T00:00:00Z"},
        {"rev": 0},
        {"rev": 1.5},
        {"rev": True},
        {"rev": "2"},
        {"enrolled_decks": {}},
        {"enrolled_decks": [{"deck": "short", "at": AT3}]},
        {"enrolled_decks": [{"deck": "M5XK2R7TQ3AB", "at": AT3}]},
        {"enrolled_decks": [{"deck": "m5xk2r7tq3ab"}]},
        {"enrolled_decks": [{"deck": "m5xk2r7tq3ab", "at": AT3, "name": "x"}]},
        {"enrolled_decks": [{"deck": "m5xk2r7tq3ab", "at": AT3}] * 2},
        {"enrolled_decks": [{"deck": "m5xk2r7tq3ab", "at": "x"}]},
        {"unknown": 1},
        {"free_text": "hello"},
    ],
)
def test_profile_rejects_bad_values(change: dict[str, Any]) -> None:
    with pytest.raises(pf.ProfileError) as info:
        pf.Profile.from_dict(variant(**change))
    assert info.value.code in {"E_SCHEMA", "E_FORMAT"}


def test_profile_format_mismatch_is_e_format() -> None:
    with pytest.raises(pf.ProfileError) as info:
        pf.Profile.from_dict(variant(format_version=2))
    assert info.value.code == "E_FORMAT"


def test_profile_rejects_missing_keys() -> None:
    for key in pf._TOP_KEYS:
        data = variant()
        del data[key]
        with pytest.raises(pf.ProfileError):
            pf.Profile.from_dict(data)


@pytest.mark.parametrize(
    "path, value",
    [
        (("consent", "version"), "2026-12"),
        (("consent", "version"), "2026-12-A"),
        (("consent", "at"), "yesterday"),
        (("consent", "items"), "card_id"),
        (("consent", "items"), ["card_id", "card_id"]),
        (("consent", "items"), ["card_id", "ip_address"]),
        (("consent", "items"), ["card_id", 3]),
        (("consent", "extra"), 1),
        (("sync", "enabled"), 1),
        (("sync", "enabled"), "true"),
        (("sync", "epoch"), 0),
        (("sync", "epoch"), True),
        (("sync", "epoch"), "1"),
        (("sync", "at"), "now"),
        (("sync", "extra"), 1),
    ],
)
def test_profile_rejects_bad_nested_values(path: tuple[str, str], value: Any) -> None:
    data = variant()
    data[path[0]][path[1]] = value
    with pytest.raises(pf.ProfileError):
        pf.Profile.from_dict(data)


def test_profile_nested_missing_keys_fail() -> None:
    for section, keys in (("consent", pf._CONSENT_KEYS), ("sync", pf._SYNC_KEYS)):
        for key in keys:
            data = variant()
            del data[section][key]
            with pytest.raises(pf.ProfileError):
                pf.Profile.from_dict(data)
    data = variant()
    data["consent"] = None
    with pytest.raises(pf.ProfileError):
        pf.Profile.from_dict(data)


def test_unknown_keys_are_ignored_only_when_not_strict() -> None:
    data = variant(future_field=1)
    data["sync"]["future"] = 2
    with pytest.raises(pf.ProfileError):
        pf.Profile.from_dict(data)
    assert pf.Profile.from_dict(data, strict=False) == example()


def test_consent_items_in_any_order_are_normalised_to_vocabulary_order() -> None:
    data = variant()
    data["consent"]["items"] = list(reversed(pf.CONSENT_ITEMS))
    profile = pf.Profile.from_dict(data)
    assert profile.consent.items == pf.CONSENT_ITEMS
    assert profile.to_dict() == CONTRACT_PROFILE


def test_at_most_64_enrolled_decks() -> None:
    decks = [{"deck": f"{'a' * 11}{c}", "at": AT3} for c in "abcdefghijklmnopqrstuvwxyz234567"]
    decks += [{"deck": f"{'b' * 11}{c}", "at": AT3} for c in "abcdefghijklmnopqrstuvwxyz234567"]
    assert len(decks) == 64
    assert len(pf.Profile.from_dict(variant(enrolled_decks=decks)).enrolled_decks) == 64
    extra = [*decks, {"deck": "c" * 12, "at": AT3}]
    with pytest.raises(pf.ProfileError):
        pf.Profile.from_dict(variant(enrolled_decks=extra))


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


def test_dumps_refuses_a_profile_over_the_size_limit() -> None:
    with pytest.raises(pf.ProfileError) as info:
        example().dumps(max_bytes=100)
    assert info.value.code == "E_SIZE"


def test_dumps_validates_before_writing() -> None:
    bad = pf.Profile(
        github_id=1,
        login_alias="has space",
        created_at=AT1,
        consent=pf.Consent(MIN, AT1, pf.CONSENT_ITEMS),
        sync=pf.Sync(True, 1, AT1),
        enrolled_decks=(),
        rev=1,
        updated_at=AT1,
    )
    with pytest.raises(pf.ProfileError):
        bad.dumps()


# ---------------------------------------------------------------------------
# State machine (10.2)
# ---------------------------------------------------------------------------

CONTRACT_TRANSITIONS = {
    "T1": ("K0", "K1", True),
    "T2": ("K1", "K2", True),
    "T3": ("K2", "K1", True),
    "T4": ("K1", "K3", True),
    "T5": ("K3", "K1", True),
    "T6": ("K3", "K2", False),
    "T7": ("K1", "K4", True),
    "T8": ("K2", "K4", False),
    "T9": ("K4", "K5", True),
    "T10": ("K4", "K2", False),
    "T11": ("K4", "K4", False),
    "T12": ("K5", "K0", True),
}


def test_state_table_matches_the_contract() -> None:
    assert [s.value for s in pf.ShareState] == ["K0", "K1", "K2", "K3", "K4", "K5"]
    assert len(pf.TRANSITIONS) == 12
    assert sum(t.normal for t in pf.TRANSITIONS) == 8
    assert sum(not t.normal for t in pf.TRANSITIONS) == 4
    got = {t.id: (t.src.value, t.dst.value, t.normal) for t in pf.TRANSITIONS}
    assert got == CONTRACT_TRANSITIONS
    assert len({(t.src, t.event) for t in pf.TRANSITIONS}) == 12  # deterministic machine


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


def test_failure_paths_of_10_2() -> None:
    p = fresh()
    # K3 -T6-> K2: re-consent refused
    declined = pf.turn_sync_off(p, AT2, min_consent=NEW_MIN)
    assert pf.derive_state(declined, min_consent=NEW_MIN) is pf.ShareState.K2
    assert declined.sync == pf.Sync(False, 1, AT2) and declined.consent == p.consent
    # K2 -T8-> K4 : no further write is needed, sync is already off
    assert pf.request_erasure(declined, AT3, min_consent=NEW_MIN) is declined
    # K4 -T10-> K2 : the request is withdrawn
    assert pf.withdraw_erasure(declined, AT3) is declined
    asked = pf.request_erasure(p, AT3, min_consent=MIN)
    withdrawn = pf.withdraw_erasure(asked, AT4)
    assert pf.derive_state(withdrawn, min_consent=MIN) is pf.ShareState.K2
    # K4 -T11-> K4 : a retry changes nothing in the profile
    assert pf.derive_state(asked, min_consent=MIN, erasure_requested=True) is pf.ShareState.K4
    # withdraw also switches sync off if the app had not done so yet
    assert not pf.withdraw_erasure(p, AT2).sync.enabled


def test_each_function_refuses_the_wrong_state() -> None:
    p = fresh()
    off = pf.turn_sync_off(p, AT2, min_consent=MIN)
    with pytest.raises(pf.TransitionError):
        pf.turn_sync_off(off, AT3, min_consent=MIN)  # already off
    with pytest.raises(pf.TransitionError):
        pf.turn_sync_on(p, AT3, min_consent=MIN)  # already on
    with pytest.raises(pf.TransitionError):
        pf.reconsent(p, AT3, min_consent=MIN, version=MIN)  # no renewal pending
    with pytest.raises(pf.TransitionError):
        pf.reconsent(off, AT3, min_consent=NEW_MIN, version=NEW_MIN)  # sync off is K2
    with pytest.raises(pf.TransitionError):
        pf.request_erasure(p, AT3, min_consent=NEW_MIN)  # K3 is not in the table for T7/T8


def test_switching_on_with_an_outdated_consent_needs_a_new_consent() -> None:
    off = pf.turn_sync_off(fresh(), AT2, min_consent=MIN)
    with pytest.raises(pf.TransitionError):
        pf.turn_sync_on(off, AT3, min_consent=NEW_MIN)
    new = pf.Consent(NEW_MIN, AT3, pf.CONSENT_ITEMS)
    on = pf.turn_sync_on(off, AT3, min_consent=NEW_MIN, new_consent=new)
    assert on.consent == new and on.sync == pf.Sync(True, 2, AT3)
    stale = pf.Consent(MIN, AT3, pf.CONSENT_ITEMS)
    with pytest.raises(pf.ProfileError) as info:
        pf.turn_sync_on(off, AT3, min_consent=NEW_MIN, new_consent=stale)
    assert info.value.code == "E_CONSENT"


def test_a_consent_must_list_every_item_and_a_current_version() -> None:
    for items in (pf.CONSENT_ITEMS[:-1], [*pf.CONSENT_ITEMS, "ip_address"], []):
        with pytest.raises(pf.ProfileError) as info:
            pf.grant_consent(1, "a", AT1, version=MIN, items=items)
        assert info.value.code == "E_CONSENT"
    with pytest.raises(pf.ProfileError) as info:
        pf.grant_consent(1, "a", AT1, version=MIN, min_consent=NEW_MIN)
    assert info.value.code == "E_CONSENT"
    with pytest.raises(pf.ProfileError):
        pf.grant_consent(1, "bad name", AT1, version=MIN)
    with pytest.raises(pf.ProfileError):
        pf.grant_consent(0, "a", AT1, version=MIN)
    with pytest.raises(pf.ProfileError):
        pf.grant_consent(1, "a", "today", version=MIN)
    with pytest.raises(pf.ProfileError):
        pf.grant_consent(1, "a", AT1, version="v1")
    shuffled = list(pf.CONSENT_ITEMS)
    random.Random(7).shuffle(shuffled)
    assert pf.grant_consent(1, "a", AT1, version=MIN, items=shuffled).consent.items == (
        pf.CONSENT_ITEMS
    )


def test_derive_state_priorities() -> None:
    p = fresh()
    off = pf.turn_sync_off(p, AT2, min_consent=MIN)
    assert pf.derive_state(off, min_consent=NEW_MIN) is pf.ShareState.K2  # off wins over outdated
    assert pf.derive_state(p, min_consent=NEW_MIN) is pf.ShareState.K3
    assert pf.derive_state(p, min_consent=MIN, roster_status="active") is pf.ShareState.K1
    assert pf.derive_state(p, min_consent=MIN, roster_status="paused") is pf.ShareState.K1
    assert pf.derive_state(p, min_consent=MIN, erasure_requested=True) is pf.ShareState.K4
    assert (
        pf.derive_state(p, min_consent=MIN, erasure_requested=True, roster_status="erased")
        is pf.ShareState.K5
    )
    with pytest.raises(pf.ProfileError):
        pf.derive_state(p, min_consent="bad")


def test_enroll_deck_and_login_alias_change_bump_rev() -> None:
    p = fresh()
    q = pf.enroll_deck(p, "m5xk2r7tq3ab", AT3)
    assert q.rev == 2 and q.updated_at == AT3
    assert q.enrolled_decks == (pf.EnrolledDeck("m5xk2r7tq3ab", AT3),)
    assert pf.enroll_deck(q, "m5xk2r7tq3ab", AT4) is q  # already enrolled: no write
    renamed = pf.change_login_alias(q, "new-name", AT4)
    assert renamed.login_alias == "new-name" and renamed.rev == 3
    assert pf.change_login_alias(renamed, "new-name", AT4) is renamed
    with pytest.raises(pf.ProfileError):
        pf.change_login_alias(q, "bad name", AT4)
    with pytest.raises(pf.ProfileError):
        pf.enroll_deck(q, "short", AT4)


def test_contract_example_is_reproduced_by_the_transitions() -> None:
    first = pf.grant_consent(1234567, "octocat", AT2, version=MIN)
    # The contract example creates the file 25 s before the consent.
    first = replace(first, created_at=AT1)
    assert pf.enroll_deck(first, "m5xk2r7tq3ab", AT3) == example()


# ---------------------------------------------------------------------------
# Write rule (5.3, V11)
# ---------------------------------------------------------------------------


def code_of(call: Any) -> str:
    with pytest.raises(pf.ProfileError) as info:
        call()
    return str(info.value.code)


def test_first_write_checks_folder_and_epoch() -> None:
    p = fresh()
    pf.check_write(None, p, folder_id=1234567)
    pf.check_write(None, p, folder_id="1234567")
    assert code_of(lambda: pf.check_write(None, p, folder_id=7654321)) == "E_SCHEMA"
    assert code_of(lambda: pf.check_write(None, p, folder_id="../1")) == "E_SCHEMA"
    late = pf.turn_sync_on(
        pf.turn_sync_off(p, AT2, min_consent=MIN), AT3, min_consent=MIN
    )  # epoch 2
    assert code_of(lambda: pf.check_write(None, late, folder_id=1234567)) == "E_SCHEMA"


def test_rev_must_be_greater_than_the_stored_rev() -> None:
    stored = pf.enroll_deck(fresh(), "m5xk2r7tq3ab", AT3)  # rev 2
    pf.check_write(stored, pf.change_login_alias(stored, "x", AT4), folder_id=1234567)  # rev 3
    for rev in (1, 2):
        assert (
            code_of(lambda r=rev: pf.check_write(stored, replace(stored, rev=r), folder_id=1234567))
            == "E_STALE"
        )
    assert code_of(lambda: pf.check_write(stored, stored, folder_id=1234567)) == "E_STALE"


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


def test_epoch_has_no_upper_step_limit() -> None:
    """The option with a cap (stored + 32) was not adopted: a large step is accepted."""
    p = fresh()
    far = replace(p, rev=2, sync=pf.Sync(True, 10_000, AT2))
    pf.check_write(p, far, folder_id=1234567)
    off = pf.turn_sync_off(p, AT2, min_consent=MIN)
    far_on = replace(off, rev=3, sync=pf.Sync(True, 2**53 - 1, AT3))
    pf.check_write(off, far_on, folder_id=1234567)


def test_epoch_first_submission_is_still_epoch_1() -> None:
    """CI-42 keeps the first submission at epoch 1; epoch 2 is refused."""
    p = fresh()
    assert p.sync.epoch == 1
    pf.check_write(None, p, folder_id=1234567)
    two = replace(p, sync=pf.Sync(True, 2, AT2))
    assert code_of(lambda: pf.check_write(None, two, folder_id=1234567)) == "E_SCHEMA"


def test_epoch_rule_errors_name_the_field() -> None:
    p = fresh()
    off = pf.turn_sync_off(p, AT2, min_consent=MIN)
    cheat = replace(off, rev=9, sync=pf.Sync(True, 1, AT3))
    with pytest.raises(pf.ProfileError) as info:
        pf.check_write(off, cheat, folder_id=1234567)
    assert info.value.field == "sync.epoch"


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


def test_pick_winner_is_symmetric_and_transitive_on_random_profiles() -> None:
    rng = random.Random(20261217)
    base = fresh()
    pool = [
        replace(
            base,
            rev=rng.randint(1, 4),
            updated_at=f"2026-12-{rng.randint(10, 12)}T00:00:00Z",
            login_alias=rng.choice(["a", "b", "c", "d"]),
        ).to_bytes()
        for _ in range(60)
    ]
    for a, b in zip(pool, reversed(pool), strict=True):
        assert pf.pick_winner(a, b) == pf.pick_winner(b, a)
    winner = pool[0]
    for raw in pool[1:]:
        winner = pf.pick_winner(winner, raw)
    shuffled = pool[:]
    rng.shuffle(shuffled)
    other = shuffled[0]
    for raw in shuffled[1:]:
        other = pf.pick_winner(other, raw)
    assert winner == other  # the order of arrival does not matter


# ---------------------------------------------------------------------------
# Random walks keep the invariants
# ---------------------------------------------------------------------------


def test_random_transition_walk_keeps_invariants() -> None:
    rng = random.Random(1234)
    min_c = MIN
    profile: pf.Profile | None = None
    clock = 0

    def tick() -> str:
        nonlocal clock
        clock += 1
        return f"2026-12-17T{clock // 3600:02d}:{clock // 60 % 60:02d}:{clock % 60:02d}Z"

    erasing = False
    for _ in range(600):
        stored = profile
        state = pf.derive_state(profile, min_consent=min_c, erasure_requested=erasing)
        action = rng.choice(["off", "on", "bump", "alias", "erase", "withdraw", "raise", "grant"])
        if erasing and action not in ("withdraw", "raise"):
            continue
        try:
            if action == "grant" and profile is None:
                profile = pf.grant_consent(42, "walker", tick(), version=min_c)
            elif profile is None:
                continue
            elif action == "off":
                profile = pf.turn_sync_off(profile, tick(), min_consent=min_c)
            elif action == "on":
                new = pf.Consent(min_c, tick(), pf.CONSENT_ITEMS)
                profile = pf.turn_sync_on(profile, tick(), min_consent=min_c, new_consent=new)
            elif action == "bump":
                profile = pf.enroll_deck(profile, "".join(rng.choices("abcdefgh", k=12)), tick())
            elif action == "alias":
                profile = pf.change_login_alias(profile, rng.choice(["x", "y", "z"]), tick())
            elif action == "erase":
                profile = pf.request_erasure(profile, tick(), min_consent=min_c)
                erasing = True
            elif action == "withdraw":
                profile = pf.withdraw_erasure(profile, tick())
                erasing = False
            elif action == "raise":
                min_c = max(min_c, f"2026-12-{rng.choice('abcdef')}")
        except (pf.TransitionError, pf.ProfileError):
            continue
        assert state in pf.ShareState
        if profile is None:
            continue
        # Every produced profile serializes and parses back unchanged.
        assert pf.Profile.loads(profile.dumps()) == profile
        if stored is not None and profile is not stored:
            pf.check_write(stored, profile, folder_id=42)
            assert profile.rev == stored.rev + 1
            if profile.sync.epoch != stored.sync.epoch:
                # The app functions still raise the epoch by exactly 1, on a switch on only.
                assert profile.sync.epoch == stored.sync.epoch + 1 and profile.sync.enabled
                assert not stored.sync.enabled
        if erasing:
            assert not profile.sync.enabled
