"""Scenario R3: bad lines, another learner's path, missing consent and the like are refused.

Each refusal carries the contract code and the HTTP status of 11.3, names the file and the
line, and leaves the learner branch exactly as it was.
"""

from __future__ import annotations

import json

import pytest
from _relay_helpers import DEV, MONTH_FILE, file_entry, lines, make_relay, profile_dict

LEARNER = 1001
REL = f"events/{DEV}/{MONTH_FILE}"


def test_r3_refusals_leave_the_branch_alone(tmp_path):
    relay = make_relay(tmp_path, **{str(LEARNER): "active", "3003": "paused", "4004": "erased"})
    first = lines(1, 2)
    assert relay.post(LEARNER, [file_entry(b"", first)], profile_dict(LEARNER)).status_code == 200
    tip = relay.branch_tip(LEARNER)
    unknown_key = json.dumps({**json.loads(lines(3, 1)), "note": "free text"}) + "\n"

    def other(path: str) -> dict:
        return {**file_entry(first, lines(3, 1)), "path": path}

    extra_key = lines(3, 1).replace(b'"rk":1', b'"rk":1,"x":1')
    cases = [
        # (files, expected status, code, line)
        ([file_entry(first, extra_key)], 422, "E_SCHEMA", 3),
        ([file_entry(first, unknown_key.encode())], 422, "E_SCHEMA", 3),
        ([file_entry(first, lines(5, 1))], 422, "E_SEQ", 3),  # seq hole
        ([file_entry(first, lines(3, 1)[:-1])], 422, "E_SCHEMA", None),  # no final LF
        ([file_entry(b"x", lines(3, 1))], 422, "E_APPEND", None),  # base is no prefix
        ([other("learners/9/profile.json")], 422, "E_AUTHOR", None),
        ([other("../9/profile.json")], 422, "E_PATH", None),
        ([other("events/D-AAAAAAAAAAAA/2026-12.jsonl")], 422, "E_PATH", None),
        ([other("roster.yml")], 422, "E_PATH", None),
    ]
    for files, status, code, line in cases:
        res = relay.post(LEARNER, files)
        assert (res.status_code, res.json()["code"]) == (status, code), (res.text, files)
        if line is not None:
            assert res.json()["line"] == line and res.json()["path"] == REL
        assert relay.branch_tip(LEARNER) == tip

    # Authentication and roster.
    assert relay.post(LEARNER, [], token="nope").status_code == 401
    assert relay.client.post("/v1/sync", json={}).json()["code"] == "E_AUTH"
    assert relay.post(3003, [], profile_dict(3003)).json()["code"] == "E_ROSTER"
    assert relay.post(4004, [], profile_dict(4004)).status_code == 403
    assert relay.branch_tip(3003) == "" and relay.branch_tip(4004) == ""

    # Another learner's file cannot be read either.
    assert relay.get(LEARNER, "/v1/file", path="learners/9/profile.json").status_code == 422

    # No consent: a new learner with lines and no profile. Then sync switched off.
    res = relay.post(2002, [file_entry(b"", lines(1, 1))])
    assert (res.status_code, res.json()["code"]) == (426, "E_CONSENT")
    assert relay.branch_tip(2002) == ""
    off = relay.post(LEARNER, [], profile_dict(LEARNER, off=True))
    assert off.status_code == 200 and relay.branch_tip(LEARNER) != tip  # profile rev 2 is stored
    tip = relay.branch_tip(LEARNER)
    res = relay.post(LEARNER, [file_entry(first, lines(3, 1))])
    assert (res.status_code, res.json()["code"]) == (403, "E_SYNC_OFF")
    # A profile that does not raise rev is stale.
    stale = relay.post(LEARNER, [], profile_dict(LEARNER, off=True))
    assert stale.status_code == 200  # byte identical resend: already applied
    older = relay.post(LEARNER, [], profile_dict(LEARNER))
    assert (older.status_code, older.json()["code"]) == (409, "E_STALE")
    assert older.json()["state"]["profile"]["rev"] == 2
    assert relay.branch_tip(LEARNER) == tip


@pytest.mark.parametrize("path", ["", "/v1/file?path=profile.json&from=x"])
def test_r3_bad_requests_are_refused_not_crashed(tmp_path, path):
    relay = make_relay(tmp_path, **{str(LEARNER): "active"})
    if path:
        res = relay.client.get(path, headers={"Authorization": "Bearer t-1001"})
        assert res.status_code == 422
    else:
        res = relay.client.post(
            "/v1/sync", content=b"{not json", headers={"Authorization": "Bearer t-1001"}
        )
        assert (res.status_code, res.json()["code"]) == (422, "E_SCHEMA")
