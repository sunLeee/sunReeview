"""Scenario: the operator app keeps its records folder up to date from the repository.

Real files, the real ``RecordsMirror``, the real dashboard app. The repository is a local bare
git repository (git path) or a local HTTP server that answers ``GET /repos/o/r/tarball/main``
like GitHub (tarball path). No call leaves the machine.

* O1 a new merge appears after a fetch; only the changed learner is recomputed; the manual
  refresh route and the stale banner work.
* O2 a force push stops the fetch and the dashboard keeps the last good state.
* O3 without git the tarball path gives the same dashboard.
* O4 a hostile tarball (path escape, link, huge size, bomb) is refused and changes nothing.
* O6 an unexpected failure is logged with its traceback and without the token.
"""

from __future__ import annotations

import http.server
import io
import json
import logging
import secrets
import shutil
import subprocess
import tarfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sunreeview.app import records_sync as rs
from sunreeview.stats.teacher import OpsReader
from sunreeview.web.app import create_app
from sunreeview.web.demo_ops import build_demo_records

PORT = 49153
ORIGIN = f"http://127.0.0.1:{PORT}"
TODAY = date(2026, 12, 17)
NOW_MS = 1_797_508_800_000  # 2026-12-17 12:00 UTC
SHA1 = "1" * 40
SHA2 = "2" * 40
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git binary needed")


# ----- helpers -------------------------------------------------------------------------------


def git(cwd: Path, *args: str) -> str:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "HOME": str(cwd),
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
    }
    done = subprocess.run(
        ["git", "-c", "init.defaultBranch=main", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def make_origin(tmp: Path) -> tuple[Path, Path, Path]:
    """Work copy, bare ``origin`` and the full records tree. First commit lacks learner 102."""
    full = build_demo_records(tmp / "full", TODAY)
    work, bare = tmp / "work", tmp / "origin.git"
    shutil.copytree(full, work)
    held = tmp / "held-102"
    shutil.move(work / "learners" / "102", held)
    git(work, "init")
    git(work, "add", "-A")
    git(work, "commit", "-m", "first merge")
    git(tmp, "clone", "--bare", str(work), str(bare))
    git(work, "remote", "add", "origin", str(bare))
    shutil.move(held, work / "learners" / "102")
    return work, bare, full


def merge_102(work: Path) -> str:
    git(work, "add", "-A")
    git(work, "commit", "-m", "merge learner 102")
    git(work, "push", "origin", "HEAD:main")
    return git(work, "rev-parse", "HEAD")


def reader_for(folder: Path) -> OpsReader:
    return OpsReader(folder, today=lambda: TODAY, now_ms=lambda: NOW_MS)


@contextmanager
def dashboard(folder: Path, mirror: object | None = None) -> Iterator[tuple[TestClient, OpsReader]]:
    reader = reader_for(folder)
    app = create_app(port=PORT, ops=reader, ops_mirror=mirror)  # type: ignore[arg-type]  # fake mirror has only the used methods
    with TestClient(app, base_url=ORIGIN) as client:
        launch = app.state.policy.tokens.launch_value
        assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
        yield client, reader


def by_id(client: TestClient) -> dict[int, dict]:
    body = client.get("/api/ops/learners").json()
    return {row["id"]: row for row in body["learners"]}


def tar_bytes(files: dict[str, bytes], sha: str, *, extra: list[tarfile.TarInfo] | None = None):
    buf = io.BytesIO()
    top = f"o-r-{sha[:7]}"
    with tarfile.open(
        fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": sha}
    ) as tar:
        info = tarfile.TarInfo(top)
        info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, NOW_MS // 1000
        tar.addfile(info)
        for rel, data in sorted(files.items()):
            info = tarfile.TarInfo(f"{top}/{rel}")
            info.size, info.mtime, info.mode = len(data), NOW_MS // 1000, 0o644
            tar.addfile(info, io.BytesIO(data))
        for odd in extra or []:
            tar.addfile(odd)
    return buf.getvalue()


def tree_bytes(root: Path, skip: str | None = None) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts and skip not in p.parts
    }


class FakeApi:
    """``GET /repos/o/r/tarball/main`` served from memory. Remembers the headers it got."""

    def __init__(self) -> None:
        self.body = b""
        self.auth: list[str | None] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                outer.auth.append(self.headers.get("Authorization"))
                if self.path != "/repos/o/r/tarball/main":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_api() -> Iterator[FakeApi]:
    api = FakeApi()
    yield api
    api.close()


# ----- O1 ------------------------------------------------------------------------------------


@needs_git
def test_o1_new_merge_changes_the_dashboard_after_a_fetch(tmp_path: Path) -> None:
    work, bare, _full = make_origin(tmp_path)
    clock = [NOW_MS]
    folder = tmp_path / "app" / "records"
    mirror = rs.RecordsMirror(
        str(bare), folder, interval_minutes=10, now_ms=lambda: clock[0],
        state_path=tmp_path / "app" / "mirror.json",
    )  # fmt: skip
    loop = rs.MirrorLoop(mirror)
    with dashboard(folder, loop) as (client, reader):
        loop.attach(reader.invalidate)
        first = mirror.refresh()
        assert first.status == "updated" and mirror.status()["mode"] == "git"
        before = by_id(client)
        assert before[102]["visible"] is False and before[102]["state"] == "no_consent"
        assert before[101]["answers_7d"] > 0
        assert mirror.refresh().status == "unchanged"

        new_commit = merge_102(work)
        loop.start()  # the loop fetches at once; the manual route asks for another round
        post = client.post("/api/ops/records/refresh", headers={"Origin": ORIGIN})
        assert post.status_code == 202
        deadline = time.time() + 20
        while mirror.status()["commit"] != new_commit and time.time() < deadline:
            time.sleep(0.05)
        loop.stop()
        status = mirror.status()
        assert status["commit"] == new_commit and status["error"] is None
        assert status["changed_learners"] == [102]
        assert status["last_merge_at"] is not None

        reader.event_reads = 0
        after = by_id(client)
        assert after[102]["visible"] is True and after[102]["answers_7d"] > 0
        assert after[101]["answers_7d"] == before[101]["answers_7d"]
        assert reader.event_reads == 1  # only the learner whose folder changed was read again

        body = client.get("/api/ops/learners").json()
        assert body["records"]["commit"] == new_commit and body["records"]["stale"] is False
        assert client.get("/api/ops/cohort").json()["records"]["fetched_at"] is not None
        # the stale banner: nothing was fetched for longer than the period
        clock[0] += 11 * 60_000 + 1
        assert client.get("/api/ops/records").json()["records"]["stale"] is True
        text = client.get("/static/ops.js").text
        assert "rec.stale" in text and "records-refresh" in text


# ----- O2 ------------------------------------------------------------------------------------


@needs_git
def test_o2_force_push_stops_the_fetch_and_keeps_the_last_good_state(tmp_path: Path) -> None:
    work, bare, _full = make_origin(tmp_path)
    folder = tmp_path / "app" / "records"
    mirror = rs.RecordsMirror(str(bare), folder, state_path=tmp_path / "app" / "m.json")
    loop = rs.MirrorLoop(mirror)
    with dashboard(folder, loop) as (client, _reader):
        assert mirror.refresh().status == "updated"
        good = merge_102(work)
        assert mirror.refresh().status == "updated"
        snapshot = tree_bytes(folder)
        numbers = by_id(client)
        assert numbers[102]["visible"] is True

        # rewrite history: drop the last merge and publish a different one with force
        git(work, "reset", "--hard", "HEAD~1")
        (work / "README.md").write_text("rewritten\n", encoding="utf-8")
        git(work, "add", "-A")
        git(work, "commit", "-m", "different merge")
        git(work, "push", "--force", "origin", "HEAD:main")

        result = mirror.refresh()
        assert result.status == "error" and result.error is not None
        assert result.error.code == rs.E_HISTORY
        status = client.get("/api/ops/records").json()["records"]
        assert status["error"]["code"] == "history_changed" and status["commit"] == good
        assert git(folder, "rev-parse", "HEAD") == good
        assert tree_bytes(folder) == snapshot and by_id(client) == numbers
        # it stays stopped on the next try instead of moving to the rewritten history
        assert mirror.refresh().status == "error" and tree_bytes(folder) == snapshot


# ----- O3 ------------------------------------------------------------------------------------


@needs_git
def test_o3_tarball_without_git_gives_the_same_dashboard(tmp_path: Path, fake_api: FakeApi) -> None:
    work, bare, full = make_origin(tmp_path)
    merge_102(work)
    git_folder, tar_folder = tmp_path / "git-records", tmp_path / "tar-records"
    git_mirror = rs.RecordsMirror(str(bare), git_folder, state_path=tmp_path / "g.json")
    assert git_mirror.refresh().status == "updated"

    api = rs.GithubTarball("o/r", api_base=fake_api.url, token="ghp_secret_token_value")
    tar_mirror = rs.RecordsMirror(
        "unused", tar_folder, git=None, api=api, state_path=tmp_path / "t.json",
        token="ghp_secret_token_value",
    )  # fmt: skip
    fake_api.body = tar_bytes(tree_bytes(git_folder), SHA1)
    first = tar_mirror.refresh()
    assert first.status == "updated" and first.commit == SHA1
    assert tar_mirror.status()["mode"] == "tarball"
    assert tar_mirror.status()["last_merge_at"] == NOW_MS // 1000 * 1000
    assert tree_bytes(tar_folder) == tree_bytes(git_folder)
    with dashboard(git_folder) as (c1, _r1), dashboard(tar_folder) as (c2, r2):
        assert c1.get("/api/ops/learners").json() == c2.get("/api/ops/learners").json()
        assert c1.get("/api/ops/cohort").json() == c2.get("/api/ops/cohort").json()
        assert tar_mirror.refresh().status == "unchanged"

        # a second snapshot that changes one learner: only that folder is read again
        files = tree_bytes(tar_folder)
        victim = "learners/101/events/d-5imr2rcuizaf/2026-11.jsonl"
        files[victim] = files[victim].splitlines(keepends=True)[0]
        files.pop("learners/103/profile.json")
        fake_api.body = tar_bytes(files, SHA2)
        r2.event_reads = 0
        loop = rs.MirrorLoop(tar_mirror)
        loop.attach(r2.invalidate)
        again = tar_mirror.refresh()
        assert again.status == "updated" and again.commit == SHA2
        assert again.changed_learners == [101, 103]
        assert not (tar_folder / "learners/103/profile.json").exists()
        r2.event_reads = 0
        rows = by_id(c2)
        assert rows[103]["visible"] is False and rows[101]["visible"] is True
        assert r2.event_reads == 1  # learner 101 only; 103 is hidden now, the rest are cached
    # the token went to the API host as a header and nowhere else
    assert "Bearer ghp_secret_token_value" in fake_api.auth
    for path in [*tmp_path.rglob("*.json"), *tar_folder.rglob("*")]:
        if path.is_file():
            assert b"ghp_secret_token_value" not in path.read_bytes()
    assert "ghp_secret" not in json.dumps(tar_mirror.status())
    assert not any(p.name.startswith(".stage-") for p in tmp_path.iterdir())


# ----- O4 ------------------------------------------------------------------------------------


def test_o4_hostile_tarballs_are_refused_and_change_nothing(
    tmp_path: Path, fake_api: FakeApi
) -> None:
    full = build_demo_records(tmp_path / "full", TODAY)
    good = tree_bytes(full)
    api = rs.GithubTarball("o/r", api_base=fake_api.url)
    folder = tmp_path / "app" / "records"
    limits = rs.MirrorLimits(max_file=512 * 1024, max_total=2 * 1024 * 1024, max_files=60)
    mirror = rs.RecordsMirror(
        "unused", folder, git=None, api=api, limits=limits, state_path=tmp_path / "m.json"
    )
    fake_api.body = tar_bytes(good, SHA1)
    assert mirror.refresh().status == "updated"
    snapshot = tree_bytes(folder)
    assert snapshot == good

    link = tarfile.TarInfo(f"o-r-{SHA2[:7]}/learners/101/events/evil")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    hard = tarfile.TarInfo(f"o-r-{SHA2[:7]}/hard")
    hard.type, hard.linkname = tarfile.LNKTYPE, "course.json"
    attacks = {
        "escape": (tar_bytes({**good, "../../evil.txt": b"x"}, SHA2), rs.E_ARCHIVE),
        "absolute": (tar_bytes({**good, "/tmp/evil.txt": b"x"}, SHA2), rs.E_ARCHIVE),
        "dotgit": (tar_bytes({**good, ".git/hooks/post-merge": b"#!/bin/sh"}, SHA2), rs.E_ARCHIVE),
        "symlink": (tar_bytes(good, SHA2, extra=[link]), rs.E_ARCHIVE),
        "hardlink": (tar_bytes(good, SHA2, extra=[hard]), rs.E_ARCHIVE),
        "huge_file": (tar_bytes({**good, "big.bin": b"\0" * (600 * 1024)}, SHA2), rs.E_TOO_LARGE),
        "bomb": (
            tar_bytes({f"f{i}.bin": b"\0" * 100_000 for i in range(30)}, SHA2),
            rs.E_TOO_LARGE,
        ),
        "too_many": (tar_bytes({f"f{i}": b"x" for i in range(100)}, SHA2), rs.E_TOO_LARGE),
        "not_a_tar": (b"this is not a gzip file at all", rs.E_ARCHIVE),
    }
    for name, (body, code) in attacks.items():
        fake_api.body = body
        result = mirror.refresh()
        assert result.status == "error" and result.error is not None, name
        assert result.error.code == code, (name, result.error.code)
        assert tree_bytes(folder) == snapshot, name
        assert mirror.status()["error"]["code"] == code, name
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path.parent / "evil.txt").exists()
    assert not Path("/tmp/evil.txt").exists()
    assert not any(p.name.startswith(".stage-") for p in (tmp_path / "app").iterdir())
    # the download limit stops a stream that is larger than the cap
    small = rs.RecordsMirror(
        "unused", tmp_path / "other", git=None, api=api, state_path=tmp_path / "o.json",
        limits=rs.MirrorLimits(max_download=2000),
    )  # fmt: skip
    fake_api.body = tar_bytes(good, SHA1)
    assert small.refresh().error.code == rs.E_TOO_LARGE  # type: ignore[union-attr]  # error is set when the refresh fails
    # a good snapshot after the attacks still works
    fake_api.body = tar_bytes(good, SHA1)
    assert mirror.refresh().status == "unchanged" and mirror.status()["error"] is None


@needs_git
def test_o5_serve_repo_option_keeps_the_folder_under_the_data_folder(tmp_path: Path) -> None:
    from sunreeview.web import server

    work, bare, _full = make_origin(tmp_path)
    parser = server.build_parser()
    args = parser.parse_args(["--ops", "--repo", "owner/name", "--refresh-minutes", "5"])
    assert args.repo == "owner/name" and args.refresh_minutes == 5
    assert rs.parse_repo_spec("https://github.com/owner/name.git") == ("owner", "name")
    assert rs.parse_repo_spec("-bad/name") is None and rs.parse_repo_spec("a/b/c") is None
    data = tmp_path / "data"
    loop = rs.build_loop(str(bare), None, data, 5)
    assert str(loop.folder).startswith(str(data / "ops-records"))
    assert loop._mirror.refresh().status == "updated"
    assert (loop.folder / "learners" / "101" / "profile.json").is_file()
    assert (data / "ops-records").is_dir() and loop.status()["interval_minutes"] == 5


def test_o6_unexpected_failure_is_logged_without_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    token = "ghp_" + secrets.token_hex(16)
    mirror = rs.RecordsMirror("https://example.invalid/o/r.git", tmp_path / "records", token=token)

    def broken() -> rs.MirrorResult:
        raise PermissionError(f"cannot write below the clone folder (auth {token})")

    monkeypatch.setattr(mirror, "_refresh", broken)
    with caplog.at_level(logging.ERROR, logger=rs.logger.name):
        result = mirror.refresh()
    assert result.status == "error" and result.error is not None
    assert result.error.message == "Unexpected failure."  # the screen text is unchanged
    assert "PermissionError" in caplog.text and "cannot write below" in caplog.text
    assert token not in caplog.text and "***" in caplog.text
    assert token not in json.dumps(mirror.status())
