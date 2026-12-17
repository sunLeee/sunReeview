"""Spec tests for the id rules of the data contract (sections 4.2-4.4).

Test names carry the contract's T numbers (section 17). T04 and T06 are covered only
at the id level here; the file-level parts belong to the importer.
"""

from __future__ import annotations

import base64
import hashlib
import inspect
import json
import re
from importlib import resources

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sunreeview import ids

HYP = settings(derandomize=True, database=None, max_examples=200, deadline=None)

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


def test_T01_every_base91_character_gives_a_valid_id_and_path_in_shard() -> None:
    for char in ids.BASE91_ALPHABET:
        for guid in (char, f"Qx{char}ab{char}"):
            nid = ids.note_id(guid)
            assert NOTE_ID.match(nid)
            path = ids.note_relpath("net-basics", nid)
            assert NOTE_PATH.match(path)
            assert path == f"decks/net-basics/notes/{nid[:2]}/{nid}.json"
            assert ids.note_shard(nid) == nid[:2]


def test_T01_pinned_vector() -> None:
    # Pinned so an accidental change of the namespace or encoding is caught.
    assert ids.note_id("Qx:/ab.C<d>") == reference_note_id("Qx:/ab.C<d>")
    assert ids.note_id("abc") == reference_note_id("abc")
    assert ids.note_id("abc", 1) == reference_note_id("abc", 1)
    assert ids.note_id("abc") != ids.note_id("abc", 1)


def test_T02_case_only_difference_gives_different_ids() -> None:
    assert ids.note_id("AbC") != ids.note_id("abc")
    assert ids.note_id("AbC") == reference_note_id("AbC")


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


def test_T03_note_id_rejects_unencodable_guid() -> None:
    with pytest.raises(ids.IdError):
        ids.note_id("\ud800")


def test_T03_new_guid_uses_base91_alphabet() -> None:
    for n in (0, 1, 90, 91, 2**63, 2**64 - 1):
        guid = ids.new_guid(n)
        assert guid and set(guid) <= set(ids.BASE91_ALPHABET)
    assert len(ids.BASE91_ALPHABET) == 91 == len(set(ids.BASE91_ALPHABET))
    assert len(ids.new_guid(2**64 - 1)) <= 10
    with pytest.raises(ids.IdError):
        ids.new_guid(2**64)
    assert ids.guid_problem(ids.new_guid()) is None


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


def salted_hash(raw: bytes) -> bytes:
    """Collide for every unsalted input, separate salted inputs."""
    if raw.count(b"\0") > 1:  # namespace NUL plus the salt separator
        return hashlib.sha256(raw).digest()
    return b"\x07" * 32


def test_T05_other_guid_with_same_id_gets_next_salt() -> None:
    nid0 = ids.note_id("first", 0, salted_hash)
    assert ids.note_id("second", 0, salted_hash) == nid0
    existing = {nid0: ids.NoteRecord("first", "nt")}
    nid, salt = ids.allocate_note_id("second", "nt", existing, salted_hash)
    assert salt == 1 and nid != nid0 and NOTE_ID.match(nid)
    assert nid == ids.note_id("second", 1, salted_hash)
    existing[nid] = ids.NoteRecord("second", "nt")
    # A third guid colliding on salt 0 skips both used ids.
    nid3, salt3 = ids.allocate_note_id("third", "nt", existing, salted_hash)
    assert salt3 == 1 and nid3 == ids.note_id("third", 1, salted_hash)
    assert nid3 not in existing
    # Re-importing the same notes finds them again instead of allocating new ids.
    assert ids.allocate_note_id("second", "nt", existing, salted_hash) == (nid, 1)
    assert ids.allocate_note_id("first", "nt", existing, salted_hash) == (nid0, 0)


def test_T05_same_guid_other_notetype_gets_a_new_id() -> None:
    nid0 = ids.note_id("g")
    existing = {nid0: ids.NoteRecord("g", "aaaaaaaaaaaa")}
    nid, salt = ids.allocate_note_id("g", "bbbbbbbbbbbb", existing)
    assert salt == 1 and nid == ids.note_id("g", 1) and nid != nid0
    # Same guid, same notetype: same note, same id.
    assert ids.allocate_note_id("g", "aaaaaaaaaaaa", existing) == (nid0, 0)


def test_T05_salt_zero_is_the_unsalted_form() -> None:
    assert ids.note_id("g", 0) == reference_note_id("g")
    assert ids.note_id("g", 2) == reference_note_id("g", 2)
    with pytest.raises(ids.IdError):
        ids.note_id("g", -1)


def test_T06_note_id_does_not_depend_on_the_deck() -> None:
    assert list(inspect.signature(ids.note_id).parameters) == ["guid", "salt", "hash_fn"]
    nid = ids.note_id("moving-note")
    assert nid == ids.note_id("moving-note")
    old = ids.note_relpath("deck-a", nid)
    new = ids.note_relpath("deck-b", nid)
    assert old.rsplit("/", 2)[-2:] == new.rsplit("/", 2)[-2:]


def test_note_relpath_rejects_bad_slug_and_reserved_names() -> None:
    nid = ids.note_id("g")
    for slug in ["", "-a", "A", "a/b", "..", "a" * 64, "con", "com1", "lpt9"]:
        with pytest.raises(ids.IdError):
            ids.note_relpath(slug, nid)
    with pytest.raises(ids.IdError):
        ids.note_relpath("ok", "short")


@given(st.text())
@HYP
def test_T01_property_any_text_guid_gives_a_valid_id(guid: str) -> None:
    try:
        encoded = guid.encode("utf-8")
    except UnicodeEncodeError:  # pragma: no cover - st.text() has no surrogates
        return
    nid = ids.note_id(guid)
    assert NOTE_ID.match(nid) and nid == reference_note_id(guid)
    assert (len(encoded) <= 255 and guid != "") == (ids.guid_problem(guid) is None)


@given(st.text(), st.text())
@HYP
def test_T02_property_different_guids_give_different_ids(a: str, b: str) -> None:
    if a != b:
        assert ids.note_id(a) != ids.note_id(b)  # 80-bit hash; a collision here is a bug


# ---------------------------------------------------------------------------
# card_key and other identifiers (4.2)
# ---------------------------------------------------------------------------

NID = "e4ajq7ngxz5k2mrw"


def test_card_key_forms_and_parsing() -> None:
    assert ids.card_key(NID, template_id="9f3a1c07") == f"{NID}-t9f3a1c07"
    assert ids.card_key(NID, cloze=3) == f"{NID}-c3"
    parsed = ids.parse_card_key(f"{NID}-t9f3a1c07")
    assert parsed == ids.CardKey(NID, template_id="9f3a1c07")
    assert parsed.suffix == "t9f3a1c07"
    assert ids.parse_card_key(f"{NID}-c500").cloze == 500
    assert ids.note_of_card_key(f"{NID}-c1") == NID
    assert ids.card_key_from_bs(NID, "t5d0e77b2") == f"{NID}-t5d0e77b2"
    assert ids.card_key_from_bs(NID, "c2") == f"{NID}-c2"
    assert ids.cloze_from_ord(0) == 1 and ids.ord_from_cloze(1) == 0


@pytest.mark.parametrize(
    "bad",
    [
        "",
        NID,
        f"{NID}-",
        f"{NID}-c0",
        f"{NID}-c501",
        f"{NID}-c600",
        f"{NID}-c999",
        f"{NID}-c1000",
        f"{NID}-c01",
        f"{NID}-t9F3A1C07",
        f"{NID}-t9f3a1c0",
        f"{NID}-t9f3a1c077",
        f"{NID}-x1",
        f"{NID[:-1]}-c1",
        f"{NID.upper()}-c1",
        f"{NID}-c1\n",
        f" {NID}-c1",
        f"{NID}-c-1",
    ],
)
def test_bad_card_keys_are_rejected(bad: str) -> None:
    assert not ids.is_card_key(bad)
    with pytest.raises(ids.IdError):
        ids.parse_card_key(bad)


def test_card_key_constructor_validates() -> None:
    for kwargs in [
        {},
        {"template_id": "9f3a1c07", "cloze": 1},
        {"cloze": 0},
        {"cloze": 501},
        {"cloze": 999},
        {"cloze": 1000},
        {"cloze": True},
        {"template_id": "XYZ"},
    ]:
        with pytest.raises(ids.IdError):
            ids.card_key(NID, **kwargs)  # type: ignore[arg-type]
    with pytest.raises(ids.IdError):
        ids.card_key("bad", cloze=1)


def test_cloze_upper_bound_is_500_in_code_and_schema() -> None:
    """CI-13: numbers 1-500 are valid and 501 and above are not, in every form."""
    assert (ids.CLOZE_MIN, ids.CLOZE_MAX) == (1, 500)
    for n in (1, 9, 10, 99, 100, 101, 499, 500):
        assert ids.is_card_key(f"{NID}-c{n}"), n
        assert ids.BS_ITEM_RE.fullmatch(f"c{n}"), n
        assert ids.card_key(NID, cloze=n) == f"{NID}-c{n}"
        assert ids.card_key_from_bs(NID, f"c{n}") == f"{NID}-c{n}"
    for n in (0, 501, 509, 510, 599, 600, 999, 1000, 1099):
        assert not ids.is_card_key(f"{NID}-c{n}"), n
        assert not ids.BS_ITEM_RE.fullmatch(f"c{n}"), n
        with pytest.raises(ids.IdError):
            ids.card_key_from_bs(NID, f"c{n}")
    with pytest.raises(ids.IdError, match="1-500"):
        ids.card_key(NID, cloze=501)
    schema = json.loads(
        resources.files("sunreeview.schema").joinpath("common.schema.json").read_text("utf-8")
    )
    patterns = [re.compile(schema["$defs"][name]["pattern"]) for name in ("card_key", "bs_item")]
    for n in range(0, 1100):
        valid = 1 <= n <= 500
        assert bool(patterns[0].fullmatch(f"{NID}-c{n}")) is valid, n
        assert bool(patterns[1].fullmatch(f"c{n}")) is valid, n
        assert bool(ids.CARD_KEY_RE.fullmatch(f"{NID}-c{n}")) is valid, n
        assert bool(ids.BS_ITEM_RE.fullmatch(f"c{n}")) is valid, n


def test_merge_cloze_number_folds_501_and_up_into_c500() -> None:
    """CI-13: the importer maps 501+ to c500 and reports it; 500 itself is not a merge."""
    assert ids.merge_cloze_number(1) == (1, False)
    assert ids.merge_cloze_number(499) == (499, False)
    assert ids.merge_cloze_number(500) == (500, False)
    assert ids.merge_cloze_number(501) == (500, True)
    assert ids.merge_cloze_number(999) == (500, True)
    assert ids.merge_cloze_number(10**6) == (500, True)
    merged, _ = ids.merge_cloze_number(777)
    assert ids.card_key(NID, cloze=merged) == f"{NID}-c500"
    for bad in (0, -1, True, 1.5, "3"):
        with pytest.raises(ids.IdError):
            ids.merge_cloze_number(bad)  # type: ignore[arg-type]


def test_bs_item_form() -> None:
    assert ids.BS_ITEM_RE.fullmatch("t5d0e77b2")
    assert ids.BS_ITEM_RE.fullmatch("c12")
    assert not ids.BS_ITEM_RE.fullmatch(f"{NID}-c1")
    with pytest.raises(ids.IdError):
        ids.card_key_from_bs(NID, "c0")


@given(
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz234567", min_size=16, max_size=16),
    st.one_of(
        st.integers(1, 500).map(lambda n: ("c", n)),
        st.text(alphabet="0123456789abcdef", min_size=8, max_size=8).map(lambda t: ("t", t)),
    ),
)
@HYP
def test_property_card_key_round_trip(nid: str, spec: tuple[str, int | str]) -> None:
    kind, value = spec
    key = (
        ids.card_key(nid, cloze=int(value))
        if kind == "c"
        else ids.card_key(nid, template_id=str(value))
    )
    assert ids.CARD_KEY_RE.fullmatch(key)
    parsed = ids.parse_card_key(key)
    assert parsed.note_id == nid and str(parsed) == key
    assert key.split("-", 1)[0] == nid


def test_device_and_derived_ids_have_the_contract_shape() -> None:
    dev = ids.new_device_id()
    assert ids.DEVICE_ID_RE.fullmatch(dev) and ids.is_device_id(dev)
    assert not ids.is_import_device_id(dev)
    assert ids.new_device_id(b"\xff" * 8) == "d-" + "7" * 12
    assert ids.new_device_id(b"\x00" * 8) == "d-" + "a" * 12
    assert ids.new_device_id() != ids.new_device_id()
    assert ids.BASE32_12_RE.fullmatch(ids.new_base32_id())
    apkg = hashlib.sha256(b"apkg bytes").hexdigest()
    imp = ids.import_device_id(apkg)
    assert ids.IMPORT_DEVICE_ID_RE.fullmatch(imp) and ids.is_import_device_id(imp)
    assert imp == ids.import_device_id(apkg)
    assert imp != ids.import_device_id(hashlib.sha256(b"other").hexdigest())
    with pytest.raises(ids.IdError):
        ids.import_device_id("not a hash")
    for kind in ("notetype", "deck", "preset"):
        a = ids.derived_base32_id(kind, "original-key")
        assert ids.BASE32_12_RE.fullmatch(a)
        assert a == ids.derived_base32_id(kind, "original-key")
    assert ids.derived_base32_id("deck", "k") != ids.derived_base32_id("notetype", "k")
    with pytest.raises(ids.IdError):
        ids.derived_base32_id("bogus", "k")


def test_import_device_id_matches_the_contract_formula() -> None:
    """4.2: the first 60 bits of sha256("sunreeview/import/v1\\0" + apkg sha256), as base32."""
    apkg = hashlib.sha256(b"x").hexdigest()
    digest = hashlib.sha256(b"sunreeview/import/v1\0" + apkg.encode("ascii")).digest()
    want = "i-" + base64.b32encode(digest[:8]).decode("ascii").lower()[:12]
    assert ids.import_device_id(apkg) == want == "i-wi5sjqlxzhbr"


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


def test_aliases_json_bytes_must_be_utf_8_without_a_bom() -> None:
    """4.4: ``json.loads`` on bytes also reads UTF-16 and UTF-32; the other readers do not."""
    text = ids.Aliases(notes={"f" * 16: "e" * 16}).dumps()
    assert ids.Aliases.loads(text.encode("utf-8")).notes == {"f" * 16: "e" * 16}
    assert ids.Aliases.loads(text).notes == {"f" * 16: "e" * 16}
    bad = {
        "utf-16": text.encode("utf-16"),
        "utf-16-le": text.encode("utf-16-le"),
        "utf-16-be": text.encode("utf-16-be"),
        "utf-32": text.encode("utf-32"),
        "utf-32-le": text.encode("utf-32-le"),
        "utf-8 bom": b"\xef\xbb\xbf" + text.encode("utf-8"),
        "latin-1 byte": text.encode("utf-8").replace(b"{", b"{\xff", 1),
    }
    for name, data in bad.items():
        with pytest.raises(ids.AliasError):
            ids.Aliases.loads(data)
        assert name  # the label shows in a failure
    with pytest.raises(ids.AliasError):
        ids.Aliases.loads("\ufeff" + text)


def test_field_and_template_ids_are_hex8_deterministic_and_unique() -> None:
    fid = ids.field_id("k7m2pq4xw3ra", 0, "Front")
    assert ids.HEX8_RE.fullmatch(fid)
    assert fid == ids.field_id("k7m2pq4xw3ra", 0, "Front")
    assert fid != ids.field_id("k7m2pq4xw3ra", 1, "Front")
    assert fid != ids.template_id("k7m2pq4xw3ra", 0, "Front")
    assert ids.field_id("n", 0, "A", config_id=5) == ids.field_id("n", 7, "B", config_id=5)
    items = [("Front", None), ("Back", None), ("Front", None), ("Extra", 9)]
    assigned = ids.assign_hex8_ids("field", "k7m2pq4xw3ra", items)
    assert len(set(assigned)) == 4 and all(ids.HEX8_RE.fullmatch(x) for x in assigned)
    assert assigned == ids.assign_hex8_ids("field", "k7m2pq4xw3ra", items)
    tmpl = ids.assign_hex8_ids("template", "k7m2pq4xw3ra", [("Card 1", None), ("Card 2", None)])
    assert len(set(tmpl)) == 2
    with pytest.raises(ids.IdError):
        ids.assign_hex8_ids("bogus", "n", [])


def test_event_ids() -> None:
    assert ids.event_id("d-k3q7x2m6a4tb", 3) == "d-k3q7x2m6a4tb:3"
    assert ids.split_event_id("i-aaaaaaaaaaaa:12") == ("i-aaaaaaaaaaaa", 12)
    for bad in ["", "d-k3q7x2m6a4tb:0", "d-k3q7x2m6a4tb:03", "x-aaaaaaaaaaaa:1", "d-aaaaaaaaaaaa"]:
        assert not ids.is_event_id(bad)
        with pytest.raises(ids.IdError):
            ids.split_event_id(bad)
    with pytest.raises(ids.IdError):
        ids.event_id("d-k3q7x2m6a4tb", 0)
    with pytest.raises(ids.IdError):
        ids.event_id("d-k3q7x2m9a4tb", 1)  # '9' is not in the base32 alphabet


def test_id_regexes_match_contract_table() -> None:
    assert ids.is_github_id("1234567") and not ids.is_github_id("0123")
    assert not ids.is_github_id("1" * 17) and ids.is_github_id("1" * 16)
    assert ids.is_note_id(NID) and not ids.is_note_id(NID + "a")
    assert ids.is_deck_id("m5xk2r7tq3ab") and not ids.is_deck_id("m5xk2r7tq3a1")
    assert ids.DECK_SLUG_RE.fullmatch("a") and not ids.DECK_SLUG_RE.fullmatch("-a")
    assert not ids.DECK_SLUG_RE.fullmatch("a" * 64) and ids.DECK_SLUG_RE.fullmatch("a" * 63)


# ---------------------------------------------------------------------------
# aliases.json (4.4)
# ---------------------------------------------------------------------------

ALIASES_EXAMPLE = """{
  "format_version": 1,
  "cards": {"e4ajq7ngxz5k2mrw-c2": "e4ajq7ngxz5k2mrw-c3"},
  "notes": {"old5note5id5xxxx": "e4ajq7ngxz5k2mrw"}
}"""


def test_aliases_contract_example_loads_and_resolves() -> None:
    aliases = ids.Aliases.loads(ALIASES_EXAMPLE)
    assert aliases.resolve_card("e4ajq7ngxz5k2mrw-c2") == "e4ajq7ngxz5k2mrw-c3"
    assert aliases.resolve_card("e4ajq7ngxz5k2mrw-c9") == "e4ajq7ngxz5k2mrw-c9"
    assert aliases.resolve_card("old5note5id5xxxx-t9f3a1c07") == "e4ajq7ngxz5k2mrw-t9f3a1c07"
    assert aliases.resolve_note("old5note5id5xxxx") == "e4ajq7ngxz5k2mrw"
    assert aliases.resolve_note("e4ajq7ngxz5k2mrw") == "e4ajq7ngxz5k2mrw"
    # A note alias and a card alias combine: old note's c2 is moved to new c3 as well.
    assert aliases.resolve_card("old5note5id5xxxx-c2") == "e4ajq7ngxz5k2mrw-c3"
    assert ids.Aliases.empty().resolve_card(f"{NID}-c1") == f"{NID}-c1"


def test_aliases_dumps_is_deterministic_and_round_trips() -> None:
    aliases = ids.Aliases.loads(ALIASES_EXAMPLE)
    text = aliases.dumps()
    assert text == ids.Aliases.loads(text).dumps()
    assert "\r" not in text and text.endswith("}\n")
    assert text.index('"cards"') < text.index('"format_version"') < text.index('"notes"')


def chain(n: int) -> dict[str, str]:
    """A card alias chain with n hops, using cloze numbers 1..n+1."""
    return {f"{NID}-c{i}": f"{NID}-c{i + 1}" for i in range(1, n + 1)}


def test_aliases_chain_depth_limit_is_eight() -> None:
    ok = ids.Aliases(cards=chain(8))
    assert ok.resolve_card(f"{NID}-c1") == f"{NID}-c9"
    with pytest.raises(ids.AliasError):
        ids.Aliases(cards=chain(9))
    note_chain = {ids.note_id(f"n{i}"): ids.note_id(f"n{i + 1}") for i in range(9)}
    with pytest.raises(ids.AliasError):
        ids.Aliases(notes=note_chain)
    assert ids.Aliases(notes=dict(list(note_chain.items())[:8]))


def test_aliases_cycles_are_errors() -> None:
    with pytest.raises(ids.AliasError):
        ids.Aliases(cards={f"{NID}-c1": f"{NID}-c2", f"{NID}-c2": f"{NID}-c1"})
    with pytest.raises(ids.AliasError):
        ids.Aliases(cards={f"{NID}-c1": f"{NID}-c1"})
    a, b = ids.note_id("a"), ids.note_id("b")
    with pytest.raises(ids.AliasError):
        ids.Aliases(notes={a: b, b: a})


@pytest.mark.parametrize(
    "text",
    [
        "[]",
        "not json",
        '{"format_version": 2, "cards": {}, "notes": {}}',
        '{"format_version": true, "cards": {}, "notes": {}}',
        '{"cards": {}, "notes": {}}',
        '{"format_version": 1, "cards": {}, "notes": {}, "extra": 1}',
        '{"format_version": 1, "cards": {"bad": "e4ajq7ngxz5k2mrw-c1"}}',
        '{"format_version": 1, "notes": {"e4ajq7ngxz5k2mrw": "short"}}',
        '{"format_version": 1, "cards": []}',
        '{"format_version": 1, "format_version": 1}',
        '{"format_version": 1, "cards": {"a": NaN}}',
    ],
)
def test_aliases_bad_files_are_rejected(text: str) -> None:
    with pytest.raises(ids.AliasError):
        ids.Aliases.loads(text)
