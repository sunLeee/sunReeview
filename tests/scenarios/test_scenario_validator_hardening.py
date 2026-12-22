"""Scenarios of the validator hardening: no repeated cost and safe comments."""

from __future__ import annotations

import json
import secrets

from _p_validator_helpers import DEV, MONTH_FILE, REPO, event_files, make_world

from sunreeview.validator.pr import DETAIL_MAX_CHARS


def _world(tmp_path, **roster):
    return make_world(tmp_path, **roster)


def test_rejected_pull_request_is_not_read_again_until_head_or_main_changes(tmp_path, monkeypatch):
    """A rejected head costs no contents call on the next sweep, a new main is checked once."""
    uid = 1001
    world = _world(tmp_path, **{str(uid): "active"})
    try:
        bad = dict(event_files(uid))
        bad[f"learners/{uid}/events/{DEV}/{MONTH_FILE}"] = b"not json\n"
        number = world.open_pr(uid, bad)
        world.sweep(monkeypatch)
        assert world.pull(number).labels == ["rejected"]
        comments = len(world.pull(number).comments)
        reads = world.state.count("contents")
        out = world.sweep(monkeypatch)
        assert out == [f"pr #{number}: skipped (rejected already at this head and main)"]
        assert world.state.count("contents") == reads
        world.state.push_files(REPO, "main", {"notes.txt": secrets.token_hex(4)})
        world.sweep(monkeypatch)  # main moved: judged again, the same text is not posted twice
        assert world.state.count("contents") > reads
        assert len(world.pull(number).comments) == comments
    finally:
        world.stop()


def test_pull_request_with_too_many_files_is_refused_before_any_read(tmp_path, monkeypatch):
    """More paths than devices times parts is E_SIZE without a single contents call."""
    uid = 1001
    world = _world(tmp_path, **{str(uid): "active"})
    try:
        limit = json.loads(world.skeleton["course.json"])["limits"]["devices"] * 24 + 2
        files = {
            f"learners/{uid}/events/{DEV}/2000-{m:02d}.p{p}.jsonl": b"x\n"
            for m in range(1, 13)
            for p in range(2, 2 + limit // 12 + 2)
        }
        assert len(files) > limit
        number = world.open_pr(uid, files)
        before = world.state.count("contents")
        world.sweep(monkeypatch)
        assert world.state.count("contents") - before == 2  # course.json and roster.yml only
        assert world.pull(number).labels == ["rejected"]
        assert "E_SIZE" in world.pull(number).comments[0]["body"]
    finally:
        world.stop()


def test_comment_quotes_submitted_text_only_inside_code_spans(tmp_path, monkeypatch):
    """A key like `@name [x](url)` in an event never becomes a mention or a link."""
    uid = 1001
    world = _world(tmp_path, **{str(uid): "active"})
    try:
        hostile = "@victim" + secrets.token_hex(2) + " [click](https://evil.example)`\n# x"
        quoted = json.dumps(hostile)
        line = f"{{{quoted}: 1, {quoted}: 2}}\n".encode()
        bad = dict(event_files(uid))
        bad[f"learners/{uid}/events/{DEV}/{MONTH_FILE}"] = line
        number = world.open_pr(uid, bad)
        world.sweep(monkeypatch)
        body = world.pull(number).comments[0]["body"]
        spans = body.split("`")[1::2]
        outside = "".join(body.split("`")[0::2])
        assert any("@victim" in span for span in spans)  # the text is quoted, not dropped
        assert all("\n" not in span and len(span) <= DETAIL_MAX_CHARS + 3 for span in spans)
        assert "@victim" not in outside and "evil.example" not in outside
    finally:
        world.stop()
