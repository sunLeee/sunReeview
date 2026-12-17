"""Scenario: the operator dashboard on a records folder, through the real web app.

Three stories on real files in ``tmp_path`` (contract 10.4, plan 4.4 to 4.6):

* the numbers of the dashboard equal a hand count of the raw event lines,
* a learner who did not consent and an erased learner never show any metric,
* a damaged learner folder does not take the others down.

The expected numbers come from reading the raw JSONL with ``json``, not from the metric code.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from sunreeview import events as ev
from sunreeview.stats.teacher import OpsReader
from sunreeview.store.contentrepo import Roster
from sunreeview.store.profile import CONSENT_ITEMS, Consent, EnrolledDeck, Profile, Sync
from sunreeview.web.app import create_app
from sunreeview.web.demo_ops import MIN_CONSENT, build_demo_records

PORT = 49153
ORIGIN = f"http://127.0.0.1:{PORT}"
TODAY = date(2026, 12, 17)
NOW_MS = 1_797_508_800_000  # 2026-12-17 12:00 UTC


def make_reader(records: Path) -> OpsReader:
    return OpsReader(records, today=lambda: TODAY, now_ms=lambda: NOW_MS)


def client_for(records: Path) -> TestClient:
    app = create_app(port=PORT, ops=make_reader(records))
    client = TestClient(app, base_url=ORIGIN)
    launch = app.state.policy.tokens.launch_value
    assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
    return client


def raw_counts(records: Path, gid: int) -> dict[str, Any]:
    """Count the effective answers of one learner straight from the JSONL lines."""
    lines: list[tuple[str, dict[str, Any]]] = []
    for path in sorted((records / "learners" / str(gid) / "events").rglob("*.jsonl")):
        for text in path.read_text(encoding="utf-8").splitlines():
            lines.append((path.parent.name, json.loads(text)))
    undone = {
        (dev, seq)
        for dev, line in lines
        if line["k"] == "undo"
        for seq in range(line["tgt"], line.get("to", line["tgt"]) + 1)
    }
    revs = [
        line
        for dev, line in lines
        if line["k"] == "rev"
        and (dev, line["seq"]) not in undone
        and not (line["rk"] == 3 and line["fac"] == 0)
    ]
    days = Counter(line["day"] for line in revs)
    window = {(TODAY - timedelta(days=i)).isoformat() for i in range(7)}
    streak, day = 0, TODAY
    if day.isoformat() not in days:
        day -= timedelta(days=1)
    while day.isoformat() in days:
        streak += 1
        day -= timedelta(days=1)
    return {
        "answers_7d": sum(n for d, n in days.items() if d in window),
        "streak": streak,
        "pass_rate": round(sum(1 for r in revs if r["rating"] >= 2) / len(revs), 4),
        "last_day": max(days),
        "total": len(revs),
    }


def test_dashboard_numbers_equal_a_hand_count(tmp_path: Path) -> None:
    records = build_demo_records(tmp_path / "records", TODAY)
    with client_for(records) as api:
        listing = api.get("/api/ops/learners").json()
        by_id = {row["id"]: row for row in listing["learners"]}
        assert [row["id"] for row in listing["learners"]] == [101, 102, 103, 104, 105, 106]
        assert {i: by_id[i]["state"] for i in by_id} == {
            101: "syncing",
            102: "syncing",
            103: "syncing",
            104: "no_consent",
            105: "sharing_paused",
            106: "erased",
        }
        for gid in (101, 102, 103, 105):
            want = raw_counts(records, gid)
            row = by_id[gid]
            assert row["answers_7d"] == want["answers_7d"], gid
            assert row["streak"] == want["streak"], gid
            assert row["pass_rate"] == want["pass_rate"], gid
            assert row["last_active_day"] == want["last_day"], gid
            detail = api.get(f"/api/ops/learners/{gid}").json()["detail"]
            assert detail["totals"]["answers"] == want["total"], gid
            assert sum(day["n"] for day in detail["daily"]) <= want["total"]
        assert by_id[101]["streak"] > 0 and by_id[103]["streak"] == 0
        assert by_id[103]["inactive"]["flag"] is True and by_id[101]["inactive"]["flag"] is False
        # cohort and the catalogue answer too; the 22nd and 27th metrics say why they are missing
        cohort = api.get("/api/ops/cohort").json()
        assert cohort["visible"] == 4 and cohort["hidden"] == {"erased": 1, "no_consent": 1}
        assert set(cohort["retention_by_sched"]) == {"fsrs6", "sm2"}
        metrics = {m["no"]: m for m in api.get("/api/ops/metrics").json()["metrics"]}
        assert len(metrics) == 28
        assert metrics[22]["status"] == metrics[27]["status"] == "unavailable"
        assert "git" in metrics[22]["reason"] and metrics[22]["reason_code"] == "needs_deck_history"
        # the page and the script are served with the app CSP (no inline script or style)
        page = api.get("/ops")
        assert page.status_code == 200 and "<script>" not in page.text and "style=" not in page.text
        assert "script-src 'self'" in page.headers["content-security-policy"]


def write_learner(
    records: Path, gid: int, *, alias: str, items: tuple[str, ...], card: str
) -> None:
    """A learner folder with a few answers on ``card``; the card key tells the leak apart."""
    day = TODAY.isoformat()
    dev = "d-aaaaaaaaaaaa"
    folder = records / "learners" / str(gid)
    (folder / "events" / dev).mkdir(parents=True)
    after = ev.After(ty=2, qu=2, due=day, ivl=3, fac=2500, left=0, s=None, d=None)
    lines = b""
    for seq in range(1, 6):
        rev = ev.Rev(
            seq=seq, ts=NOW_MS - 600_000 + seq * 1000, card=card, rating=1 if seq % 2 else 3,
            rk=1, fq="review", did="m5xk2r7tq3ab", ms=2000, ivl=3, lastivl=2, fac=2500, day=day,
            off=540, sched="sm2", cv="a1b2c3d4e5f6", after=after,
        )  # fmt: skip
        lines += ev.serialize_line(rev, device_id=dev)
    (folder / "events" / dev / "2026-12.jsonl").write_bytes(lines)
    profile = Profile(
        github_id=gid, login_alias=alias, created_at="2026-12-01T00:00:00Z",
        consent=Consent(version=MIN_CONSENT, at="2026-12-01T00:00:00Z", items=items),
        sync=Sync(enabled=True, epoch=1, at="2026-12-01T00:00:00Z"),
        enrolled_decks=(EnrolledDeck(deck="m5xk2r7tq3ab", at="2026-12-01T00:00:00Z"),),
        rev=1, updated_at="2026-12-01T00:00:00Z",
    )  # fmt: skip
    (folder / "profile.json").write_text(profile.dumps(), encoding="utf-8", newline="\n")


def test_unconsented_and_erased_learners_show_no_metrics(tmp_path: Path) -> None:
    records = build_demo_records(tmp_path / "records", TODAY)
    secret_cards = {
        107: "qqqqqqqqqqqqqqq7-t9f3a1c07",  # not on the roster (pending), full consent
        108: "rrrrrrrrrrrrrrr7-t9f3a1c07",  # on the roster, consent misses an item
        106: "ssssssssssssssss-t9f3a1c07",  # erased: the folder was left behind on purpose
    }
    aliases = {107: "pendingperson", 108: "partialperson", 106: "erasedperson"}
    write_learner(records, 107, alias=aliases[107], items=CONSENT_ITEMS, card=secret_cards[107])
    write_learner(
        records, 108, alias=aliases[108], items=CONSENT_ITEMS[:-1], card=secret_cards[108]
    )
    write_learner(records, 106, alias=aliases[106], items=CONSENT_ITEMS, card=secret_cards[106])
    roster = Roster.loads((records / "roster.yml").read_text(encoding="utf-8"))
    roster = roster.with_status(108, "active", on=TODAY, enrolled=TODAY - timedelta(days=5))
    (records / "roster.yml").write_text(roster.dumps(), encoding="utf-8", newline="\n")

    with client_for(records) as api:
        listing = api.get("/api/ops/learners").json()
        by_id = {row["id"]: row for row in listing["learners"]}
        assert {i: by_id[i]["state"] for i in (106, 107, 108)} == {
            106: "erased",
            107: "pending",
            108: "no_consent",
        }
        for gid in (106, 107, 108):
            assert by_id[gid] == {
                "id": gid,
                "name": None,
                "state": by_id[gid]["state"],
                "visible": False,
            }
            body = api.get(f"/api/ops/learners/{gid}").json()
            assert body["detail"] is None and body["summary"]["visible"] is False
        everything = json.dumps(
            [listing, api.get("/api/ops/cohort").json()]
            + [api.get(f"/api/ops/learners/{g}").json() for g in (106, 107, 108)]
        )
        for secret in [*secret_cards.values(), *aliases.values()]:
            assert secret not in everything
        assert api.get("/api/ops/cohort").json()["visible"] == 4
        # the reader never even opened the erased folder
        assert (
            make_reader(records)._analyze_uncached(106, roster.get(106), 7, MIN_CONSENT).rows == []
        )


def test_one_damaged_learner_does_not_stop_the_list(tmp_path: Path) -> None:
    records = build_demo_records(tmp_path / "records", TODAY)
    with client_for(records) as api:
        before = {row["id"]: row for row in api.get("/api/ops/learners").json()["learners"]}
    # 102: garbage in the middle of an event file. 105: a file that is not even UTF-8.
    # 103: a profile that is not JSON.
    for gid, mode in ((102, "middle"), (105, "binary")):
        files = sorted((records / "learners" / str(gid) / "events").rglob("*.jsonl"))
        target = files[-1]
        lines = target.read_bytes().splitlines(keepends=True)
        if mode == "middle":
            lines[len(lines) // 2] = b"{this is not json\n"
            target.write_bytes(b"".join(lines))
        else:
            target.write_bytes(b"\xff\xfe\x00 not a log \x80\n" * 5)
    (records / "learners" / "103" / "profile.json").write_text(
        "{broken", encoding="utf-8", newline="\n"
    )

    with client_for(records) as api:
        response = api.get("/api/ops/learners")
        assert response.status_code == 200
        after = {row["id"]: row for row in response.json()["learners"]}
        assert sorted(after) == [101, 102, 103, 104, 105, 106]
        assert after[101] == before[101]  # the healthy learner is untouched
        assert after[102]["health"] in {"partial", "error"} and after[102]["visible"] is True
        assert after[105]["health"] in {"partial", "error"}
        assert after[103]["state"] == "profile_error" and after[103]["visible"] is False
        assert after[104]["state"] == "no_consent" and after[106]["state"] == "erased"
        assert api.get("/api/ops/learners/101").status_code == 200
        assert api.get("/api/ops/learners/102").status_code == 200
        assert api.get("/api/ops/cohort").status_code == 200
        assert api.get("/api/ops/learners/999").status_code == 404
        assert api.get("/api/ops/learners/abc").status_code == 404
        # the dashboard only reads: a POST is refused
        refused = api.post("/api/ops/learners", json={}, headers={"Origin": ORIGIN})
        assert refused.status_code in {404, 405}


def test_serve_ops_needs_records(capsys: pytest.CaptureFixture[str]) -> None:
    from sunreeview.cli import main

    assert main(["serve", "--ops"]) == 1
    assert "--records" in capsys.readouterr().err
