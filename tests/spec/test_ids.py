"""Spec tests for the id rules of the data contract (sections 4.2-4.4).

Test names carry the contract's T numbers (section 17). T04 and T06 are covered only
at the id level here; the file-level parts belong to the importer.
"""

from __future__ import annotations

import base64
import hashlib
import re

import pytest

from sunreeview import ids

NOTE_ID = re.compile(r"^[a-z2-7]{16}$")
NOTE_PATH = re.compile(r"^decks/[a-z0-9][a-z0-9-]*/notes/[a-z2-7]{2}/[a-z2-7]{16}\.json$")


def reference_note_id(guid: str, salt: int = 0) -> str:
    """The contract's 4.3 code, transcribed independently of the implementation."""
    raw = b"sunreeview/note/v1\0" + guid.encode("utf-8")
    if salt:
        raw += b"\0" + str(salt).encode("ascii")
    digest = hashlib.sha256(raw).digest()[:10]
    return base64.b32encode(digest).decode("ascii").lower()


def test_T01_note_id_matches_reference_and_regex() -> None:
    guid = ids.BASE91_ALPHABET
    for char in "/:<>?*|.":
        assert char in guid
    nid = ids.note_id(guid)
    assert NOTE_ID.match(nid)
    assert nid == reference_note_id(guid)
    assert len(nid) == 16 and "=" not in nid


def test_T03_hostile_guids_never_escape_the_path() -> None:
    for guid in ["..", "/", "../../etc/passwd", "a/b", "\\", ".", "CON", "\x00", "é한"]:
        nid = ids.note_id(guid)
        assert NOTE_ID.match(nid)
        assert NOTE_PATH.match(ids.note_relpath("d", nid))


def test_T03_empty_and_oversized_guids_are_replaced() -> None:
    assert ids.guid_problem("") is not None
    assert ids.guid_problem("a" * 255) is None
    assert ids.guid_problem("a" * 256) is not None
    assert ids.guid_problem("한" * 86) is not None  # 258 bytes
    assert ids.guid_problem("한" * 85) is None  # 255 bytes
    assert ids.guid_problem("\ud800") is not None  # not valid UTF-8
    assert ids.guid_problem(b"abc") is not None
    for bad in ["", "a" * 256, "\ud800"]:
        fresh, replaced = ids.sanitize_guid(bad, rand_u64=12345)
        assert replaced
        assert ids.guid_problem(fresh) is None
        assert fresh == ids.new_guid(12345)
    assert ids.sanitize_guid("good") == ("good", False)


def test_T04_same_input_gives_same_ids_and_is_idempotent() -> None:
    existing: dict[str, ids.NoteRecord] = {}
    first = [ids.allocate_note_id(g, "k7m2pq4xw3ra", existing) for g in ("a", "b", "c")]
    for (nid, _), guid in zip(first, ("a", "b", "c"), strict=True):
        existing[nid] = ids.NoteRecord(guid, "k7m2pq4xw3ra")
    second = [ids.allocate_note_id(g, "k7m2pq4xw3ra", existing) for g in ("a", "b", "c")]
    assert first == second
    assert [salt for _, salt in second] == [0, 0, 0]


def constant_hash(_: bytes) -> bytes:
    return b"\x01" * 32


def test_T05_injected_hash_collision_raises_salt() -> None:
    # Every input hashes to the same id whatever the salt, so no free id exists: the
    # allocator must give up with an error instead of looping forever.
    existing = {ids.note_id("x", 0, constant_hash): ids.NoteRecord("x", "nt")}
    with pytest.raises(ids.IdError):
        ids.allocate_note_id("y", "nt", existing, constant_hash)


def test_known_answer_vectors_of_the_persisted_derived_ids() -> None:
    """Fixed values: these ids are stored in records and must never change between versions.

    The contract fixes the import device formula (4.2) but leaves the namespaces of the
    derived notetype, deck and preset ids and the field and template id inputs to the code
    (``derived_base32_id``, ``field_id``, ``template_id``). These vectors freeze that choice.
    """
    assert ids.derived_base32_id("notetype", "k") == "uecn7ucvxe7z"
    assert ids.derived_base32_id("deck", "k") == "7dxlpsckmbcl"
    assert ids.derived_base32_id("preset", "k") == "yhp3eoqk2rn5"
    nt = "k7m2pq4xw3ra"
    assert ids.field_id(nt, 0, "Front") == "36f3da43"
    assert ids.field_id(nt, 0, "Front", salt=1) == "2790f1a4"
    assert ids.field_id(nt, 0, "Front", config_id=5) == "9140b20c"
    assert ids.field_id(nt, 0, "Front", config_id=5, salt=2) == "13ad63b4"
    assert ids.template_id(nt, 0, "Card 1") == "c40d107c"
    assert ids.template_id(nt, 0, "Card 1", salt=1) == "a1da2158"
    assert ids.template_id(nt, 3, "x", config_id=5) == "c6a946a7"
    assert ids.template_id(nt, 3, "x", config_id=5, salt=3) == "a47e04b3"
    items = [("Front", None), ("Back", None), ("Front", None), ("Extra", 9)]
    assert ids.assign_hex8_ids("field", nt, items) == [
        "36f3da43",
        "5cd1fa4a",
        "3114df7d",
        "809d7b44",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"format_version": 2, "cards": {}, "notes": {}}',
        '{"format_version": 1, "cards": {"bad": "e4ajq7ngxz5k2mrw-c1"}}',
    ],
)
def test_aliases_bad_files_are_rejected(text: str) -> None:
    with pytest.raises(ids.AliasError):
        ids.Aliases.loads(text)
