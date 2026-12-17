"""Spec tests for the folder rules and file formats of contract 4 and 5.

Test names carry the contract's T numbers (section 17). Covered here: T01, T03, T04, T05
and T06 at the file level, T17 and T18 at the path level (V01-V03), plus the formats of
``aliases.json`` (4.4), ``.gitattributes`` (4.5), ``course.json`` (5.1) and ``roster.yml``
(5.2). Everything runs on temporary folders; nothing touches the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import unicodedata
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sunreeview import ids
from sunreeview.events import DEFAULT_LIMITS
from sunreeview.store import contentrepo as cr
from sunreeview.store import gitattributes as ga
from sunreeview.store.profile import grant_consent

HYP = settings(derandomize=True, database=None, max_examples=200, deadline=None)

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
        notetype=kw.pop("notetype", NTID),  # type: ignore[arg-type]
        fields=kw.pop("fields", {FIELD: f"front of {guid!r}"}),  # type: ignore[arg-type]
        **kw,  # type: ignore[arg-type]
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


def test_T01_note_relpath_matches_ids_module_and_uses_note_id_only() -> None:
    nid = ids.note_id("Qx:/ab.C<d>")
    assert cr.note_relpath("net-basics", nid) == ids.note_relpath("net-basics", nid)
    assert cr.parse_note_relpath(cr.note_relpath("net-basics", nid)) == ("net-basics", nid)
    for bad in ["../" + nid, nid.upper(), nid[:15], "Qx:/ab.C<d>"]:
        with pytest.raises(cr.RepoPathError):
            cr.note_relpath("net", bad)


@pytest.mark.parametrize(
    "slug", ["con", "nul", "com1", "lpt9", "AB", "-a", "a/b", "..", "", "a" * 64]
)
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


def test_T03_note_file_stores_the_guid_only_in_anki_guid(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    guid = "Qx:/ab.C<d>"
    result = put(repo, guid)
    assert guid not in result.relpath
    note = repo.read_note(result.relpath)
    assert note.anki_guid == guid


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


def test_T05_same_guid_with_another_notetype_gets_a_new_salted_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    a = put(repo, "same", notetype=NTID)
    b = put(repo, "same", notetype="m5xk2r7tq3ab")
    assert a.note_id != b.note_id and b.salt == 1 and b.created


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


def test_note_id_in_two_decks_is_a_problem(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    result = put(repo, "dup")
    copy = cr.note_relpath("zzz", result.note_id)
    repo.write_bytes(copy, repo.read_bytes(result.relpath))
    with pytest.raises(cr.RepoFormatError):
        repo.scan_notes()
    assert any("also exists" in p for p in repo.check_tree())


def test_update_rewrites_in_place_only_when_asked(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    a = put(repo, "u", fields={FIELD: "old"})
    put(repo, "u", fields={FIELD: "new"})
    assert repo.read_note(a.relpath).fields[FIELD] == "old"
    put(repo, "u", fields={FIELD: "new"}, update=True)
    assert repo.read_note(a.relpath).fields[FIELD] == "new"


# ---------------------------------------------------------------------------
# note file format (4.3)
# ---------------------------------------------------------------------------

CONTRACT_NOTE = {
    "format_version": 1,
    "note_id": "e4ajq7ngxz5k2mrw",
    "anki_guid": "Qx:/ab.C<d>",
    "notetype": "k7m2pq4xw3ra",
    "pos": 1024,
    "fields": {
        "1a2b3c4d": "TCP 3-way handshake의 첫 번째 패킷은?",
        "5e6f7a8b": "SYN",
    },
    "tags": ["network", "tcp"],
}

CONTRACT_NOTE_TEXT = """{
  "anki_guid": "Qx:/ab.C<d>",
  "fields": {
    "1a2b3c4d": "TCP 3-way handshake의 첫 번째 패킷은?",
    "5e6f7a8b": "SYN"
  },
  "format_version": 1,
  "note_id": "e4ajq7ngxz5k2mrw",
  "notetype": "k7m2pq4xw3ra",
  "pos": 1024,
  "tags": ["network", "tcp"]
}
"""


def test_note_example_round_trips_to_the_canonical_text() -> None:
    note = cr.Note.from_dict(CONTRACT_NOTE)
    assert note.dumps() == CONTRACT_NOTE_TEXT
    assert cr.Note.loads(CONTRACT_NOTE_TEXT) == note
    assert json.loads(note.dumps()) == CONTRACT_NOTE


def test_note_newlines_are_escaped_on_one_line() -> None:
    note = cr.Note.from_dict({**CONTRACT_NOTE, "fields": {FIELD: "a\nb\r\nc"}, "tags": []})
    text = note.dumps()
    assert '"1a2b3c4d": "a\\nb\\r\\nc"' in text
    assert cr.Note.loads(text).fields[FIELD] == "a\nb\r\nc"


@pytest.mark.parametrize(
    "change",
    [
        {"extra": 1},
        {"evidence": "x"},
        {"note_id": "ABC"},
        {"anki_guid": ""},
        {"notetype": "bad"},
        {"pos": -1},
        {"pos": True},
        {"fields": {"XYZ": "a"}},
        {"fields": {FIELD: 3}},
        {"tags": ["has space"]},
        {"tags": [""]},
        {"format_version": 2},
        {"format_version": True},
    ],
)
def test_note_rejects_bad_content(change: dict[str, object]) -> None:
    with pytest.raises(cr.RepoFormatError):
        cr.Note.from_dict({**CONTRACT_NOTE, **change})


def test_note_rejects_duplicate_keys_and_nan() -> None:
    with pytest.raises(cr.RepoFormatError):
        cr.Note.loads('{"pos": 1, "pos": 2}')
    with pytest.raises(cr.RepoFormatError):
        cr.Note.loads('{"pos": NaN}')
    with pytest.raises(cr.RepoFormatError):
        cr.Note.loads(b"\xef\xbb\xbf{}")


# ---------------------------------------------------------------------------
# Path escape rules (4.2, V01, V03)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/etc/passwd",
        "\\windows\\x",
        "C:/x",
        "a/../b",
        "..",
        "../x",
        "a/./b",
        "a//b",
        "a/",
        "a\\b",
        "a\x00b",
        "a\nb",
        "con",
        "decks/NUL.json",
        "a/com3.txt",
        "name.",
        "name ",
        "a:b",
        "a*b",
        "a|b",
        "e\u0301",  # not NFC
        "x" * 256,
    ],
)
def test_T03_unsafe_relative_paths_are_rejected(path: str) -> None:
    with pytest.raises(cr.RepoPathError) as info:
        cr.check_relpath(path)
    assert info.value.code == "E_PATH"


def test_safe_relative_paths_are_accepted() -> None:
    assert cr.check_relpath("decks/net/notes/ab/abcdefghijklmnop.json")[0] == "decks"
    assert cr.check_relpath("media/\ud55c\uae00.png") == ("media", "\ud55c\uae00.png")
    assert not cr.is_reserved_name("console")
    assert cr.is_reserved_name("COM1.txt")


@pytest.mark.parametrize(
    "path",
    [
        ".git",
        ".GIT",
        ".Git/config",
        "a/.git/config",
        "a/.GIT/config",
        "media/.git",
        "git~1",
        "GIT~1/x",
        ".g\u200cit/config",  # an invisible format character inside the name
        "nul .txt",  # Windows drops the space before the dot
        "COM\u00b9.txt",
        "com\u00b2.png",
        "LPT\u00b3",
        "com0.png",
        "lpt0",
    ],
)
def test_names_that_git_or_windows_treat_specially_are_rejected(path: str) -> None:
    with pytest.raises(cr.RepoPathError) as info:
        cr.check_relpath(path)
    assert info.value.code == "E_PATH"


def test_names_that_only_look_like_git_or_device_names_are_fine() -> None:
    assert cr.check_relpath("a/.gitignore") == ("a", ".gitignore")
    assert cr.check_relpath("a/git") == ("a", "git")
    assert cr.check_relpath("a/digit~1.png")[1] == "digit~1.png"
    assert not cr.is_git_name(".gitattributes") and cr.is_git_name(".GIT")
    assert not cr.is_reserved_name("com10.txt") and not cr.is_reserved_name("nul-x.txt")


def test_media_names_that_git_would_refuse_are_rejected_not_stored() -> None:
    for name in (".git", ".GIT", "git~1", ".g\u200cit"):
        with pytest.raises(cr.RepoPathError):
            cr.normalize_media_name(name)
        with pytest.raises(cr.RepoPathError):
            cr.plan_media_names([(name, b"x")])
    # A name Windows reserves is kept but gets the content suffix, so it is a legal file.
    plan = cr.plan_media_names([("nul .txt", b"x"), ("COM\u00b2.png", b"y")])
    for stored in plan.values():
        assert not cr.is_reserved_name(stored)
        cr.media_relpath(stored)


def test_a_repo_root_never_writes_below_dot_git(tmp_path: Path) -> None:
    root = cr.RepoRoot(tmp_path)
    for rel in (".git/hooks/pre-commit", ".GIT/config", "decks/x/.git/y"):
        with pytest.raises(cr.RepoPathError):
            root.write_bytes(rel, b"#!/bin/sh\n")
    assert list(tmp_path.iterdir()) == []


def test_plan_media_names_runs_in_linear_time_and_refuses_two_contents_for_one_name() -> None:
    import time

    items = [(f"file{i}.png", str(i).encode()) for i in range(30_000)]
    started = time.monotonic()
    plan = cr.plan_media_names(items)
    assert time.monotonic() - started < 5  # 8000 files took 4.7 s when it was quadratic
    assert len(plan) == 30_000 and plan["file7.png"] == "file7.png"
    with pytest.raises(cr.RepoPathError):
        cr.plan_media_names([("a.png", b"1"), ("a.png", b"2")])
    assert cr.plan_media_names([("a.png", b"1"), ("a.png", b"1")]) == {"a.png": "a.png"}


@HYP
@given(st.text(max_size=40))
def test_property_accepted_paths_never_escape(path: str) -> None:
    try:
        parts = cr.check_relpath(path)
    except cr.RepoPathError:
        return
    assert ".." not in parts and "." not in parts and "" not in parts
    assert not path.startswith("/") and "\\" not in path
    assert unicodedata.is_normalized("NFC", path)


def test_resolve_keeps_every_path_inside_the_root(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    rng = random.Random(20261217)
    alphabet = ["a", "b", "..", ".", "", "/", "\\", ":", "con", "x.json"]
    for _ in range(300):
        rel = "/".join(rng.choice(alphabet) for _ in range(rng.randint(1, 5)))
        try:
            path = repo.resolve(rel)
        except cr.RepoPathError:
            continue
        assert repo.root == path or repo.root in path.parents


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


def test_case_collision_on_disk_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo.root / "decks").mkdir()
    (repo.root / "decks" / "Net").mkdir()
    with pytest.raises(cr.RepoPathError):
        repo.resolve("decks/net/deck.json")
    with pytest.raises(cr.RepoPathError):
        put(repo, "g", deck="net")


def test_case_collisions_between_paths_are_found() -> None:
    assert cr.find_case_collisions(["a/b.json", "A/B.json"]) == [("A/B.json", "a/b.json")]
    assert cr.find_case_collisions(["media/x.png", "media/X.PNG", "media/y.png"]) == [
        ("media/X.PNG", "media/x.png")
    ]
    # A file and a folder with the same name (ignoring case).
    assert cr.find_case_collisions(["a/b", "A/b/c"]) != []
    assert cr.find_case_collisions(["a/b", "a/c"]) == []
    # NFC and NFD spellings are the same name on macOS.
    nfd = unicodedata.normalize("NFD", "\u00e9.png")
    assert cr.find_case_collisions(["media/\u00e9.png", f"media/{nfd}"]) != []
    with pytest.raises(cr.RepoPathError):
        cr.check_no_case_collisions(["x", "X"])


def test_check_tree_reports_case_collisions_and_bad_names(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo.root / "media").mkdir()
    (repo.root / "media" / "Mixed.PNG").write_bytes(b"1")
    (repo.root / "con.txt").write_bytes(b"1")
    (repo.root / ".git").mkdir()
    (repo.root / ".git" / "HEAD").write_text("ref")
    problems = repo.check_tree()
    assert any("media/Mixed.PNG" in p for p in problems)
    assert any("con.txt" in p and "reserved" in p for p in problems)
    assert not any(".git" in p for p in problems)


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
            cr.check_learner_change(EVENT_FILE, mode)  # type: ignore[arg-type]
        assert info.value.code == "E_PATH"


@pytest.mark.parametrize(
    "path",
    [
        "course.json",
        "roster.yml",
        ".github/workflows/x.yml",
        "tools/validate/x.py",
        ".gitattributes",
        "erasure-log/1234567.json",
        "learners/1234567/other.json",
        "learners/1234567/events/d-abcdefghijkl/2026-12.jsonl.bak",
        "learners/1234567/events/d-abcdefghijkl/2026-13.jsonl",
        "learners/1234567/events/d-abcdefghijkl/2026-12.p1.jsonl",
        "learners/1234567/events/d-abcdefghijkl/2026-12.p100.jsonl",
        "learners/1234567/events/D-ABCDEFGHIJKL/2026-12.jsonl",
        "learners/01234567/profile.json",
        "learners/1234567/../7654321/profile.json",
        "learners/1234567/events/d-abcdefghijkl/../../../profile.json",
        "/learners/1234567/profile.json",
    ],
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
# Path builders
# ---------------------------------------------------------------------------


def test_records_and_deck_path_builders() -> None:
    assert cr.learner_relpath(1234567) == "learners/1234567"
    assert cr.profile_relpath("1234567") == PROFILE_FILE
    assert cr.event_file_relpath(1234567, DEVICE, 2026, 12) == EVENT_FILE
    assert cr.event_file_relpath(1234567, DEVICE, 2026, 12, 2).endswith("2026-12.p2.jsonl")
    for bad in [
        lambda: cr.learner_relpath("0"),
        lambda: cr.learner_relpath("../1"),
        lambda: cr.device_dir_relpath(1, "x-abcdefghijkl"),
        lambda: cr.event_file_relpath(1, DEVICE, 2026, 13),
        lambda: cr.event_file_relpath(1, DEVICE, 2026, 1, 100),
    ]:
        with pytest.raises(cr.RepoPathError):
            bad()
    assert cr.deck_json_relpath("net") == "decks/net/deck.json"
    assert cr.preset_relpath("a" * 12) == f"presets/{'a' * 12}.json"
    assert cr.notetype_relpath(NTID, "style.css") == f"notetypes/{NTID}/style.css"
    assert cr.template_relpath(NTID, "1a2b3c4d", "browser_back.html").endswith(
        "templates/1a2b3c4d/browser_back.html"
    )
    for bad in [
        lambda: cr.preset_relpath("short"),
        lambda: cr.notetype_relpath(NTID, "x.json"),
        lambda: cr.template_relpath(NTID, "XYZ", "front.html"),
        lambda: cr.template_relpath(NTID, "1a2b3c4d", "../front.html"),
    ]:
        with pytest.raises(cr.RepoPathError):
            bad()


def test_media_names_are_nfc_lowercase_and_collisions_get_a_hash_suffix() -> None:
    assert cr.normalize_media_name("Cat.PNG") == "cat.png"
    assert cr.normalize_media_name(unicodedata.normalize("NFD", "\u00c9.png")) == "\u00e9.png"
    for bad in ["", "a/b.png", "..", "a:b.png", "a\x00.png", "x."]:
        with pytest.raises(cr.RepoPathError):
            cr.normalize_media_name(bad)
    plan = cr.plan_media_names([("Cat.png", b"one"), ("cat.PNG", b"two"), ("dog.png", b"d")])
    sha = lambda b: hashlib.sha1(b).hexdigest()[:8]  # noqa: E731
    assert plan["Cat.png"] == f"cat-{sha(b'one')}.png"
    assert plan["cat.PNG"] == f"cat-{sha(b'two')}.png"
    assert plan["dog.png"] == "dog.png"
    # The result does not depend on the order of the items.
    reverse = cr.plan_media_names([("dog.png", b"d"), ("cat.PNG", b"two"), ("Cat.png", b"one")])
    assert reverse == plan
    # The same name with the same content is one file.
    same = cr.plan_media_names([("A.png", b"x"), ("a.png", b"x")])
    assert same["A.png"] == same["a.png"] == "a.png"
    long_name = "a" * 150 + ".png"
    stored = cr.plan_media_names([(long_name, b"x")])[long_name]
    assert len(stored.encode()) <= cr.MEDIA_NAME_MAX_BYTES and stored.endswith(".png")
    assert cr.plan_media_names([("aux.png", b"x")])["aux.png"].startswith("aux-")
    assert cr.media_relpath("cat.png") == "media/cat.png"
    for bad in ["Cat.png", "a" * 121, "../x"]:
        with pytest.raises(cr.RepoPathError):
            cr.media_relpath(bad)


def test_plan_media_names_uses_the_fold_of_the_collision_check() -> None:
    """CI-52: ``str.lower`` keeps ``\u00df`` but casefold maps it to ``ss``. One rule for both."""
    sha = lambda b: hashlib.sha1(b).hexdigest()[:8]  # noqa: E731
    assert "\u00df.png".lower() != "ss.png" and "\u00df.png".casefold() == "ss.png"
    # Different content: both get the suffix, so neither stored name folds to the other.
    plan = cr.plan_media_names([("\u00df.png", b"one"), ("ss.png", b"two")])
    assert plan == {"\u00df.png": f"\u00df-{sha(b'one')}.png", "ss.png": f"ss-{sha(b'two')}.png"}
    assert cr.find_case_collisions(f"media/{v}" for v in plan.values()) == []
    assert cr.plan_media_names([("ss.png", b"two"), ("\u00df.png", b"one")]) == plan
    # Same content: one file, named by the smallest normalised name, in any input order.
    for items in (
        [("\u00df.png", b"x"), ("ss.png", b"x")],
        [("ss.png", b"x"), ("\u00df.png", b"x")],
        [("SS.PNG", b"x"), ("\u1e9e.png", b"x")],
    ):
        one = cr.plan_media_names(items)
        assert set(one.values()) == {"ss.png"}, one
    # Three names in one group: the same content shares the stored name after the suffix.
    three = cr.plan_media_names([("\u00df.png", b"x"), ("ss.png", b"x"), ("SS.png", b"y")])
    assert three["\u00df.png"] == three["ss.png"] == f"ss-{sha(b'x')}.png"
    assert three["SS.png"] == f"ss-{sha(b'y')}.png"
    assert cr.find_case_collisions(f"media/{v}" for v in set(three.values())) == []
    # Every plan is a legal tree: check_tree-style collision check finds nothing.
    for stored in (plan, three):
        cr.check_no_case_collisions(f"media/{v}" for v in set(stored.values()))


def test_plan_media_names_never_returns_two_names_that_fold_together() -> None:
    names = ["a.png", "A.PNG", "\u00df.png", "SS.png", "\u03c3.txt", "\u03a3.txt", "\u03c2.txt"]
    for payload in ({}, {n: n.encode() for n in names}):
        items = [(n, payload.get(n, b"same")) for n in names]
        plan = cr.plan_media_names(items)
        assert cr.plan_media_names(list(reversed(items))) == plan
        cr.check_no_case_collisions(f"media/{v}" for v in set(plan.values()))


# ---------------------------------------------------------------------------
# aliases.json (4.4)
# ---------------------------------------------------------------------------

NOTE_A = "e4ajq7ngxz5k2mrw"


def test_aliases_are_read_from_disk_and_applied(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    assert repo.aliases() == ids.Aliases.empty()
    text = json.dumps(
        {
            "format_version": 1,
            "cards": {f"{NOTE_A}-c2": f"{NOTE_A}-c3"},
            "notes": {"old5note5id5xxxx": NOTE_A},
        }
    )
    repo.write_bytes("aliases.json", text.encode())
    resolved = repo.resolve_cards(
        [f"{NOTE_A}-c2", f"{NOTE_A}-c1", "old5note5id5xxxx-c2", "old5note5id5xxxx-t1a2b3c4d"]
    )
    assert resolved == {
        f"{NOTE_A}-c2": f"{NOTE_A}-c3",
        f"{NOTE_A}-c1": f"{NOTE_A}-c1",
        "old5note5id5xxxx-c2": f"{NOTE_A}-c3",
        "old5note5id5xxxx-t1a2b3c4d": f"{NOTE_A}-t1a2b3c4d",
    }


def test_aliases_write_is_deterministic_and_checked(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    aliases = ids.Aliases(cards={f"{NOTE_A}-c2": f"{NOTE_A}-c3"})
    repo.write_aliases(aliases)
    first = (repo.root / "aliases.json").read_bytes()
    repo.write_aliases(aliases)
    assert (repo.root / "aliases.json").read_bytes() == first
    assert repo.aliases() == aliases
    assert first.endswith(b"\n") and b"\r" not in first


def test_aliases_cycle_and_deep_chains_are_errors(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    a, b = f"{NOTE_A}-c1", f"{NOTE_A}-c2"
    bad = json.dumps({"format_version": 1, "cards": {a: b, b: a}})
    repo.write_bytes("aliases.json", bad.encode())
    with pytest.raises(ids.AliasError):
        repo.aliases()
    chain = {f"{NOTE_A}-c{i}": f"{NOTE_A}-c{i + 1}" for i in range(1, 11)}
    repo.write_bytes("aliases.json", json.dumps({"format_version": 1, "cards": chain}).encode())
    with pytest.raises(ids.AliasError):
        repo.aliases()


# ---------------------------------------------------------------------------
# .gitattributes (4.5, 9.7)
# ---------------------------------------------------------------------------


def test_gitattributes_constant_is_exactly_the_contract_text() -> None:
    assert ga.RECORDS_GITATTRIBUTES == "* -text\nlearners/**/*.jsonl merge=binary\n"
    assert ga.check_gitattributes(ga.RECORDS_GITATTRIBUTES) == []
    assert ga.check_gitattributes(ga.RECORDS_GITATTRIBUTES.encode()) == []
    ga.require_valid_gitattributes(ga.RECORDS_GITATTRIBUTES)
    assert "union" not in ga.RECORDS_GITATTRIBUTES


@pytest.mark.parametrize(
    "content",
    [
        "",
        "* -text\n",
        "learners/**/*.jsonl merge=binary\n",
        "* text\nlearners/**/*.jsonl merge=binary\n",
        "* text=auto\nlearners/**/*.jsonl merge=binary\n",
        "* -text\nlearners/**/*.jsonl merge=union\n",
        "* -text\nlearners/**/*.jsonl merge=binary merge=union\n",
        "* -text\nlearners/**/*.jsonl -merge\n",
        "* -text\nlearners/**/*.jsonl\n",
        "learners/**/*.jsonl merge=binary\n* -text\n",
        "* -text\nlearners/**/*.jsonl merge=binary\n*.jsonl text eol=crlf\n",
        "* -text\nlearners/**/*.jsonl merge=binary\n*.jsonl merge=union\n",
        "* -text\nlearners/**/*.jsonl merge=binary\n*.json binary\n",
        "* -text\nlearners/**/*.jsonl merge=binary\n[attr]x text\n",
        "* -text\r\nlearners/**/*.jsonl merge=binary\r\n",
        "* -text\nlearners/**/*.jsonl merge=binary",
        "* -text\n* -text\nlearners/**/*.jsonl merge=binary\n",
        "* -text -diff\nlearners/**/*.jsonl merge=binary\n",
    ],
)
def test_gitattributes_that_break_the_contract_are_reported(content: str) -> None:
    assert ga.check_gitattributes(content) != []
    with pytest.raises(ga.GitattributesError):
        ga.require_valid_gitattributes(content)


def test_gitattributes_harmless_comments_and_other_rules_are_allowed() -> None:
    content = (
        "# records repository\n* -text\n\nlearners/**/*.jsonl merge=binary\n"
        "*.md linguist-documentation\n"
    )
    assert ga.check_gitattributes(content) == []
    assert ga.check_gitattributes(b"\xef\xbb\xbf* -text\n") != []
    assert ga.check_gitattributes(b"\xff\xfe") != []


def test_gitattributes_file_check(tmp_path: Path) -> None:
    assert ga.check_gitattributes_file(tmp_path) != []  # missing
    (tmp_path / ".gitattributes").write_text(ga.RECORDS_GITATTRIBUTES)
    assert ga.check_gitattributes_file(tmp_path) == []
    (tmp_path / ".gitattributes").unlink()
    target = tmp_path / "other"
    target.write_text(ga.RECORDS_GITATTRIBUTES)
    (tmp_path / ".gitattributes").symlink_to(target)
    assert ga.check_gitattributes_file(tmp_path) != []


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


def test_course_example_parses_and_round_trips() -> None:
    course = cr.Course.from_dict(CONTRACT_COURSE)
    assert course.course_id == "c7q2m4x5ab3k" and course.transport == "unset"
    assert course.deck_repos[0].visibility == "public"
    assert course.min_consent == "2026-12-a" and course.v_max == 1
    assert json.loads(course.dumps()) == CONTRACT_COURSE
    assert cr.Course.loads(course.dumps()) == course
    assert course.dumps() == cr.Course.loads(course.dumps()).dumps()


def test_course_limits_default_to_the_contract_table() -> None:
    course = cr.Course.from_dict(CONTRACT_COURSE)
    assert course.limits == cr.CourseLimits()
    assert course.limits.to_event_limits() == DEFAULT_LIMITS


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


@pytest.mark.parametrize(
    "change",
    [
        {"format_version": 2},
        {"format_version": True},
        {"course_id": "C7Q2M4X5AB3K"},
        {"course_id": "short"},
        {"title": ""},
        {"title": 5},
        {"enrollment_mode": "open"},
        {"v_max": 0},
        {"v_max": True},
        {"v_max": "1"},
        {"min_app": "0.1"},
        {"min_consent": "2026-12"},
        {"min_consent": "2026-12-A"},
        {"stale_days": 0},
        {"merge_interval_s": -1},
        {"deck_repos": "x"},
        {"deck_repos": [{"url": "http://x/y.git", "visibility": "public", "ref": "main"}]},
        {"deck_repos": [{"url": "https://x/y.git", "visibility": "secret", "ref": "main"}]},
        {"deck_repos": [{"url": "https://x/y.git", "visibility": "public", "ref": "../x"}]},
        {"deck_repos": [{"url": "https://x/y.git", "visibility": "public"}]},
        {"deck_repos": [{"url": "https://x/y.git", "visibility": "public", "ref": "m", "x": 1}]},
        {"limits": {**CONTRACT_COURSE["limits"], "line_bytes": 0}},  # type: ignore[dict-item]
        {"limits": {"line_bytes": 4096}},
        {"retention": {"erasure_sla_days": 0, "history_purge": "undecided"}},
        {"retention": {"erasure_sla_days": None, "history_purge": "Undecided"}},
        {"unknown_key": 1},
    ],
)
def test_course_rejects_bad_values(change: dict[str, object]) -> None:
    with pytest.raises(cr.RepoFormatError):
        cr.Course.from_dict(course_with(**change))


def test_course_format_mismatch_is_e_format_and_missing_keys_fail() -> None:
    with pytest.raises(cr.RepoFormatError) as info:
        cr.Course.from_dict(course_with(format_version=2))
    assert info.value.code == "E_FORMAT"
    data = dict(CONTRACT_COURSE)
    del data["limits"]
    with pytest.raises(cr.RepoFormatError):
        cr.Course.from_dict(data)
    # A newer operator may add keys; a lenient reader ignores them (14.2).
    cr.Course.from_dict(course_with(future_key=1), strict=False)


def test_course_check_versions_v14() -> None:
    course = cr.Course.from_dict(CONTRACT_COURSE)
    course.check_versions(1, 1)
    with pytest.raises(cr.RepoFormatError) as info:
        course.check_versions(2, 1)
    assert info.value.code == "E_FORMAT"
    with pytest.raises(cr.RepoFormatError):
        course.check_versions(1, 2)


def test_course_loads_rejects_duplicate_keys_nan_and_bom() -> None:
    text = json.dumps(CONTRACT_COURSE)
    with pytest.raises(cr.RepoFormatError):
        cr.Course.loads(text.replace('"v_max": 1', '"v_max": 1, "v_max": 1'))
    with pytest.raises(cr.RepoFormatError):
        cr.Course.loads(text.replace('"v_max": 1', '"v_max": NaN'))
    with pytest.raises(cr.RepoFormatError):
        cr.Course.loads(b"\xef\xbb\xbf" + text.encode())
    with pytest.raises(cr.RepoFormatError):
        cr.Course.loads("[]")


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


def test_roster_example_parses() -> None:
    roster = cr.Roster.loads(CONTRACT_ROSTER)
    assert [e.github_id for e in roster.learners] == [1234567, 7654321]
    assert roster.get("1234567") == cr.RosterEntry(1234567, date(2026, 12, 17), "active")
    assert roster.get(7654321) == cr.RosterEntry(
        7654321, date(2026, 12, 18), "erased", date(2026, 12, 20)
    )
    assert roster.status(1) is None
    assert cr.Roster.loads(CONTRACT_ROSTER.encode()) == roster


def test_roster_dumps_round_trip_and_canonical_form() -> None:
    roster = cr.Roster.loads(CONTRACT_ROSTER)
    text = roster.dumps()
    assert cr.Roster.loads(text) == roster
    assert "#" not in text and text.endswith("\n")
    assert cr.Roster().dumps() == "format_version: 1\nlearners: []\n"
    assert cr.Roster.loads(cr.Roster().dumps()) == cr.Roster()
    assert cr.Roster.loads("format_version: 1\nlearners:\n") == cr.Roster()


def test_roster_accepts_comments_blank_lines_and_flush_list() -> None:
    text = """# operator file
format_version: 1   # contract version

learners:
- github_id: 5
  enrolled: 2026-01-01
  status: paused
- github_id: 6
  status: active
  enrolled: 2026-01-02
"""
    roster = cr.Roster.loads(text)
    assert roster.status(5) == "paused" and roster.status(6) == "active"


HEAD = "format_version: 1\nlearners:\n"
ITEM = "  - github_id: 1\n    enrolled: 2026-12-17\n    status: active\n"
BAD_ROSTERS = [
    "",
    "learners: []\n",
    "format_version: 1\n",
    "format_version: 2\nlearners: []\n",
    "format_version: 1\nformat_version: 1\nlearners: []\n",
    "format_version: 1\nlearners: []\nlearners: []\n",
    "format_version: 1\nlearners: [a]\n",
    "format_version: 1\nlearners: {}\n",
    "format_version: 1\nextra: 1\nlearners: []\n",
    "---\nformat_version: 1\nlearners: []\n",
    "format_version: 1\r\nlearners: []\r\n",
    HEAD + "\t- github_id: 1\n",
    HEAD + "  - github_id: 1\n",  # missing keys
    HEAD + ITEM.replace("github_id: 1", "github_id: 0"),
    HEAD + ITEM.replace("github_id: 1", "github_id: 01"),
    HEAD + ITEM.replace("github_id: 1", "github_id: '1'"),
    HEAD + ITEM.replace("2026-12-17", "2026-02-30"),
    HEAD + ITEM.replace("2026-12-17", "20261217"),
    HEAD + ITEM.replace("status: active", "status: Active"),
    HEAD + ITEM.replace("status: active", "status: gone"),
    HEAD + ITEM + "    note: hi\n",
    HEAD + ITEM + "    status: paused\n",
    HEAD + ITEM + ITEM.replace("active", "paused"),  # same github_id twice
    HEAD + ITEM.replace("    enrolled", "   enrolled"),
    HEAD + ITEM.replace("    enrolled", "      enrolled"),
    HEAD + ITEM + " - github_id: 2\n",
    HEAD + ITEM.replace("- github", "-  github"),
    HEAD + ITEM.replace("2026-12-17", "&a 2026-12-17"),
    "  format_version: 1\nlearners: []\n",
    "format_version: 1\n  learners: []\n",
]


@pytest.mark.parametrize("text", BAD_ROSTERS)
def test_roster_outside_the_subset_is_rejected(text: str) -> None:
    with pytest.raises(cr.RepoFormatError):
        cr.Roster.loads(text)


def test_roster_format_version_mismatch_is_e_format() -> None:
    with pytest.raises(cr.RepoFormatError) as info:
        cr.Roster.loads("format_version: 2\nlearners: []\n")
    assert info.value.code == "E_FORMAT"


@HYP
@given(st.text(max_size=200))
def test_property_roster_loads_only_raises_repo_format_error(text: str) -> None:
    try:
        roster = cr.Roster.loads(text)
    except cr.RepoFormatError:
        return
    assert cr.Roster.loads(roster.dumps()) == roster


def test_roster_with_status_sets_and_clears_erased_at() -> None:
    roster = cr.Roster.loads(CONTRACT_ROSTER)
    erased = roster.with_status(1234567, "erased", on=date(2026, 12, 21))
    assert erased.get(1234567) == cr.RosterEntry(
        1234567, date(2026, 12, 17), "erased", date(2026, 12, 21)
    )
    back = erased.with_status(1234567, "active", on=date(2026, 12, 22))
    assert back.get(1234567) == cr.RosterEntry(1234567, date(2026, 12, 17), "active", None)
    added = roster.with_status(99, "active", on=date(2026, 1, 1), enrolled=date(2026, 1, 1))
    assert added.status(99) == "active" and len(added.learners) == 3
    with pytest.raises(cr.RepoFormatError):
        roster.with_status(99, "active", on=date(2026, 1, 1))
    with pytest.raises(cr.RepoFormatError):
        roster.with_status(1234567, "gone", on=date(2026, 1, 1))
    assert cr.Roster.loads(erased.dumps()) == erased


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
        cr.roster_decision(roster, "open", 9)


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


def test_records_repo_rejects_stray_names_in_the_event_folder(tmp_path: Path) -> None:
    repo = make_records(tmp_path)
    repo.write_bytes(f"learners/1234567/events/{DEVICE}/notes.txt", b"")
    with pytest.raises(cr.RepoPathError):
        repo.event_files(1234567, DEVICE)
    repo.write_bytes("learners/1234567/events/not-a-device/2026-12.jsonl", b"")
    with pytest.raises(cr.RepoPathError):
        repo.device_ids(1234567)


def test_records_repo_refuses_a_symlinked_course_file(tmp_path: Path) -> None:
    repo = make_records(tmp_path)
    (repo.root / "course.json").unlink()
    (tmp_path / "evil.json").write_text(json.dumps(CONTRACT_COURSE))
    (repo.root / "course.json").symlink_to(tmp_path / "evil.json")
    with pytest.raises(cr.RepoPathError):
        repo.course()


def test_root_must_be_a_directory(tmp_path: Path) -> None:
    with pytest.raises(cr.RepoPathError):
        cr.ContentRepo(tmp_path / "missing")
