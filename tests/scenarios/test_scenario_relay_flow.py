"""Scenarios R1 and R2: a learner's lines reach ``main`` of the records repository.

R1: lines go to ``learner/<id>``; an active learner is merged into ``main`` (``--no-ff``) at the
flush and the lines can be read back; the same request sent twice is applied once.
R2: a learner who is not on the roster stays on the branch (202 pending); ``main`` does not
move until the operator adds the learner, then the next flush merges.
"""

from __future__ import annotations

import hashlib

from _relay_helpers import (
    DEV,
    MONTH_FILE,
    file_entry,
    git,
    lines,
    make_relay,
    profile_dict,
)

LEARNER = 1001
REL = f"events/{DEV}/{MONTH_FILE}"
FULL = f"learners/{LEARNER}/{REL}"


def test_r1_active_learner_is_merged_and_resend_is_idempotent(tmp_path):
    relay = make_relay(tmp_path, **{str(LEARNER): "active"})
    first = lines(1, 3)
    entry = file_entry(b"", first)

    res = relay.post(LEARNER, [entry], profile_dict(LEARNER))
    assert res.status_code == 200, res.text
    assert res.json()["accepted"] == {REL: {"size": len(first)}}
    assert res.json()["merged"] == "queued"
    branch_tip = relay.branch_tip(LEARNER)
    assert branch_tip
    assert relay.origin_file(FULL) is None  # not on main yet

    flush = relay.service.flush()
    assert flush.ok and flush.merged == [LEARNER], flush
    assert relay.origin_file(FULL) == first
    assert relay.origin_file(f"learners/{LEARNER}/profile.json") is not None
    merges = git(relay.bare, "log", "--merges", "--format=%s", "main").splitlines()
    assert merges == [f"Merge learner/{LEARNER}"]
    assert git(relay.bare, "rev-parse", f"learner/{LEARNER}") == branch_tip  # branch was pushed

    # The same request again: applied once, no new commit, and the answer says done.
    again = relay.post(LEARNER, [entry], profile_dict(LEARNER))
    assert again.status_code == 200, again.text
    assert again.json() == {
        "accepted": {REL: {"size": len(first)}},
        "merged": "done",
        "profile": {"rev": 1},
    }
    assert relay.branch_tip(LEARNER) == branch_tip

    # The learner reads its own state and file back.
    state = relay.get(LEARNER, "/v1/state").json()
    assert state["roster"] == "active"
    assert state["files"] == [
        {"path": REL, "size": len(first), "sha256": hashlib.sha256(first).hexdigest()}
    ]
    assert state["profile"]["rev"] == 1 and state["last_merge"].endswith("Z")
    assert relay.get(LEARNER, "/v1/file", path=REL, **{"from": 10}).content == first[10:]

    # More lines build on the stored size and are merged on the next flush.
    more = lines(4, 2)
    res = relay.post(LEARNER, [file_entry(first, more)])
    assert res.json()["accepted"] == {REL: {"size": len(first) + len(more)}}
    relay.clock[0] += 5
    assert relay.service.flush().merged == [LEARNER]
    assert relay.origin_file(FULL) == first + more


def test_r2_pending_learner_waits_for_the_operator(tmp_path):
    relay = make_relay(tmp_path)  # empty roster, enrollment_mode pending
    main_before = relay.origin_ref("main")
    first = lines(1, 2)

    res = relay.post(2002, [file_entry(b"", first)], profile_dict(2002))
    assert res.status_code == 202, res.text
    assert res.json()["merged"] == "pending"
    assert relay.get(2002, "/v1/state").json()["roster"] == "pending"

    flush = relay.service.flush()
    assert flush.ok and flush.merged == []
    assert relay.origin_ref("main") == main_before  # main did not move
    pending = f"learners/2002/events/{DEV}/{MONTH_FILE}"
    assert relay.origin_file(pending, "learner/2002") == first  # the branch was pushed

    relay.operator.set_roster(**{"2002": "active"})
    relay.clock[0] += 5
    flush = relay.service.flush()
    assert flush.ok and flush.merged == [2002], flush
    assert relay.origin_file(pending) == first
