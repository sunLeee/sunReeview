"""Scenarios R4 and R5: a moving ``main``, a rewritten history and a crash.

R4: ``main`` moves at the origin between fetch and push. The push is refused, the relay fetches
again, merges again and succeeds. When the last known tip of ``main`` is no ancestor of the
origin's ``main`` (history rewrite), the relay stops merging and pushes nothing.
R5: a request that was journaled but not finished is replayed after a restart, once.
"""

from __future__ import annotations

import json

from _relay_helpers import (
    DEV,
    MONTH_FILE,
    RacingClone,
    file_entry,
    git,
    lines,
    make_relay,
    profile_dict,
)

LEARNER = 1001
FULL = f"learners/{LEARNER}/events/{DEV}/{MONTH_FILE}"


def test_r4_push_rejected_then_retried_and_history_rewrite_stops(tmp_path):
    relay = make_relay(tmp_path, clone_cls=RacingClone, **{str(LEARNER): "active"})
    first = lines(1, 2)
    assert relay.post(LEARNER, [file_entry(b"", first)], profile_dict(LEARNER)).status_code == 200
    assert relay.service.flush().ok  # first merge and tip bookkeeping

    # main moves between the relay's fetch and its push.
    more = lines(3, 2)
    relay.post(LEARNER, [file_entry(first, more)])
    relay.clock[0] += 5
    relay.repo.before_push = lambda: relay.operator.push_commit("surprise")
    flush = relay.service.flush()
    assert flush.ok and flush.attempts == 2 and flush.merged == [LEARNER], flush
    assert relay.origin_file("notes/surprise.txt") == b"surprise"
    assert relay.origin_file(FULL) == first + more
    assert len(git(relay.bare, "log", "--merges", "--format=%H", "main").splitlines()) == 2

    # The operator rewrites history: the remembered tip is gone from origin/main.
    old_tip = relay.service.persist.main_tip
    git(relay.operator.work, "checkout", "-q", "--orphan", "rewritten")
    git(relay.operator.work, "rm", "-rfq", ".")
    relay.operator.write("course.json", "{}\n", "Fresh start")
    git(relay.operator.work, "push", "-q", "--force", "origin", "rewritten:main")
    rewritten = relay.origin_ref("main")
    relay.post(LEARNER, [file_entry(first + more, lines(5, 1))])
    relay.clock[0] += 5
    flush = relay.service.flush()
    assert flush.halted and not flush.ok and flush.merged == []
    assert relay.origin_ref("main") == rewritten  # nothing was pushed over it
    assert relay.service.persist.main_tip == old_tip


def test_r5_journaled_request_is_replayed_once_after_restart(tmp_path):
    relay = make_relay(tmp_path, **{str(LEARNER): "active"})
    first = lines(1, 2)
    body = json.dumps(
        {
            "format_version": 1,
            "files": [file_entry(b"", first)],
            "profile": profile_dict(LEARNER),
        }
    ).encode()
    # The relay "died" after it wrote the job to the disk queue and before it applied it.
    relay.service.journal.append(LEARNER, body)
    assert relay.branch_tip(LEARNER) == ""

    restarted = make_relay_again(relay)
    assert restarted.recover() == 1
    tip = relay.branch_tip(LEARNER)
    assert tip and restarted.recover() == 0  # the job is gone from the queue
    assert restarted.journal.pending() == []
    # The client never got an answer and sends the same request: nothing is applied twice.
    res = relay.post(LEARNER, [file_entry(b"", first)], profile_dict(LEARNER))
    assert res.status_code == 200 and relay.branch_tip(LEARNER) == tip
    assert res.json()["accepted"][f"events/{DEV}/{MONTH_FILE}"] == {"size": len(first)}


def make_relay_again(relay):
    """A second ``RelayService`` on the same clone and queue folder, like a process restart."""
    from sunreeview.relay.app import RelayService

    old = relay.service
    return RelayService(
        relay.repo, now=old.now, min_interval_s=0.0, data_dir=relay.tmp_path / "relay-data"
    )
