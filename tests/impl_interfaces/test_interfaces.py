"""Minimal checks of the shared interfaces: they import, they are frozen, the Protocols check."""

from __future__ import annotations

import pytest

from sunreeview import events, ids
from sunreeview.ioport import model as im
from sunreeview.sched import types as st
from sunreeview.web import backend as be

NOTE_ID = "a" * 16
TEMPLATE_ID = "0badf00d"


def test_card_state_after_round_trips_through_the_event_parser() -> None:
    state = st.CardState(
        ty=st.CardType.REVIEW,
        qu=st.Queue.REVIEW,
        due="2026-12-20",
        ivl=3,
        fac=2500,
        left=0,
        s=2.5,
        d=5.0,
        reps=4,
        lapses=1,
        lrt=1_800_000_000,
        odue=0,
    )
    after = state.to_after()
    assert set(after) <= set(events.AFTER_KEYS)
    assert set(events.AFTER_REQUIRED) <= set(after)
    assert "reps" not in after
    line = {
        "v": 1,
        "seq": 1,
        "ts": 1_800_000_000_000,
        "k": "rev",
        "card": ids.card_key(NOTE_ID, template_id=TEMPLATE_ID),
        "rating": 3,
        "rk": 1,
        "fq": "review",
        "did": "a" * 12,
        "ms": 1500,
        "ivl": 3,
        "lastivl": 1,
        "fac": 2500,
        "day": "2026-12-17",
        "off": 540,
        "sched": "sm2",
        "cv": "0" * 12,
        "after": after,
    }
    event = events.event_from_dict(line, device_id="d-" + "a" * 12)
    assert isinstance(event, events.Rev)
    assert event.after is not None
    back = st.CardState.from_after(after, reps=4, lapses=1)
    assert back == state


def test_import_limits_and_media_rules() -> None:
    limits = im.ImportLimits(max_notes=2)
    limits.check("notes", 2)
    with pytest.raises(im.LimitExceededError):
        limits.check("notes", 3)
    assert im.DEFAULT_LIMITS.max_depth > 0
    with pytest.raises(ValueError, match="exactly one"):
        im.ImportedMedia("a.png", None, None, 0, "0" * 40)
    note = im.ImportedNote("g", "nt", ("a", "b"), (), ("D",), "row 1")
    assert note.field_map(["Front", "Back"]) == {"Front": "a", "Back": "b"}
    with pytest.raises(im.CorruptPackageError):
        note.field_map(["Front"])


def test_backend_errors_carry_status_and_json() -> None:
    cases = [
        (be.BadRequestError, 400, "bad_request"),
        (be.NotFoundError, 404, "not_found"),
        (be.StaleCardError, 409, "stale_card"),
        (be.ImportFailedError, 422, "import_failed"),
        (be.BackendError, 500, "internal_error"),
    ]
    for cls, status, code in cases:
        err = cls("m")
        assert (err.status, err.code) == (status, code)
        assert err.to_dict() == {"error": code, "message": "m"}
    detail = be.ImportFailedError("m", detail={"code": "E_LIMIT"}).to_dict()
    assert detail["detail"] == {"code": "E_LIMIT"}
    assert set(im.IMPORT_ERROR_CODES) >= {"E_LIMIT"}
