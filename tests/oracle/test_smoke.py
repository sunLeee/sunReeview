"""Smoke test of the anki==26.11 oracle (ported from the 9-step manual smoke run).

Expected values come from the recorded evidence (macOS arm64, Python 3.12-3.14). Card ids,
timestamps and .apkg byte sizes are never compared.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
import time
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("anki.collection")

import anki.buildinfo  # noqa: E402
from anki.collection import (  # noqa: E402
    Collection,
    ExportAnkiPackageOptions,
    ImportAnkiPackageOptions,
    ImportAnkiPackageRequest,
)
from anki.deck_config_pb2 import UpdateDeckConfigsMode  # noqa: E402
from anki.decks import UpdateDeckConfigs  # noqa: E402
from anki.scheduler_pb2 import CardAnswer  # noqa: E402

NOTETYPES = [
    "Basic",
    "Basic (and reversed card)",
    "Basic (optional reversed card)",
    "Basic (type in the answer)",
    "Cloze",
    "Image Occlusion",
]

FSRS6_DEFAULT_PARAMS = [
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    0.1542,
]


@pytest.fixture
def col(tmp_path: Path):
    collection = Collection(str(tmp_path / "collection.anki2"))
    try:
        yield collection
    finally:
        collection.close()


def add_basic_notes(col: Collection, count: int) -> list[int]:
    """Add `count` Basic notes to the Default deck and return the note ids."""
    basic = col.models.by_name("Basic")
    assert basic is not None
    ids = []
    for i in range(count):
        note = col.new_note(basic)
        note["Front"] = f"front {i}"
        note["Back"] = f"back {i}"
        col.add_note(note, col.decks.id("Default"))
        ids.append(note.id)
    return ids


def answer_next(col: Collection, rating: int) -> None:
    """Answer the first queued card with `rating`."""
    queued = col.sched.get_queued_cards().cards[0]
    card = col.get_card(queued.card.id)
    card.start_timer()
    answer = col.sched.build_answer(card=card, states=queued.states, rating=rating)
    col.sched.answer_card(answer)


def strip_bidi(text: str) -> str:
    """Remove the Unicode bidi isolates (U+2068/U+2069) that Fluent puts around numbers."""
    return text.replace("\u2068", "").replace("\u2069", "")


def enable_fsrs(col: Collection) -> None:
    info = col.decks.get_deck_configs_for_update(col.decks.id("Default"))
    req = UpdateDeckConfigs(
        target_deck_id=col.decks.id("Default"),
        configs=[c.config for c in info.all_config],
        mode=UpdateDeckConfigsMode.UPDATE_DECK_CONFIGS_MODE_NORMAL,
        limits=info.current_deck.limits,
        fsrs=True,
    )
    col.decks.update_deck_configs(req)


def read_anki21b(apkg: Path, tmp_path: Path) -> Path:
    """Decompress collection.anki21b (zstd) from an .apkg and return the SQLite file path."""
    with zipfile.ZipFile(apkg) as z:
        raw = z.read("collection.anki21b")
    if sys.version_info >= (3, 14):
        from compression import zstd

        data = zstd.decompress(raw)
    else:
        import zstandard

        data = zstandard.ZstdDecompressor().decompressobj().decompress(raw)
    path = tmp_path / "unpacked.anki21b.sqlite"
    path.write_bytes(data)
    return path


def test_version_and_no_aqt() -> None:
    assert anki.buildinfo.version == "26.11"
    assert importlib.util.find_spec("aqt") is None  # not installed at all
    assert "aqt" not in sys.modules


def test_new_collection_defaults(col: Collection, tmp_path: Path) -> None:
    assert (tmp_path / "collection.anki2").exists()
    assert [d.name for d in col.decks.all_names_and_ids()] == ["Default"]
    assert sorted(n.name for n in col.models.all_names_and_ids()) == sorted(NOTETYPES)


def test_basic_note_makes_one_card(col: Collection) -> None:
    (note_id,) = add_basic_notes(col, 1)
    assert col.note_count() == 1
    assert col.card_count() == 1
    card = col.get_note(note_id).cards()[0]
    assert (card.type, card.queue, card.due, card.ivl) == (0, 0, 1, 0)


def test_three_notes_make_three_cards(col: Collection) -> None:
    add_basic_notes(col, 3)
    assert col.note_count() == 3
    assert col.card_count() == 3


def test_sm2_answer_new_card(col: Collection) -> None:
    add_basic_notes(col, 2)

    queued = col.sched.get_queued_cards().cards[0]
    labels = [strip_bidi(s) for s in col.sched.describe_next_states(queued.states)]
    assert labels == ["<1m", "<6m", "<10m", "4d"]

    # Good on a new card enters learning.
    card_id = queued.card.id
    answer_next(col, CardAnswer.GOOD)
    card = col.get_card(card_id)
    assert (card.type, card.queue, card.ivl) == (1, 1, 0)
    assert card.due > 10**9  # a learning card's due is a timestamp

    # Easy on a new card graduates straight to review (ivl 4, factor 2500).
    queued = col.sched.get_queued_cards().cards[0]
    assert queued.card.id != card_id
    easy_id = queued.card.id
    answer_next(col, CardAnswer.EASY)
    card = col.get_card(easy_id)
    assert (card.type, card.queue, card.ivl, card.factor) == (2, 2, 4, 2500)
    assert card.due == col.sched.today + 4


def test_fsrs_default_params_and_enable(col: Collection) -> None:
    did = col.decks.id("Default")
    info = col.decks.get_deck_configs_for_update(did)
    assert info.fsrs is False
    assert len(info.all_config[0].config.config.fsrs_params_6) == 0  # empty until optimized
    defaults = info.defaults.config
    assert len(defaults.fsrs_params_6) == 21
    assert list(defaults.fsrs_params_6) == pytest.approx(FSRS6_DEFAULT_PARAMS)
    assert len(defaults.fsrs_params_5) == 0
    assert len(defaults.fsrs_params_4) == 0

    enable_fsrs(col)
    assert col.decks.get_deck_configs_for_update(did).fsrs is True
    assert col.get_config("fsrs") is True


def test_fsrs_default_desired_retention(col: Collection) -> None:
    info = col.decks.get_deck_configs_for_update(col.decks.id("Default"))
    assert info.defaults.config.desired_retention == pytest.approx(0.9)


def test_fsrs_answer_new_card_good(col: Collection) -> None:
    add_basic_notes(col, 1)
    enable_fsrs(col)
    card_id = col.sched.get_queued_cards().cards[0].card.id
    answer_next(col, CardAnswer.GOOD)

    card = col.get_card(card_id)
    assert (card.type, card.queue) == (1, 1)
    assert card.memory_state is not None
    assert card.memory_state.stability == pytest.approx(2.3065, abs=1e-3)
    assert card.memory_state.difficulty == pytest.approx(2.118, abs=1e-3)


def test_fsrs_answer_new_card_easy(col: Collection) -> None:
    add_basic_notes(col, 1)
    enable_fsrs(col)
    card_id = col.sched.get_queued_cards().cards[0].card.id
    answer_next(col, CardAnswer.EASY)

    card = col.get_card(card_id)
    assert (card.type, card.queue, card.ivl) == (2, 2, 8)
    assert card.due == col.sched.today + 8
    assert card.memory_state is not None
    assert card.memory_state.stability == pytest.approx(8.2956, abs=1e-3)


def test_fsrs_second_good_on_learning_card(col: Collection) -> None:
    add_basic_notes(col, 1)
    enable_fsrs(col)
    card_id = col.sched.get_queued_cards().cards[0].card.id
    answer_next(col, CardAnswer.GOOD)

    # Make the learning card due now so it is queued again.
    card = col.get_card(card_id)
    card.due = int(time.time()) - 10
    col.update_card(card)
    answer_next(col, CardAnswer.GOOD)

    card = col.get_card(card_id)
    assert (card.ivl, card.due) == (2, col.sched.today + 2)
    assert card.memory_state is not None
    assert card.memory_state.stability == pytest.approx(2.3065, abs=1e-3)
    assert card.memory_state.difficulty == pytest.approx(2.111, abs=1e-3)


def test_no_fuzz_is_deterministic(col: Collection) -> None:
    """With ANKI_TEST_MODE=1, ivl 30 / factor 2500 answered Good always gives ivl 75."""
    ids = add_basic_notes(col, 8)
    for note_id in ids:
        card = col.get_note(note_id).cards()[0]
        card.type = 2
        card.queue = 2
        card.due = col.sched.today
        card.ivl = 30
        card.factor = 2500
        col.update_card(card)

    for _ in ids:
        answer_next(col, CardAnswer.GOOD)

    ivls = [col.get_note(n).cards()[0].ivl for n in ids]
    assert ivls == [75] * 8


def test_export_v18_and_import_roundtrip(col: Collection, tmp_path: Path) -> None:
    ids = add_basic_notes(col, 3)
    # Give the cards different scheduling: one review card, one learning, one new.
    answer_next(col, CardAnswer.EASY)
    answer_next(col, CardAnswer.GOOD)
    enable_fsrs(col)  # also exercise deck-config export

    apkg = tmp_path / "out.apkg"
    exported = col.export_anki_package(
        out_path=str(apkg),
        options=ExportAnkiPackageOptions(
            with_scheduling=True, with_deck_configs=True, with_media=True, legacy=False
        ),
        limit=None,
    )
    assert exported == 3

    with zipfile.ZipFile(apkg) as z:
        assert z.namelist() == ["meta", "collection.anki21b", "collection.anki2", "media"]
        assert z.read("meta") == b"\x08\x03"  # protobuf: version = 3 (V18)
        legacy_stub = z.read("collection.anki2")

    # V18 collection lives in collection.anki21b; collection.anki2 is a legacy stub.
    with closing(sqlite3.connect(read_anki21b(apkg, tmp_path))) as db:
        assert db.execute("select ver from col").fetchone() == (18,)
        assert db.execute("select count(*) from notes").fetchone() == (3,)
    stub_path = tmp_path / "stub.sqlite"
    stub_path.write_bytes(legacy_stub)
    with closing(sqlite3.connect(stub_path)) as stub:
        assert stub.execute("select ver from col").fetchone() == (11,)
        assert stub.execute("select count(*) from notes").fetchone() == (1,)

    def snapshot(c: Collection) -> dict[str, tuple[int, int, int, int]]:
        """Scheduling values keyed by the note's Front field (ids are not comparable)."""
        out = {}
        for card_id in c.find_cards(""):
            card = c.get_card(card_id)
            out[card.note()["Front"]] = (card.type, card.queue, card.due, card.ivl)
        return out

    original = snapshot(col)
    assert len(original) == 3
    assert sorted(v[0] for v in original.values()) == [0, 1, 2]  # new, learning, review
    learning_due = next(v[2] for v in original.values() if v[0] == 1)
    assert learning_due > 10**9  # a learning card's due is a timestamp

    col2 = Collection(str(tmp_path / "second.anki2"))
    try:
        log = col2.import_anki_package(
            ImportAnkiPackageRequest(
                package_path=str(apkg),
                options=ImportAnkiPackageOptions(with_scheduling=True, with_deck_configs=True),
            )
        )
        assert (len(log.log.new), len(log.log.updated), len(log.log.duplicate)) == (3, 0, 0)
        assert col2.note_count() == col.note_count() == len(ids)
        assert col2.card_count() == col.card_count()
        assert snapshot(col2) == original
    finally:
        col2.close()
