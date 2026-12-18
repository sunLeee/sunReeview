"""Scenarios N1 and N2: open enrollment with a join code (2026-12-18 decision, profile P).

A learner who is not on the roster joins by signing the own id with the join code. The
validator zipapp enrolls and merges, or rejects with a code and leaves the roster alone. The
code and the signature never appear in a comment. Codes are random: no fixed code is used.
"""

from __future__ import annotations

import difflib
import os
import re
import secrets
from datetime import UTC, datetime, timedelta

from _p_e2e_helpers import OPERATOR_REPO, Operator, PLearner
from _p_enroll_helpers import sweep_pyz
from _p_validator_helpers import REPO, event_files, make_world

from sunreeview.cli import main as cli_main
from sunreeview.store import contentrepo as cr
from sunreeview.validator import ed25519, join


def _roster(files: dict[str, bytes]) -> cr.Roster:
    return cr.Roster.loads(files["roster.yml"])


def test_n1_new_learners_join_with_the_code_and_the_roster_grows_without_a_limit(
    tmp_path, monkeypatch
):
    code = "n1-" + secrets.token_urlsafe(16)
    monkeypatch.setattr("getpass.getpass", lambda prompt="": code)
    changed: list[str] = []

    def prepare(root):
        before = (root / "course.json").read_text("utf-8").splitlines()
        assert cli_main(["ops", "set-join-code", str(root)]) == 0
        after = (root / "course.json").read_text("utf-8").splitlines()
        diff = [d for d in difflib.ndiff(before, after) if d[:1] in "+-"]
        changed.extend(diff)

    listed = list(range(9001, 9011))  # ten learners are on the roster already
    op = Operator(tmp_path, listed, prepare=prepare)
    try:
        # Only the mode line and the key line of course.json changed; the rest is as it was.
        assert len(changed) == 4 and all(
            "enrollment_mode" in d or "join_public_key" in d for d in changed
        )
        assert cr.Course.loads(op.main_files()["course.json"]).enrollment_mode == "open"
        roster_before = op.main_files()["roster.yml"]
        assert len(_roster(op.main_files()).learners) == 10

        for count, (uid, login) in enumerate([(1001, "kim"), (1002, "lee")], start=11):
            app = PLearner(op, tmp_path, uid, login, f"d-{login[0] * 12}")
            app.login_and_consent()
            app.study(3)
            assert app.mgr.set_join_code(code) == {"ok": True, "join_code_set": True}
            assert "sig" not in str(app.mgr.screen_status())
            res = app.sync()
            assert res["ok"] and res["committed"], res
            branch = op.state.files_at(f"{login}/records", f"learner/{uid}")
            assert join.parse_join_file(branch[f"learners/{uid}/join.json"]) is not None

            out = sweep_pyz(op.base, OPERATOR_REPO, op.token, op.main_files(), tmp_path)
            assert "merged" in out and "rejected" not in out, out
            roster = _roster(op.main_files())
            entry = roster.get(uid)
            assert len(roster.learners) == count and entry is not None and entry.status == "active"
            assert abs(datetime.now(UTC).date() - entry.enrolled) <= timedelta(days=1)
            assert op.main_files()["roster.yml"].startswith(roster_before)  # append only

            # The merged learner syncs again: nothing new, and join.json is not sent again.
            again = app.sync()
            assert again["ok"] and not again["committed"], again

        # The app keeps the signature file private and never the code itself.
        for path in tmp_path.rglob("*"):
            if path.is_file() and path.parent.name != "skeleton":
                assert code.encode() not in path.read_bytes(), path
        join_file = tmp_path / "app-kim" / "sunreeview" / "1001" / "join.json"
        if os.name == "posix":
            assert join_file.stat().st_mode & 0o777 == 0o600
        reader = op.dashboard()
        enrollment = reader.learners()["enrollment"]
        assert enrollment["count"] == 12
    finally:
        op.stop()


# Fixed values from the one-off cross-check against the cryptography library (Ed25519 is
# deterministic, so bytes must match). The test itself does not depend on that library.
VECTOR_CODE = "test-join-code-for-vectors"
VECTOR_SEED = "8f3d3f56c7b72a37c98feac2b0212b4c6e0bb80c058a71f974fc06d87ed797f4"
VECTOR_PUBLIC = "7f41a07085d68562c3153838ca141fe57f90f4afec3b213b661f352ba7d092b1"
VECTOR_SIG_1234567 = (
    "31a69c3030ea0fe62bf9e92d1cda416174b25f0d7c3f625214d8fcb7983751cd"
    "0138e465ca9a664eb91e0d535b867d4f15660f0ebb26bc8d7a2d68cfcb051e05"
)
RFC8032_SEED = "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"
RFC8032_PUBLIC = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
RFC8032_SIG_EMPTY = (
    "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555"
    "fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
)


def test_n2_wrong_code_missing_file_other_folder_roster_edit_and_closed_are_rejected(tmp_path):
    # The hand-made Ed25519 matches the reference values and fails closed on bad input.
    rfc_seed = bytes.fromhex(RFC8032_SEED)
    assert ed25519.public_from_seed(rfc_seed).hex() == RFC8032_PUBLIC
    assert ed25519.sign(rfc_seed, b"").hex() == RFC8032_SIG_EMPTY
    assert ed25519.public_from_seed(bytes.fromhex(VECTOR_SEED)).hex() == VECTOR_PUBLIC
    assert join.join_public_key(VECTOR_CODE) == VECTOR_PUBLIC
    assert join.sign_join(VECTOR_CODE, 1234567) == VECTOR_SIG_1234567
    assert join.verify_join(VECTOR_PUBLIC, 1234567, VECTOR_SIG_1234567)
    flipped = ("0" if VECTOR_SIG_1234567[0] != "0" else "1") + VECTOR_SIG_1234567[1:]
    for bad_id, bad_sig in ((1234568, VECTOR_SIG_1234567), (1234567, flipped), (1234567, "zz")):
        assert join.verify_join(VECTOR_PUBLIC, bad_id, bad_sig) is False
    assert ed25519.verify(b"short", b"m", b"short") is False

    code = "n2-" + secrets.token_urlsafe(16)
    world = make_world(tmp_path, join_code=code, **{"1006": "active"})
    try:
        public = cr.Course.loads(world.main_files()["course.json"]).join_public_key
        good = {u: join.join_file_bytes(join.sign_join(code, u)) for u in (1001, 1002, 1003, 1004)}
        wrong = join.join_file_bytes(join.sign_join("not-" + code, 1001))
        copied = good[1002]  # the signature of another learner, put in this folder
        prs = {
            "wrong": world.open_pr(1001, {**event_files(1001), "learners/1001/join.json": wrong}),
            "missing": world.open_pr(1002, event_files(1002)),
            "copied": world.open_pr(1003, {**event_files(1003), "learners/1003/join.json": copied}),
            "other": world.open_pr(
                1004,
                {
                    **event_files(1004),
                    "learners/1004/join.json": good[1004],
                    "learners/1005/join.json": good[1004],
                },
            ),
            "roster": world.open_pr(
                1005,
                {
                    **event_files(1005),
                    "learners/1005/join.json": join.join_file_bytes(join.sign_join(code, 1005)),
                    "roster.yml": "format_version: 1\nlearners: []\n",
                },
            ),
        }
        before = world.main_files()
        tip = world.state.branch_sha(REPO)
        out = sweep_pyz(world.base, REPO, world.token, before, tmp_path)
        assert "merged" not in out, out
        expect = {
            "wrong": "E_ENROLL_CODE",
            "missing": "E_ENROLL_CODE",
            "copied": "E_ENROLL_CODE",
            "other": "E_AUTHOR",
            "roster": "E_PATH",
        }
        secrets_text = [code, public, join.parse_join_file(wrong), join.parse_join_file(copied)]
        for name, number in prs.items():
            pr = world.pull(number)
            text = "\n".join(c["body"] for c in pr.comments)
            assert not pr.merged and sorted(pr.labels) == ["rejected"], name
            assert expect[name] in text, (name, text)
            assert not any(s in text for s in secrets_text), name
            assert re.search(r"[가-힣]", text)  # a plain Korean explanation
        assert world.state.branch_sha(REPO) == tip and world.main_files() == before

        # The teacher closes the course: even a right signature is refused, the roster stays.
        closed = before["course.json"].replace(
            b'"enrollment_mode": "open"', b'"enrollment_mode": "closed"'
        )
        world.state.push_files(REPO, "main", {"course.json": closed})
        late = world.open_pr(
            1004, {**event_files(1004), "learners/1004/join.json": good[1004]}, branch="late"
        )
        sweep_pyz(world.base, REPO, world.token, world.main_files(), tmp_path)
        text = "\n".join(c["body"] for c in world.pull(late).comments)
        assert not world.pull(late).merged and "E_ENROLL_CLOSED" in text
        assert not any(s in text for s in secrets_text)
        assert world.main_files()["roster.yml"] == before["roster.yml"]
    finally:
        world.stop()
