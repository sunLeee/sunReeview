"""Spec tests for the folder rules and file formats of contract 4 and 5.

Test names carry the contract's T numbers (section 17). Covered here: T01, T03, T04, T05
and T06 at the file level, T17 and T18 at the path level (V01-V03), plus the transport
rules of ``course.json`` (5.1) and the decision table of ``roster.yml`` (5.2). Everything
runs on temporary folders; nothing touches the network.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import date
from pathlib import Path

import pytest

from sunreeview import ids
from sunreeview.store import contentrepo as cr
from sunreeview.store import gitattributes as ga
from sunreeview.store.profile import grant_consent

NTID = "k7m2pq4xw3ra"
FIELD = "1a2b3c4d"
DEVICE = "d-abcdefghijkl"
NOTE_PATH = re.compile(r"^decks/[a-z0-9][a-z0-9-]*/notes/[a-z2-7]{2}/[a-z2-7]{16}\.json$")


def make_repo(tmp_path: Path) -> cr.ContentRepo:
    root = tmp_path / "deck"
    root.mkdir()
    return cr.ContentRepo(root)


def file_set(repo: cr.RepoRoot) -> dict[str, bytes]:
    """Every file under the root as relative path to bytes."""
    out: dict[str, bytes] = {}
    for dirpath, _dirs, files in os.walk(repo.root):
        for name in files:
            path = Path(dirpath) / name
            out[path.relative_to(repo.root).as_posix()] = path.read_bytes()
    return out


def put(repo: cr.ContentRepo, guid: str, deck: str = "net", **kw: object) -> cr.PutResult:
    return repo.put_note(
        deck,
        guid=guid,
        notetype=kw.pop("notetype", NTID),  # type: ignore[arg-type]  # kwargs are test overrides, not checked by the type
        fields=kw.pop("fields", {FIELD: f"front of {guid!r}"}),  # type: ignore[arg-type]  # kwargs are test overrides, not checked by the type
        **kw,  # type: ignore[arg-type]  # kwargs are test overrides, not checked by the type
    )


# ---------------------------------------------------------------------------
# T01, T03: note paths and hostile guids
# ---------------------------------------------------------------------------


def test_T01_every_base91_character_gives_a_note_path_inside_its_shard(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    index = repo.scan_notes()
    for char in ids.BASE91_ALPHABET:
        result = put(repo, f"Qx{char}ab{char}", index=index)
        assert NOTE_PATH.match(result.relpath)
        assert ids.NOTE_ID_RE.fullmatch(result.note_id)
        assert result.relpath == f"decks/net/notes/{result.note_id[:2]}/{result.note_id}.json"
        assert (repo.root / result.relpath).is_file()
    assert repo.check_tree() == []
    assert len(index.paths) == len(ids.BASE91_ALPHABET)


@pytest.mark.parametrize("slug", ["nul", "AB"])
def test_T03_bad_or_reserved_deck_slugs_are_rejected(slug: str) -> None:
    with pytest.raises(cr.RepoPathError):
        cr.note_relpath(slug, ids.note_id("x"))


def test_T03_hostile_guids_stay_inside_the_repository(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    for guid in [
        "..",
        "/",
        "../../etc/passwd",
        "a/b",
        "\\",
        ".",
        "CON",
        "\x00",
        "é한",
        "a:b",
        "x" * 255,
    ]:
        result = put(repo, guid)
        path = (repo.root / result.relpath).resolve()
        assert repo.root in path.parents
        assert NOTE_PATH.match(result.relpath)
        assert not result.guid_replaced
    assert not (tmp_path / "etc").exists()
    assert repo.check_tree() == []


def test_T03_empty_oversized_and_invalid_guids_get_a_new_guid(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    for n, bad in enumerate(["", "a" * 256, "한" * 86, "\ud800"]):
        result = put(repo, bad, rand_u64=1000 + n)
        assert result.guid_replaced
        assert result.guid == ids.new_guid(1000 + n)
        note = repo.read_note(result.relpath)
        assert note.anki_guid == result.guid
        assert note.note_id == ids.note_id(result.guid)


# ---------------------------------------------------------------------------
# T04, T05, T06: file level
# ---------------------------------------------------------------------------


def test_T04_importing_the_same_notes_twice_gives_the_same_files(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    guids = [f"g{i}:/{i}" for i in range(20)] + ["AbC", "abc"]
    first = [put(repo, g, tags=["b", "a"], pos=i) for i, g in enumerate(guids)]
    snapshot = file_set(repo)
    second = [put(repo, g, tags=["b", "a"], pos=i) for i, g in enumerate(guids)]
    assert file_set(repo) == snapshot
    assert [r.note_id for r in first] == [r.note_id for r in second]
    assert all(r.created for r in first) and not any(r.created for r in second)


def test_T04_two_separate_repositories_get_identical_trees(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, b = cr.ContentRepo(tmp_path / "a"), cr.ContentRepo(tmp_path / "b")
    for repo in (a, b):
        for i in range(5):
            put(repo, f"guid-{i}", fields={FIELD: "x", "5e6f7a8b": "y\nz"})
    assert file_set(a) == file_set(b)


def collide_unsalted(raw: bytes) -> bytes:
    """Every unsalted input collides; salted inputs separate (see test_ids)."""
    if raw.count(b"\0") > 1:
        return hashlib.sha256(raw).digest()
    return b"\x07" * 32


def test_T05_injected_collision_gives_two_different_files(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    first = put(repo, "first", hash_fn=collide_unsalted)
    second = put(repo, "second", hash_fn=collide_unsalted)
    assert first.salt == 0 and second.salt == 1
    assert first.relpath != second.relpath
    assert (repo.root / first.relpath).is_file() and (repo.root / second.relpath).is_file()
    assert repo.read_note(first.relpath).anki_guid == "first"
    assert repo.read_note(second.relpath).anki_guid == "second"
    # Importing both again changes nothing.
    snapshot = file_set(repo)
    assert put(repo, "first", hash_fn=collide_unsalted).relpath == first.relpath
    assert put(repo, "second", hash_fn=collide_unsalted).relpath == second.relpath
    assert file_set(repo) == snapshot


def test_T06_moving_a_note_keeps_its_id_and_content(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    result = put(repo, "movable", tags=["t"], pos=7)
    before = (repo.root / result.relpath).read_bytes()
    new_rel = repo.move_note(result.note_id, "other-deck")
    assert new_rel == f"decks/other-deck/notes/{result.note_id[:2]}/{result.note_id}.json"
    assert not (repo.root / result.relpath).exists()
    assert (repo.root / new_rel).read_bytes() == before
    assert not (repo.root / result.relpath).parent.exists()  # empty shard folder removed
    index = repo.scan_notes()
    assert list(index.paths) == [result.note_id]
    key = ids.card_key(result.note_id, template_id="1a2b3c4d")
    assert ids.note_of_card_key(key) == result.note_id  # events keep pointing at the note
    # Importing it again finds the moved note and does not create a copy.
    again = put(repo, "movable", deck="net")
    assert not again.created and again.relpath == new_rel
    with pytest.raises(cr.RepoFormatError):
        repo.move_note("a" * 16, "net")


def test_T06_move_refuses_to_overwrite_and_same_deck_is_a_noop(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    result = put(repo, "m")
    assert repo.move_note(result.note_id, "net") == result.relpath
    repo.move_note(result.note_id, "b")
    index = repo.scan_notes()
    repo.write_bytes(cr.note_relpath("net", result.note_id), b"{}")
    with pytest.raises(cr.RepoFormatError):
        repo.move_note(result.note_id, "net", index=index)


# ---------------------------------------------------------------------------
# Path escape rules (4.2, V01, V03)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["a/../b", "e\u0301"])  # traversal; not NFC
def test_T03_unsafe_relative_paths_are_rejected(path: str) -> None:
    with pytest.raises(cr.RepoPathError) as info:
        cr.check_relpath(path)
    assert info.value.code == "E_PATH"


def test_T18_symlinked_folder_and_file_are_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.json").write_text("{}")
    (repo.root / "decks").symlink_to(outside, target_is_directory=True)
    with pytest.raises(cr.RepoPathError):
        repo.resolve("decks/net/deck.json")
    with pytest.raises(cr.RepoPathError):
        repo.write_bytes("decks/net/deck.json", b"{}")
    with pytest.raises(cr.RepoPathError):
        put(repo, "g")
    assert not (outside / "net").exists()
    assert any("symbolic link" in p for p in repo.check_tree())

    (repo.root / "decks").unlink()
    (repo.root / "aliases.json").symlink_to(outside / "secret.json")
    with pytest.raises(cr.RepoPathError):
        repo.aliases()
    with pytest.raises(cr.RepoPathError):
        repo.write_aliases(ids.Aliases.empty())
    assert (outside / "secret.json").read_text() == "{}"


def test_T18_symlink_note_file_is_a_tree_problem(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    result = put(repo, "real")
    link_id = "b" * 16
    link = repo.root / cr.note_relpath("net", link_id)
    link.parent.mkdir(parents=True)
    link.symlink_to(repo.root / result.relpath)
    problems = repo.check_tree()
    assert any(link_id in p and "symbolic link" in p for p in problems)
    with pytest.raises(cr.RepoPathError):
        repo.scan_notes()


# --- V01-V03 on a change set ---------------------------------------------------------

PROFILE_FILE = "learners/1234567/profile.json"
EVENT_FILE = f"learners/1234567/events/{DEVICE}/2026-12.jsonl"


def test_T18_changes_must_be_regular_files_in_the_learner_folder() -> None:
    assert cr.check_learner_change(PROFILE_FILE, "100644", author_id=1234567) == "profile"
    assert cr.check_learner_change(EVENT_FILE, "100644", author_id="1234567") == "event"
    part = "learners/1234567/events/i-abcdefghijkl/2026-12.p12.jsonl"
    assert cr.check_learner_change(part, "100644") == "event"
    for mode in ["120000", "160000", "100755", "040000", None, ""]:
        with pytest.raises(cr.RepoPathError) as info:
            cr.check_learner_change(EVENT_FILE, mode)  # type: ignore[arg-type]  # deliberately wrong mode values to test validation
        assert info.value.code == "E_PATH"


@pytest.mark.parametrize(
    "path", ["tools/validate/x.py", "learners/1234567/../7654321/profile.json"]
)
def test_T17_paths_outside_the_learner_folder_are_e_path(path: str) -> None:
    with pytest.raises(cr.RepoPathError) as info:
        cr.check_learner_change(path, "100644")
    assert info.value.code == "E_PATH"


def test_T17_another_learners_path_is_e_author() -> None:
    with pytest.raises(cr.RepoPathError) as info:
        cr.check_learner_change("learners/7654321/profile.json", "100644", author_id=1234567)
    assert info.value.code == "E_AUTHOR"
    with pytest.raises(cr.RepoPathError) as info:
        cr.check_learner_changes(
            [(PROFILE_FILE, "100644"), ("learners/7654321/profile.json", "100644")],
            author_id=1234567,
        )
    assert info.value.code == "E_AUTHOR"
    cr.check_learner_changes([(PROFILE_FILE, "100644"), (EVENT_FILE, "100644")], author_id=1234567)


# ---------------------------------------------------------------------------
# course.json (5.1)
# ---------------------------------------------------------------------------

CONTRACT_COURSE = {
    "format_version": 1,
    "course_id": "c7q2m4x5ab3k",
    "title": "예시 과정",
    "transport": "unset",
    "relay_url": None,
    "records_repo": None,
    "deck_repos": [
        {"url": "https://github.com/teacher/cs-basics.git", "visibility": "public", "ref": "main"}
    ],
    "enrollment_mode": "pending",
    "v_max": 1,
    "min_app": "0.1.0",
    "min_consent": "2026-12-a",
    "stale_days": 7,
    "merge_interval_s": 3600,
    "limits": {
        "line_bytes": 4096,
        "part_bytes": 524288,
        "profile_bytes": 4096,
        "devices": 32,
        "submit_lines": 10000,
        "submit_bytes": 4194304,
        "learner_bytes": 134217728,
        "pending_bytes": 262144,
        "ts_future_ms": 600000,
    },
    "retention": {"erasure_sla_days": None, "history_purge": "undecided"},
}


def course_with(**change: object) -> dict[str, object]:
    return {**CONTRACT_COURSE, **change}


def test_course_transport_rules() -> None:
    relay = cr.Course.from_dict(course_with(transport="relay", relay_url="https://relay.example/x"))
    assert relay.relay_url == "https://relay.example/x"
    pr = cr.Course.from_dict(course_with(transport="pr", records_repo="owner/records"))
    assert pr.records_repo == "owner/records"
    bad: list[dict[str, object]] = [
        course_with(transport="relay"),
        course_with(transport="relay", relay_url="https://r.example", records_repo="o/r"),
        course_with(transport="relay", relay_url="http://r.example"),
        course_with(transport="relay", relay_url="https://user:pw@r.example"),
        course_with(transport="pr"),
        course_with(transport="pr", records_repo="o/r", relay_url="https://r.example"),
        course_with(transport="pr", records_repo="owner/../x"),
        course_with(transport="pr", records_repo="noslash"),
        course_with(transport="unset", relay_url="https://r.example"),
        course_with(transport="unset", records_repo="o/r"),
        course_with(transport="both"),
    ]
    for data in bad:
        with pytest.raises(cr.RepoFormatError):
            cr.Course.from_dict(data)


# ---------------------------------------------------------------------------
# roster.yml (5.2)
# ---------------------------------------------------------------------------

CONTRACT_ROSTER = """format_version: 1
learners:
  - github_id: 1234567
    enrolled: 2026-12-17
    status: active        # active, paused, erased
  - github_id: 7654321
    enrolled: 2026-12-18
    status: erased
    erased_at: 2026-12-20
"""


def test_roster_decision_follows_the_5_2_table() -> None:
    roster = cr.Roster.loads(CONTRACT_ROSTER).with_status(
        55, "paused", on=date(2026, 1, 1), enrolled=date(2026, 1, 1)
    )
    assert cr.roster_decision(roster, "pending", 1234567) == cr.RosterDecision("merge")
    assert cr.roster_decision(roster, "closed", 1234567) == cr.RosterDecision("merge")
    assert cr.roster_decision(roster, "pending", 9) == cr.RosterDecision("hold")
    assert cr.roster_decision(roster, "closed", 9) == cr.RosterDecision("reject", "E_ROSTER")
    assert cr.roster_decision(roster, "pending", 55) == cr.RosterDecision("reject", "E_ROSTER")
    assert cr.roster_decision(roster, "closed", 7654321) == cr.RosterDecision("reject", "E_ERASED")
    assert cr.roster_decision(roster, "pending", "7654321") == cr.RosterDecision(
        "reject", "E_ERASED"
    )
    with pytest.raises(cr.RepoFormatError):
        cr.roster_decision(roster, "bogus", 9)


# ---------------------------------------------------------------------------
# Records repository folder
# ---------------------------------------------------------------------------


def make_records(tmp_path: Path) -> cr.RecordsRepo:
    root = tmp_path / "records"
    root.mkdir()
    repo = cr.RecordsRepo(root)
    repo.write_bytes("course.json", cr.Course.from_dict(CONTRACT_COURSE).dumps().encode())
    repo.write_bytes("roster.yml", CONTRACT_ROSTER.encode())
    repo.write_bytes(".gitattributes", ga.RECORDS_GITATTRIBUTES.encode())
    return repo


def test_records_repo_reads_course_roster_profile_and_layout(tmp_path: Path) -> None:
    repo = make_records(tmp_path)
    assert repo.course().course_id == "c7q2m4x5ab3k"
    assert repo.roster().status(1234567) == "active"
    assert repo.check_gitattributes() == []
    assert repo.profile(1234567) is None
    profile = grant_consent(1234567, "octocat", "2026-12-17T01:24:10Z", version="2026-12-a")
    repo.write_bytes(cr.profile_relpath(1234567), profile.to_bytes())
    assert repo.profile(1234567) == profile
    other = "d-aaaaaaaaaaaa"
    for device in (DEVICE, other):
        for name in ("2026-12.p2.jsonl", "2026-12.jsonl", "2026-11.jsonl", "2026-12.p10.jsonl"):
            repo.write_bytes(f"learners/1234567/events/{device}/{name}", b"")
    assert repo.device_ids(1234567) == [other, DEVICE]
    assert repo.event_files(1234567, DEVICE) == [
        "2026-11.jsonl",
        "2026-12.jsonl",
        "2026-12.p2.jsonl",
        "2026-12.p10.jsonl",
    ]
    assert repo.device_ids(7) == []
