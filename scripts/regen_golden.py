#!/usr/bin/env python3
"""Regenerate and verify the golden files and the frozen V18 fixture (Lane C).

The oracle is the PyPI wheel ``anki==26.11`` (dev/test only, AGPL). This script is the only
place that drives it to produce golden data. Run it through the oracle dependency group::

    uv run --group oracle python scripts/regen_golden.py --check
    uv run --group oracle python scripts/regen_golden.py write
    uv run --group oracle python scripts/regen_golden.py fixture-v18

Subcommands
-----------
``fixture-v18``   Build a small collection, export it as V18 (.apkg, legacy=False) and freeze it
                  under ``tests/fixtures/v18/``. Refuses to overwrite a frozen file without
                  ``--force`` (the bytes are not reproducible, so the file is made once).
``write``         Regenerate ``tests/golden/**`` from the oracle and rewrite ``PROVENANCE.json``.
``check`` or ``--check``
                  Regenerate twice, require byte-identical output between the two runs and
                  against the committed files (exit check 2). The frozen .apkg is compared by
                  its decompressed, normalized content, never by its bytes.
``wait-window``   Sleep until the local clock is outside 02:00-04:00 (see below).
``junit-gate``    CI helper: fail when a pytest JUnit XML has zero tests or any skipped test.

Everything that touches ``anki`` is imported lazily, so ``--help`` and the pure helpers work
without the oracle installed (the general tests import this file by path).

Why 02:00-04:00 is refused: with ANKI_TEST_MODE set, Anki shifts its clock back two hours in
that local window, which breaks the assumptions of every comparison.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import importlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DIR = ROOT / "tests" / "golden"
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "v18"
FIXTURE_APKG = FIXTURE_DIR / "v18-small.apkg"
PROVENANCE_PATH = GOLDEN_DIR / "PROVENANCE.json"
S4_PATH = GOLDEN_DIR / "smoke" / "s4-result.json"
FSRS_DEFAULTS_PATH = GOLDEN_DIR / "fsrs" / "defaults.json"
IMPORT_SNAPSHOT_PATH = GOLDEN_DIR / "import" / "v18-small.json"

PINNED_ANKI_VERSION = "26.11"
GOLDEN_FORMAT = 1
GENERATOR = "scripts/regen_golden.py"
FLOAT_DIGITS = 6
# FSRS memory states come out of f32 math that goes through the platform libm. One ulp of
# difference can flip the 6th decimal, so computed values are rounded to 4 decimals. The
# constants (default parameters, desired retention) are literals and keep 6 decimals.
FSRS_STATE_DIGITS = 4
GOLDEN_SIZE_LIMIT = 5 * 1024 * 1024
CLOCK_SHIFT_HOURS = (2, 4)
V18_META = b"\x08\x03"
V18_ENTRIES = ["meta", "collection.anki21b", "collection.anki2", "media"]
CONTRACT_IDS = [f"O{n:02d}" for n in range(1, 13)]
STATUS_OK, STATUS_MISMATCH, STATUS_UNKNOWN = "확인", "불일치", "미확인"
FSRS6_PARAM_COUNT = 21
FUZZ_CARDS = 8

NORMALIZATION_RULES = [
    "JSON: UTF-8 without BOM, LF line endings, sorted keys, 2-space indent, final newline.",
    "Floats are rounded to 6 decimals; computed FSRS memory states (stability, difficulty) "
    "to 4 decimals because f32 libm results can differ in the last bit across platforms.",
    "Card, note, revlog ids, modification times and .apkg bytes are never written.",
    "Review and day-learning due values are written as days relative to the collection's "
    "today (due_offset_days).",
    "Intraday learning due values are written as seconds relative to the card's "
    "last_review_time (due_offset_s).",
    "New card due is the queue position and is written as is (position).",
    "Revlog rows keep only (ease, ivl, last_ivl, factor, kind); id and time are dropped.",
    "Unicode bidi isolates (U+2068, U+2069) around numbers in button labels are removed.",
    "The V18 .apkg is frozen once; --check compares the decompressed collection.anki21b "
    "after normalization (guids, ids, mod times dropped), never the .apkg bytes.",
    "Platform and Python version are recorded once in PROVENANCE.json, not per file.",
]


class GoldenError(Exception):
    """A user-facing failure (bad environment or a failed check)."""


# ---------------------------------------------------------------------------
# Pure helpers (no anki import)
# ---------------------------------------------------------------------------


def round_floats(value: Any, digits: int = FLOAT_DIGITS) -> Any:
    """Recursively round floats; turn -0.0 into 0.0 and reject NaN/Infinity."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise GoldenError(f"non-finite float in golden data: {value!r}")
        rounded = round(value, digits)
        return 0.0 if rounded == 0 else rounded
    if isinstance(value, dict):
        return {k: round_floats(v, digits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [round_floats(v, digits) for v in value]
    return value


def dump_json(data: Any) -> bytes:
    """Canonical golden JSON: sorted keys, 2 spaces, LF, UTF-8, no BOM, final newline."""
    text = json.dumps(
        round_floats(data), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
    )
    return (text + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_hex(path.read_bytes())


def strip_bidi(text: str) -> str:
    """Remove the Unicode bidi isolates that Fluent puts around numbers."""
    return text.replace("⁨", "").replace("⁩", "")


def in_clock_shift_window(now: dt.datetime) -> bool:
    return CLOCK_SHIFT_HOURS[0] <= now.hour < CLOCK_SHIFT_HOURS[1]


def seconds_until_window_end(now: dt.datetime) -> int:
    """Seconds to wait until the local clock leaves 02:00-04:00 (0 when outside)."""
    if not in_clock_shift_window(now):
        return 0
    end = now.replace(hour=CLOCK_SHIFT_HOURS[1], minute=0, second=0, microsecond=0)
    return int((end - now).total_seconds()) + 1


def decompress_zstd(raw: bytes) -> bytes:
    """Decompress a zstd stream (3.14+: stdlib compression.zstd, else the zstandard wheel)."""
    if sys.version_info >= (3, 14):
        from compression import zstd

        return zstd.decompress(raw)
    try:
        import zstandard
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise GoldenError(
            "zstandard is not installed (Python < 3.14); run with --group oracle"
        ) from exc
    return zstandard.ZstdDecompressor().decompressobj().decompress(raw)


def read_v18_collection(apkg: Path, dest: Path) -> Path:
    """Validate the V18 zip layout and write the decompressed collection.anki21b to dest."""
    with zipfile.ZipFile(apkg) as z:
        names = z.namelist()
        if names != V18_ENTRIES:
            raise GoldenError(f"{apkg.name}: zip entries {names} != {V18_ENTRIES}")
        meta = z.read("meta")
        if meta != V18_META:
            raise GoldenError(f"{apkg.name}: meta {meta!r} != {V18_META!r}")
        raw = z.read("collection.anki21b")
    dest.write_bytes(decompress_zstd(raw))
    return dest


def _unicase(a: str, b: str) -> int:
    a, b = a.casefold(), b.casefold()
    return (a > b) - (a < b)


def _split_fields(flds: str) -> list[str]:
    return flds.split("\x1f")


def normalize_v18_collection(db_path: Path) -> dict[str, Any]:
    """Normalize a decompressed V18 collection (SQLite) into a platform-independent dict.

    Guids, ids and modification times are dropped. Cards are keyed by the note's first field
    and the template ordinal. Review/day-learning due becomes days relative to the
    collection's creation day (the fixture is built on its creation day, so this equals the
    stored value) and intraday learning due becomes seconds after the last answer.
    """
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        # Anki declares its name columns with a custom collation; any ordering is redone below.
        db.create_collation("unicase", _unicase)
        col = db.execute("select ver, crt from col").fetchone()
        ver = col["ver"]
        decks = sorted(
            row["name"].replace("\x1f", "::") for row in db.execute("select name from decks")
        )
        notetypes: dict[str, Any] = {}
        for nt in db.execute("select id, name from notetypes order by name"):
            fields = [
                r["name"]
                for r in db.execute(
                    "select name from fields where ntid=? order by ord", (nt["id"],)
                )
            ]
            templates = [
                r["name"]
                for r in db.execute(
                    "select name from templates where ntid=? order by ord", (nt["id"],)
                )
            ]
            notetypes[nt["name"]] = {"fields": fields, "templates": templates}

        notes = []
        note_key: dict[int, tuple[str, str]] = {}
        for row in db.execute(
            "select n.id as id, n.flds as flds, n.tags as tags, t.name as ntname "
            "from notes n join notetypes t on t.id = n.mid"
        ):
            fields = _split_fields(row["flds"])
            note_key[row["id"]] = (row["ntname"], fields[0])
            notes.append(
                {
                    "notetype": row["ntname"],
                    "fields": fields,
                    "tags": sorted(t for t in row["tags"].split(" ") if t),
                }
            )
        notes.sort(key=lambda n: (n["notetype"], n["fields"]))

        cards = []
        for row in db.execute(
            "select c.nid, c.ord, c.type, c.queue, c.due, c.ivl, c.factor, c.reps, c.lapses, "
            "c.[left] as left_steps, c.data, d.name as deck "
            "from cards c join decks d on d.id = c.did"
        ):
            ntname, first = note_key[row["nid"]]
            data = json.loads(row["data"]) if row["data"] else {}
            card: dict[str, Any] = {
                "notetype": ntname,
                "first_field": first,
                "ord": row["ord"],
                "deck": row["deck"].replace("\x1f", "::"),
                "type": row["type"],
                "queue": row["queue"],
                "ivl": row["ivl"],
                "factor": row["factor"],
                "reps": row["reps"],
                "lapses": row["lapses"],
                "left": row["left_steps"],
            }
            if row["queue"] == 0:
                card["position"] = row["due"]
            elif row["queue"] == 1:
                last = data.get("lrt")
                card["due_offset_s"] = row["due"] - last if last is not None else None
            else:
                card["due_offset_days"] = row["due"]
            if "s" in data or "d" in data:
                card["memory_state"] = {
                    "stability": round(float(data.get("s", 0.0)), FSRS_STATE_DIGITS),
                    "difficulty": round(float(data.get("d", 0.0)), FSRS_STATE_DIGITS),
                }
            cards.append(card)
        cards.sort(key=lambda c: (c["notetype"], c["first_field"], c["ord"]))
        revlog_count = db.execute("select count(*) from revlog").fetchone()[0]
    return {
        "col_ver": ver,
        "decks": decks,
        "notetypes": notetypes,
        "notes": notes,
        "cards": cards,
        "revlog_count": revlog_count,
    }


def golden_document(
    area: str, case: str, generator_inputs: dict[str, Any], expected: dict[str, Any]
) -> dict[str, Any]:
    """Wrap data in the golden file envelope (plan 5.11)."""
    return {
        "golden_format": GOLDEN_FORMAT,
        "area": area,
        "case": case,
        "oracle": {"package": "anki", "version": PINNED_ANKI_VERSION, "test_mode": "1"},
        "generator": GENERATOR,
        "seed": None,
        "inputs": generator_inputs,
        "expected": expected,
    }


def diff_text(name: str, old: bytes, new: bytes, limit: int = 40) -> str:
    lines = list(
        difflib.unified_diff(
            old.decode("utf-8", "replace").splitlines(),
            new.decode("utf-8", "replace").splitlines(),
            fromfile=f"{name} (committed)",
            tofile=f"{name} (regenerated)",
            lineterm="",
        )
    )
    if len(lines) > limit:
        lines = lines[:limit] + [f"... ({len(lines) - limit} more diff lines)"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Oracle access (lazy anki import)
# ---------------------------------------------------------------------------


class Oracle:
    """Thin holder for the anki modules, imported only after the environment is checked."""

    def __init__(self) -> None:
        prepare_environment()
        # importlib keeps the oracle imports out of static view: scripts/ may use anki, and the
        # ruff TID251 ban exists to keep it out of src/.
        try:
            buildinfo = importlib.import_module("anki.buildinfo")
            collection_mod = importlib.import_module("anki.collection")
            deck_config_pb2 = importlib.import_module("anki.deck_config_pb2")
            decks_mod = importlib.import_module("anki.decks")
            scheduler_pb2 = importlib.import_module("anki.scheduler_pb2")
        except ImportError as exc:
            raise GoldenError(
                "anki is not installed; run: uv run --group oracle python scripts/regen_golden.py"
            ) from exc
        if buildinfo.version != PINNED_ANKI_VERSION:
            raise GoldenError(f"anki {buildinfo.version} installed, {PINNED_ANKI_VERSION} required")
        if "aqt" in sys.modules:
            raise GoldenError("aqt must not be imported")
        self.version = buildinfo.version
        self.Collection = collection_mod.Collection
        self.ExportAnkiPackageOptions = collection_mod.ExportAnkiPackageOptions
        self.ImportAnkiPackageOptions = collection_mod.ImportAnkiPackageOptions
        self.ImportAnkiPackageRequest = collection_mod.ImportAnkiPackageRequest
        self.UpdateDeckConfigs = decks_mod.UpdateDeckConfigs
        self.UpdateDeckConfigsMode = deck_config_pb2.UpdateDeckConfigsMode
        self.CardAnswer = scheduler_pb2.CardAnswer


def prepare_environment() -> None:
    """Set ANKI_TEST_MODE=1 (before anki is imported) and refuse the clock-shift window."""
    value = os.environ.get("ANKI_TEST_MODE")
    if value is not None and value != "1":
        raise GoldenError(f"ANKI_TEST_MODE must be 1, got {value!r}")
    os.environ["ANKI_TEST_MODE"] = "1"
    now = dt.datetime.now()
    if in_clock_shift_window(now):
        raise GoldenError(
            f"refusing to run the oracle at local {now:%H:%M}: Anki shifts its clock during "
            "02:00-04:00 in test mode. Run `regen_golden.py wait-window` first."
        )


# Card attributes read around every answer.
_CARD_ATTRS = (
    "type",
    "queue",
    "due",
    "ivl",
    "factor",
    "left",
    "reps",
    "lapses",
    "mod",
    "usn",
    "odue",
    "odid",
    "did",
    "flags",
    "original_position",
    "desired_retention",
    "decay",
    "last_review_time",
    "custom_data",
    "ord",
)

# Mapping from card attributes to the `after` fields of data-contract 6.4.
AFTER_FIELD_OF_ATTR = {
    "type": "ty",
    "queue": "qu",
    "due": "due",
    "ivl": "ivl",
    "factor": "fac",
    "left": "left",
    "memory_state": "s,d",
    "desired_retention": "dr",
    "decay": "dec",
    "last_review_time": "lrt",
    "original_position": "pos",
    "odue": "odue",
}
# Counted from events instead of stored in `after` (contract 7.3).
DERIVED_ATTRS = {"reps", "lapses"}
# Bookkeeping that is not scheduling state.
NON_SCHEDULE_ATTRS = {"mod", "usn", "flags", "custom_data", "odid", "did", "ord"}


def raw_card(card: Any) -> dict[str, Any]:
    out = {name: getattr(card, name) for name in _CARD_ATTRS}
    state = card.memory_state
    out["memory_state"] = None if state is None else (state.stability, state.difficulty)
    return out


def view_card(raw: dict[str, Any], today: int) -> dict[str, Any]:
    """Normalized card view: relative due values, rounded memory state, no ids or times."""
    view: dict[str, Any] = {
        "type": raw["type"],
        "queue": raw["queue"],
        "ivl": raw["ivl"],
        "factor": raw["factor"],
        "left": raw["left"],
        "reps": raw["reps"],
        "lapses": raw["lapses"],
    }
    queue = raw["queue"]
    if queue == 0:
        view["position"] = raw["due"]
    elif queue == 1:
        last = raw["last_review_time"]
        view["due_offset_s"] = None if last is None else raw["due"] - last
    else:
        view["due_offset_days"] = raw["due"] - today
    if raw["memory_state"] is not None:
        stability, difficulty = raw["memory_state"]
        view["memory_state"] = {
            "stability": round(stability, FSRS_STATE_DIGITS),
            "difficulty": round(difficulty, FSRS_STATE_DIGITS),
        }
    if raw["desired_retention"] is not None:
        view["desired_retention"] = round(raw["desired_retention"], FLOAT_DIGITS)
    if raw["decay"] is not None:
        view["decay"] = round(raw["decay"], FLOAT_DIGITS)
    return view


def changed_attrs(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    return sorted(k for k in after if before.get(k) != after[k])


class Lab:
    """A scratch directory with helpers to build collections and answer cards."""

    def __init__(self, oracle: Oracle, tmp: Path) -> None:
        self.o = oracle
        self.tmp = tmp
        self._count = 0

    def collection(self) -> Any:
        self._count += 1
        return self.o.Collection(str(self.tmp / f"c{self._count}.anki2"))

    def add_notes(
        self,
        col: Any,
        count: int,
        notetype: str = "Basic",
        deck: str = "Default",
        prefix: str = "front",
    ) -> list[int]:
        model = col.models.by_name(notetype)
        ids = []
        for i in range(count):
            note = col.new_note(model)
            note["Front"] = f"{prefix} {i}"
            note["Back"] = f"back {i}"
            col.add_note(note, col.decks.id(deck))
            ids.append(note.id)
        return ids

    def make_review(self, col: Any, card_id: int, ivl: int = 30, factor: int = 2500) -> None:
        card = col.get_card(card_id)
        card.type = 2
        card.queue = 2
        card.due = col.sched.today
        card.ivl = ivl
        card.factor = factor
        card.reps = 5
        col.update_card(card)

    def enable_fsrs(self, col: Any) -> None:
        did = col.decks.id("Default")
        info = col.decks.get_deck_configs_for_update(did)
        col.decks.update_deck_configs(
            self.o.UpdateDeckConfigs(
                target_deck_id=did,
                configs=[c.config for c in info.all_config],
                mode=self.o.UpdateDeckConfigsMode.UPDATE_DECK_CONFIGS_MODE_NORMAL,
                limits=info.current_deck.limits,
                fsrs=True,
            )
        )

    def set_learn_steps(self, col: Any, steps: list[float]) -> None:
        did = col.decks.id("Default")
        info = col.decks.get_deck_configs_for_update(did)
        info.all_config[0].config.config.learn_steps[:] = steps
        col.decks.update_deck_configs(
            self.o.UpdateDeckConfigs(
                target_deck_id=did,
                configs=[c.config for c in info.all_config],
                mode=self.o.UpdateDeckConfigsMode.UPDATE_DECK_CONFIGS_MODE_NORMAL,
                limits=info.current_deck.limits,
                fsrs=False,
            )
        )

    def answer_next(self, col: Any, rating: int, case: str) -> dict[str, Any]:
        """Answer the first queued card and return a normalized before/after transition."""
        queued = col.sched.get_queued_cards().cards[0]
        card_id = queued.card.id
        labels = [strip_bidi(s) for s in col.sched.describe_next_states(queued.states)]
        card = col.get_card(card_id)
        today = col.sched.today
        before = raw_card(card)
        card.start_timer()
        answer = col.sched.build_answer(card=card, states=queued.states, rating=rating)
        col.sched.answer_card(answer)
        after = raw_card(col.get_card(card_id))
        row = col.db.first(
            "select ease, ivl, lastIvl, factor, type from revlog "
            "where cid=? order by id desc limit 1",
            card_id,
        )
        return {
            "case": case,
            "rating": int(rating),
            "button_labels": labels,
            "before": view_card(before, today),
            "after": view_card(after, today),
            "changed_attrs": changed_attrs(before, after),
            "revlog": {
                "ease": row[0],
                "ivl": row[1],
                "last_ivl": row[2],
                "factor": row[3],
                "kind": row[4],
            },
        }


def _stable_changed(transition: dict[str, Any]) -> list[str]:
    """changed_attrs without fields whose change depends on a second boundary (mod, usn)."""
    return [a for a in transition["changed_attrs"] if a not in ("mod", "usn")]


# ---------------------------------------------------------------------------
# S4 smoke scenario
# ---------------------------------------------------------------------------


def _scenario_sm2(lab: Lab) -> dict[str, Any]:
    o = lab.o
    rating = o.CardAnswer
    out: dict[str, Any] = {}

    col = lab.collection()
    out["decks"] = sorted(d.name for d in col.decks.all_names_and_ids())
    out["notetypes"] = sorted(n.name for n in col.models.all_names_and_ids())
    lab.add_notes(col, 6)
    out["note_count"] = col.note_count()
    out["card_count"] = col.card_count()
    first = col.get_card(col.find_cards("")[0])
    out["new_card"] = {
        "type": first.type,
        "queue": first.queue,
        "ivl": first.ivl,
    }
    transitions = [
        lab.answer_next(col, rating.GOOD, "sm2-new-good"),
        lab.answer_next(col, rating.EASY, "sm2-new-easy"),
    ]
    # The Good card is still in learning and inside the learn-ahead window, so it is queued.
    col.close()

    col = lab.collection()
    lab.add_notes(col, 1)
    transitions.append(lab.answer_next(col, rating.GOOD, "sm2-new-good-single"))
    transitions.append(lab.answer_next(col, rating.GOOD, "sm2-learning-good-graduate"))
    col.close()

    col = lab.collection()
    (nid,) = lab.add_notes(col, 1)
    lab.make_review(col, col.get_note(nid).cards()[0].id)
    transitions.append(lab.answer_next(col, rating.GOOD, "sm2-review-good"))
    col.close()

    col = lab.collection()
    (nid,) = lab.add_notes(col, 1)
    lab.make_review(col, col.get_note(nid).cards()[0].id)
    transitions.append(lab.answer_next(col, rating.AGAIN, "sm2-review-again"))
    transitions.append(lab.answer_next(col, rating.GOOD, "sm2-relearning-good"))
    col.close()

    col = lab.collection()
    lab.set_learn_steps(col, [1.0, 2880.0])
    lab.add_notes(col, 1)
    transitions.append(lab.answer_next(col, rating.GOOD, "sm2-new-good-daylearn"))
    col.close()

    # Cram: a filtered deck without rescheduling writes revlog kind 3 with factor 0.
    col = lab.collection()
    (nid,) = lab.add_notes(col, 1)
    lab.make_review(col, col.get_note(nid).cards()[0].id)
    deck = col.sched.get_or_create_filtered_deck(deck_id=0)
    deck.name = "Cram"
    deck.config.search_terms[0].search = "deck:Default"
    deck.config.reschedule = False
    col.sched.add_or_update_filtered_deck(deck)
    transitions.append(lab.answer_next(col, rating.GOOD, "filtered-cram-good"))
    col.close()

    # Filtered deck with rescheduling keeps the card's own kind.
    col = lab.collection()
    (nid,) = lab.add_notes(col, 1)
    lab.make_review(col, col.get_note(nid).cards()[0].id)
    deck = col.sched.get_or_create_filtered_deck(deck_id=0)
    deck.name = "Resched"
    deck.config.search_terms[0].search = "deck:Default"
    deck.config.reschedule = True
    col.sched.add_or_update_filtered_deck(deck)
    transitions.append(lab.answer_next(col, rating.GOOD, "filtered-resched-good"))
    col.close()

    out["transitions"] = transitions
    return out


def _scenario_fuzz(lab: Lab) -> dict[str, Any]:
    col = lab.collection()
    ids = lab.add_notes(col, FUZZ_CARDS)
    for nid in ids:
        lab.make_review(col, col.get_note(nid).cards()[0].id)
    for _ in ids:
        queued = col.sched.get_queued_cards().cards[0]
        card = col.get_card(queued.card.id)
        card.start_timer()
        col.sched.answer_card(
            col.sched.build_answer(card=card, states=queued.states, rating=lab.o.CardAnswer.GOOD)
        )
    ivls = [col.get_note(n).cards()[0].ivl for n in ids]
    col.close()
    return {"cards": FUZZ_CARDS, "input": {"ivl": 30, "factor": 2500}, "ivls_after_good": ivls}


_FUZZ_OFF_PROBE = """
import os, sys, tempfile
os.environ.pop("ANKI_TEST_MODE", None)
from anki.collection import Collection
from anki.scheduler_pb2 import CardAnswer
tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "c.anki2"))
model = col.models.by_name("Basic")
ids = []
for i in range(%(n)d):
    note = col.new_note(model)
    note["Front"] = str(i)
    note["Back"] = "b"
    col.add_note(note, col.decks.id("Default"))
    card = note.cards()[0]
    card.type = 2; card.queue = 2; card.due = col.sched.today
    card.ivl = 30; card.factor = 2500; card.reps = 5
    col.update_card(card)
    ids.append(card.id)
out = []
for _ in ids:
    q = col.sched.get_queued_cards().cards[0]
    c = col.get_card(q.card.id)
    c.start_timer()
    col.sched.answer_card(col.sched.build_answer(card=c, states=q.states, rating=CardAnswer.GOOD))
    out.append(col.get_card(q.card.id).ivl)
print(",".join(map(str, out)))
col.close()
"""


def _fuzz_negative_control() -> dict[str, Any]:
    """Without ANKI_TEST_MODE the interval fuzz is on and ivl must scatter around 75."""
    env = {k: v for k, v in os.environ.items() if k != "ANKI_TEST_MODE"}
    proc = subprocess.run(
        [sys.executable, "-I", "-c", _FUZZ_OFF_PROBE % {"n": FUZZ_CARDS}],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        raise GoldenError(f"fuzz negative control failed: {proc.stderr.strip()[-300:]}")
    ivls = [int(x) for x in proc.stdout.strip().split(",")]
    return {
        "scattered": any(i != 75 for i in ivls),
    }


def _scenario_fsrs(lab: Lab) -> dict[str, Any]:
    rating = lab.o.CardAnswer
    col = lab.collection()
    did = col.decks.id("Default")
    info = col.decks.get_deck_configs_for_update(did)
    defaults = info.defaults.config
    out: dict[str, Any] = {
        "fsrs_off_by_default": info.fsrs is False,
        "deck_params_6_before_optimize": len(info.all_config[0].config.config.fsrs_params_6),
        "defaults": {
            "fsrs_params_6": [float(x) for x in defaults.fsrs_params_6],
            "fsrs_params_5_len": len(defaults.fsrs_params_5),
            "fsrs_params_4_len": len(defaults.fsrs_params_4),
            "desired_retention": float(defaults.desired_retention),
        },
    }
    col.close()

    transitions = []
    col = lab.collection()
    lab.add_notes(col, 1)
    lab.enable_fsrs(col)
    out["fsrs_enabled_flag"] = bool(col.get_config("fsrs"))
    transitions.append(lab.answer_next(col, rating.GOOD, "fsrs-new-good"))
    transitions.append(lab.answer_next(col, rating.GOOD, "fsrs-learning-good"))
    col.close()

    col = lab.collection()
    lab.add_notes(col, 1)
    lab.enable_fsrs(col)
    transitions.append(lab.answer_next(col, rating.EASY, "fsrs-new-easy"))
    col.close()
    out["transitions"] = transitions
    return out


def _scenario_export(lab: Lab, note_count: int = 6) -> dict[str, Any]:
    o = lab.o
    col = lab.collection()
    lab.add_notes(col, note_count)
    lab.answer_next(col, o.CardAnswer.EASY, "export-easy")
    lab.answer_next(col, o.CardAnswer.GOOD, "export-good")
    lab.enable_fsrs(col)
    apkg = lab.tmp / "s4-export.apkg"
    exported = col.export_anki_package(
        out_path=str(apkg),
        options=o.ExportAnkiPackageOptions(
            with_scheduling=True, with_deck_configs=True, with_media=True, legacy=False
        ),
        limit=None,
    )
    with zipfile.ZipFile(apkg) as z:
        names = z.namelist()
        meta = z.read("meta")
        stub_bytes = z.read("collection.anki2")
    unpacked = read_v18_collection(apkg, lab.tmp / "s4-unpacked.sqlite")
    with closing(sqlite3.connect(unpacked)) as db:
        v18_ver = db.execute("select ver from col").fetchone()[0]
        v18_notes = db.execute("select count(*) from notes").fetchone()[0]
    stub_path = lab.tmp / "s4-stub.sqlite"
    stub_path.write_bytes(stub_bytes)
    with closing(sqlite3.connect(stub_path)) as stub:
        stub_ver = stub.execute("select ver from col").fetchone()[0]
        stub_notes = stub.execute("select count(*) from notes").fetchone()[0]

    def snapshot(c: Any) -> dict[str, list[Any]]:
        out = {}
        today = c.sched.today
        for card_id in c.find_cards(""):
            card = c.get_card(card_id)
            v = view_card(raw_card(card), today)
            key = card.note()["Front"]
            out[key] = [
                v["type"],
                v["queue"],
                v.get("due_offset_s", v.get("due_offset_days")),
                v["ivl"],
            ]
        return out

    original = snapshot(col)
    col2 = lab.collection()
    try:
        log = col2.import_anki_package(
            o.ImportAnkiPackageRequest(
                package_path=str(apkg),
                options=o.ImportAnkiPackageOptions(with_scheduling=True, with_deck_configs=True),
            )
        )
        imported = {
            "new": len(log.log.new),
            "updated": len(log.log.updated),
            "duplicate": len(log.log.duplicate),
        }
        counts_equal = (
            col2.note_count() == col.note_count() and col2.card_count() == col.card_count()
        )
        scheduling_equal = snapshot(col2) == original
    finally:
        col2.close()
    col.close()
    return {
        "added_notes": note_count,
        "exported_notes": exported,
        "zip_entries": names,
        "meta_hex": meta.hex(),
        "v18_col_ver": v18_ver,
        "v18_note_count": v18_notes,
        "legacy_stub_col_ver": stub_ver,
        "legacy_stub_note_count": stub_notes,
        "import": imported,
        "import_counts_equal": counts_equal,
        "import_scheduling_equal": scheduling_equal,
    }


def _find(transitions: list[dict[str, Any]], case: str) -> dict[str, Any]:
    for t in transitions:
        if t["case"] == case:
            return t
    raise GoldenError(f"missing scenario case {case}")


def evaluate_contract_items(
    sm2: dict[str, Any], fsrs: dict[str, Any], fuzz: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Mark the data-contract items O01-O12 that the S4 observations can decide.

    Only items with direct observations get a status. A failed check marks the item
    "불일치" so a reader notices; items outside S4's scope stay "미확인".
    """
    tr = sm2["transitions"]
    ftr = fsrs["transitions"]
    all_tr = tr + ftr
    items: dict[str, dict[str, Any]] = {}

    def decide(item: str, checks: dict[str, bool], note: str) -> None:
        status = STATUS_OK if all(checks.values()) else STATUS_MISMATCH
        items[item] = {"status": status, "checks": checks, "note": note}

    new_good = _find(tr, "sm2-new-good")
    new_easy = _find(tr, "sm2-new-easy")
    review_good = _find(tr, "sm2-review-good")
    review_again = _find(tr, "sm2-review-again")
    relearn_good = _find(tr, "sm2-relearning-good")
    cram = _find(tr, "filtered-cram-good")
    resched = _find(tr, "filtered-resched-good")
    daylearn = _find(tr, "sm2-new-good-daylearn")
    graduate = _find(tr, "sm2-learning-good-graduate")

    decide(
        "O01",
        {
            "rk0_new_answer_is_learning": new_good["revlog"]["kind"] == 0
            and new_easy["revlog"]["kind"] == 0,
            "rk1_review_answer_is_review": review_good["revlog"]["kind"] == 1
            and review_again["revlog"]["kind"] == 1,
            "rk2_relearning_answer_is_relearning": relearn_good["revlog"]["kind"] == 2,
            "rk3_cram_has_factor_0": cram["revlog"]["kind"] == 3 and cram["revlog"]["factor"] == 0,
            "rescheduling_filtered_keeps_review_kind": resched["revlog"]["kind"] == 1
            and resched["revlog"]["factor"] != 0,
            "review_rows_carry_nonzero_factor": review_good["revlog"]["factor"] == 2500,
        },
        "rev kinds 0-3 and cram (rk 3, fac 0). rk 4 and 5 (manual, rescheduled) belong to O07.",
    )

    left_ok = (
        new_good["after"]["left"] == 1
        and daylearn["after"]["left"] == 1
        and review_again["after"]["left"] == 1
        and graduate["after"]["left"] == 0
    )
    decide(
        "O03",
        {
            "new_due_is_position": "position" in new_good["before"],
            "learning_due_is_seconds_after_answer": new_good["after"].get("due_offset_s") == 600,
            "review_due_is_day_offset": new_easy["after"].get("due_offset_days") == 4
            and review_good["after"].get("due_offset_days") == 75,
            "day_learning_queue_3_due_is_day_offset": daylearn["after"]["queue"] == 3
            and daylearn["after"].get("due_offset_days") == 2,
            "left_is_remaining_steps": left_ok,
            "fac_is_0_for_fsrs_learning_cards": all(
                t["after"]["factor"] == 0 for t in ftr if t["after"]["type"] == 1
            ),
            # Contract 6.4 rule 3: a graduated card follows the SM-2 factor rule even under
            # FSRS. A new card that graduates through Easy or Good starts at 2500.
            "fac_is_2500_for_fsrs_review_cards": any(t["after"]["type"] == 2 for t in ftr)
            and all(t["after"]["factor"] == 2500 for t in ftr if t["after"]["type"] == 2),
        },
        "left equals the number of steps still to do; 0 outside learning. Under FSRS the "
        "card factor still follows the SM-2 rule (0 before graduation, 2500 after), while "
        "the revlog factor holds a difficulty-derived value (contract 6.4 rules 3 and 3b).",
    )

    decide(
        "O06",
        {
            "learning_steps_are_negative_seconds": new_good["revlog"]["ivl"] == -600
            and review_again["revlog"]["ivl"] == -600,
            "review_intervals_are_positive_days": new_easy["revlog"]["ivl"] == 4
            and review_good["revlog"]["ivl"] == 75,
            "last_ivl_negative_seconds_for_relearning": relearn_good["revlog"]["last_ivl"] == -600,
            "day_learning_is_positive_days": daylearn["revlog"]["ivl"] == 2,
        },
        "ivl <= 0 is seconds (negative), ivl > 0 is days.",
    )

    defaults = fsrs["defaults"]
    fsrs_good = _find(ftr, "fsrs-new-good")
    decide(
        "O08",
        {
            "fsrs6_defaults_21": len(defaults["fsrs_params_6"]) == FSRS6_PARAM_COUNT,
            "fsrs5_fsrs4_empty": defaults["fsrs_params_5_len"] == 0
            and defaults["fsrs_params_4_len"] == 0,
            "dr_default_0_9": round(defaults["desired_retention"], 6) == 0.9,
            "card_carries_dr": fsrs_good["after"].get("desired_retention") == 0.9,
            "card_carries_dec": fsrs_good["after"].get("decay") is not None,
        },
        "dr is 0.9 by default. dec is read from the card after an FSRS answer.",
    )

    allowed = set(AFTER_FIELD_OF_ATTR) | DERIVED_ATTRS | NON_SCHEDULE_ATTRS
    unexpected = sorted({a for t in all_tr for a in t["changed_attrs"] if a not in allowed})
    decide(
        "O10",
        {
            "changed_fields_inside_after_union_derived_and_bookkeeping": not unexpected,
            "transitions_observed": len(all_tr) >= 10,
        },
        "Union of contract 6.4 `after` fields, derived counters (reps, lapses) and bookkeeping.",
    )

    for item in CONTRACT_IDS:
        items.setdefault(
            item,
            {
                "status": STATUS_UNKNOWN,
                "checks": {},
                "note": "Not decided by S4; confirmed after the freeze.",
            },
        )
    del fuzz  # fuzz result is recorded separately, not tied to a contract item
    return dict(sorted(items.items()))


def run_s4_once(oracle: Oracle) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="regen-s4-") as tmp_name:
        lab = Lab(oracle, Path(tmp_name))
        sm2 = _scenario_sm2(lab)
        fuzz = _scenario_fuzz(lab)
        fsrs = _scenario_fsrs(lab)
        export = _scenario_export(lab)
    fuzz["negative_control"] = _fuzz_negative_control()
    contract = evaluate_contract_items(sm2, fsrs, fuzz)
    for transition in sm2["transitions"] + fsrs["transitions"]:
        transition["changed_attrs"] = _stable_changed(transition)

    steps = {
        "1_install": {"version": oracle.version, "aqt_imported": "aqt" in sys.modules},
        "2_collection": {
            "decks": sm2["decks"],
            "notetypes": sm2["notetypes"],
            "note_count": sm2["note_count"],
            "card_count": sm2["card_count"],
            "new_card": {k: sm2["new_card"][k] for k in ("type", "queue", "ivl")},
        },
        "3_answer_card": {"transitions": sm2["transitions"], "fuzz": fuzz},
        "4_export_v18": export,
        "5_fsrs": {k: v for k, v in fsrs.items() if k != "transitions"}
        | {"transitions": fsrs["transitions"]},
    }
    expected = {
        "steps": steps,
        "contract_items": {k: v["status"] for k, v in contract.items()},
        "contract_evidence": contract,
    }
    inputs = {
        "added_notes_export": export["added_notes"],
        "fuzz_cards": FUZZ_CARDS,
        "notetype": "Basic",
        "scenarios": sorted({t["case"] for t in sm2["transitions"] + fsrs["transitions"]}),
    }
    return golden_document("smoke", "s4-result", inputs, expected)


def verify_s4_expectations(doc: dict[str, Any]) -> list[str]:
    """Hard expectations from plan 5.5. Returns a list of violations (empty when fine)."""
    problems = []
    steps = doc["expected"]["steps"]
    if steps["1_install"] != {"version": PINNED_ANKI_VERSION, "aqt_imported": False}:
        problems.append("step 1: version or aqt")
    c = steps["2_collection"]
    if c["decks"] != ["Default"] or len(c["notetypes"]) != 6:
        problems.append("step 2: decks or notetypes")
    fuzz = steps["3_answer_card"]["fuzz"]
    if fuzz["ivls_after_good"] != [75] * FUZZ_CARDS:
        problems.append("step 3: fuzz check is not all 75")
    if not fuzz["negative_control"]["scattered"]:
        problems.append("step 3: fuzz negative control did not scatter")
    ex = steps["4_export_v18"]
    n = ex["added_notes"]
    if (
        ex["zip_entries"] != V18_ENTRIES
        or ex["meta_hex"] != V18_META.hex()
        or ex["v18_col_ver"] != 18
        or ex["v18_note_count"] != n
        or ex["legacy_stub_col_ver"] != 11
        or ex["legacy_stub_note_count"] != 1
        or ex["import"] != {"new": n, "updated": 0, "duplicate": 0}
        or not ex["import_counts_equal"]
        or not ex["import_scheduling_equal"]
    ):
        problems.append("step 4: V18 export/import round trip")
    f = steps["5_fsrs"]
    if len(f["defaults"]["fsrs_params_6"]) != FSRS6_PARAM_COUNT:
        problems.append("step 5: fsrs_params_6 length")
    labels = steps["3_answer_card"]["transitions"][0]["button_labels"]
    if labels != ["<1m", "<6m", "<10m", "4d"]:
        problems.append(f"step 3: button labels {labels}")
    return problems


def build_s4_result(oracle: Oracle) -> dict[str, Any]:
    """Run the S4 scenario twice; the normalized outputs must be byte-identical."""
    first = run_s4_once(oracle)
    second = run_s4_once(oracle)
    if dump_json(first) != dump_json(second):
        raise GoldenError(
            "S4 result is not deterministic across two runs:\n"
            + diff_text("s4-result.json", dump_json(first), dump_json(second))
        )
    problems = verify_s4_expectations(first)
    if problems:
        raise GoldenError("S4 expectations violated: " + "; ".join(problems))
    first["expected"]["repeat_runs"] = {"count": 2, "byte_identical": True}
    return first


def build_fsrs_defaults(s4: dict[str, Any]) -> dict[str, Any]:
    """FSRS-6 default parameters and desired retention as read from the oracle (X13)."""
    fsrs = s4["expected"]["steps"]["5_fsrs"]
    defaults = fsrs["defaults"]
    good = next(t for t in fsrs["transitions"] if t["case"] == "fsrs-new-good")
    expected = {
        "fsrs_params_6": defaults["fsrs_params_6"],
        "fsrs_params_5_len": defaults["fsrs_params_5_len"],
        "fsrs_params_4_len": defaults["fsrs_params_4_len"],
        "desired_retention": defaults["desired_retention"],
        "card_decay_after_fsrs_answer": good["after"].get("decay"),
        "card_desired_retention_after_fsrs_answer": good["after"].get("desired_retention"),
    }
    return golden_document(
        "fsrs", "defaults", {"source": "get_deck_configs_for_update.defaults"}, expected
    )


# ---------------------------------------------------------------------------
# V18 fixture
# ---------------------------------------------------------------------------


def build_fixture_collection(lab: Lab) -> Path:
    """Build the small fixture collection and export it as V18. Returns the .apkg path."""
    o = lab.o
    col = lab.collection()
    deck_id = col.decks.id("Fixture::Small")
    basic = col.models.by_name("Basic")
    reversed_ = col.models.by_name("Basic (and reversed card)")
    cloze = col.models.by_name("Cloze")

    def add(model: Any, fields: dict[str, str], tags: list[str] | None = None) -> None:
        note = col.new_note(model)
        for name, value in fields.items():
            note[name] = value
        if tags:
            note.tags = tags
        col.add_note(note, deck_id)

    add(basic, {"Front": "fixture basic 1", "Back": "answer 1"}, ["alpha"])
    add(basic, {"Front": "fixture basic 2", "Back": "answer 2"})
    add(reversed_, {"Front": "fixture reversed", "Back": "answer reversed"}, ["alpha", "beta"])
    add(
        cloze,
        {"Text": "fixture {{c1::first}} and {{c2::second}} deletion", "Back Extra": "extra"},
    )
    col.decks.set_current(deck_id)
    # Answer two cards so the fixture carries learning and review scheduling.
    lab.answer_next(col, o.CardAnswer.EASY, "fixture-easy")
    lab.answer_next(col, o.CardAnswer.GOOD, "fixture-good")
    if col.sched.today != 0:
        raise GoldenError("collection day changed while building the fixture; retry")
    apkg = lab.tmp / "v18-small.apkg"
    exported = col.export_anki_package(
        out_path=str(apkg),
        options=o.ExportAnkiPackageOptions(
            with_scheduling=True, with_deck_configs=True, with_media=True, legacy=False
        ),
        limit=None,
    )
    col.close()
    if exported != 4:
        raise GoldenError(f"fixture exported {exported} notes, expected 4")
    return apkg


def cmd_fixture_v18(oracle: Oracle, force: bool) -> int:
    if FIXTURE_APKG.exists() and not force:
        print(f"{FIXTURE_APKG.relative_to(ROOT)} is frozen; pass --force to replace it")
        return 1
    with tempfile.TemporaryDirectory(prefix="regen-fixture-") as tmp_name:
        tmp = Path(tmp_name)
        apkg = build_fixture_collection(Lab(oracle, tmp))
        read_v18_collection(apkg, tmp / "check.sqlite")  # layout check
        FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
        FIXTURE_APKG.write_bytes(apkg.read_bytes())
    print(f"froze {FIXTURE_APKG.relative_to(ROOT)} sha256={sha256_file(FIXTURE_APKG)}")
    print("next: regen_golden.py write")
    return 0


def import_snapshot_document(apkg: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="regen-snap-") as tmp_name:
        db = read_v18_collection(apkg, Path(tmp_name) / "collection.sqlite")
        normalized = normalize_v18_collection(db)
    return golden_document(
        "import",
        "v18-small",
        {"fixture": "tests/fixtures/v18/v18-small.apkg", "format": "V18 (legacy=False)"},
        normalized,
    )


# ---------------------------------------------------------------------------
# Generation, provenance and check
# ---------------------------------------------------------------------------


def generate_all(oracle: Oracle, fixture: Path = FIXTURE_APKG) -> dict[str, bytes]:
    """Regenerate every golden JSON. Keys are repo-relative POSIX paths."""
    s4 = build_s4_result(oracle)
    defaults = build_fsrs_defaults(s4)
    files = {
        S4_PATH: dump_json(s4),
        FSRS_DEFAULTS_PATH: dump_json(defaults),
    }
    if fixture.exists():
        files[IMPORT_SNAPSHOT_PATH] = dump_json(import_snapshot_document(fixture))
    return {p.relative_to(ROOT).as_posix(): data for p, data in files.items()}


def _git(*args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def provenance_files() -> list[Path]:
    """Every file that PROVENANCE.json must list: golden files except itself, and fixtures."""
    golden = sorted(p for p in GOLDEN_DIR.rglob("*") if p.is_file() and p != PROVENANCE_PATH)
    fixtures = (
        sorted(p for p in FIXTURE_DIR.rglob("*") if p.is_file()) if FIXTURE_DIR.exists() else []
    )
    return golden + fixtures


def hash_for_provenance(path: Path) -> str:
    """sha256 of the file; text files are hashed with CRLF folded to LF (autocrlf checkouts)."""
    data = path.read_bytes()
    if path.suffix == ".json":
        data = data.replace(b"\r\n", b"\n")
    return sha256_hex(data)


def build_provenance() -> dict[str, Any]:
    files = {}
    for path in provenance_files():
        rel = path.relative_to(ROOT).as_posix()
        entry: dict[str, Any] = {"sha256": hash_for_provenance(path), "bytes": path.stat().st_size}
        if path.suffix == ".apkg":
            entry["frozen"] = True
            entry["byte_reproducible"] = False
        files[rel] = entry
    return {
        "provenance_format": 1,
        "oracle": {
            "package": "anki",
            "version": PINNED_ANKI_VERSION,
            "test_mode": "1",
            "wheel_license": "AGPL-3.0-or-later (dev/test only, never imported from src/)",
        },
        "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_on": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "base_commit": _git("rev-parse", "HEAD"),
        "commands": [
            "uv run --group oracle python scripts/regen_golden.py fixture-v18",
            "uv run --group oracle python scripts/regen_golden.py write",
            "uv run --group oracle python scripts/regen_golden.py --check",
        ],
        "normalization": NORMALIZATION_RULES,
        "inputs": "synthetic only (no Anki shared decks, no legacy fixtures)",
        "legal_note": "Committing oracle output is pending legal review (data-contract 13.2).",
        "files": files,
    }


def cmd_write(oracle: Oracle) -> int:
    files = generate_all(oracle)
    for rel, data in files.items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"wrote {rel} ({len(data)} bytes)")
    PROVENANCE_PATH.write_bytes(dump_json(build_provenance()))
    print(f"wrote {PROVENANCE_PATH.relative_to(ROOT)}")
    return 0


def check_provenance() -> list[str]:
    """PROVENANCE.json must list every golden/fixture file with the current sha256."""
    problems = []
    if not PROVENANCE_PATH.exists():
        return [f"{PROVENANCE_PATH.relative_to(ROOT)} is missing"]
    prov = json.loads(PROVENANCE_PATH.read_text(encoding="utf-8"))
    if prov.get("oracle", {}).get("version") != PINNED_ANKI_VERSION:
        problems.append("PROVENANCE oracle version does not match the pin")
    listed = prov.get("files", {})
    actual = {p.relative_to(ROOT).as_posix(): p for p in provenance_files()}
    for rel in sorted(set(listed) | set(actual)):
        if rel not in actual:
            problems.append(f"PROVENANCE lists a missing file: {rel}")
        elif rel not in listed:
            problems.append(f"file is not listed in PROVENANCE: {rel}")
        elif listed[rel].get("sha256") != hash_for_provenance(actual[rel]):
            problems.append(f"sha256 mismatch for {rel}")
    return problems


def cmd_check(oracle: Oracle) -> int:
    problems: list[str] = []

    run1 = generate_all(oracle)
    run2 = generate_all(oracle)
    if run1.keys() != run2.keys():
        problems.append("two runs produced different file sets")
    for rel in sorted(run1):
        if run1[rel] != run2.get(rel):
            problems.append(
                f"{rel}: two consecutive runs differ\n" + diff_text(rel, run1[rel], run2[rel])
            )
        committed = ROOT / rel
        if not committed.exists():
            problems.append(f"{rel}: not committed")
        elif committed.read_bytes().replace(b"\r\n", b"\n") != run1[rel]:
            problems.append(
                f"{rel}: differs from the regenerated output\n"
                + diff_text(rel, committed.read_bytes(), run1[rel])
            )
    if IMPORT_SNAPSHOT_PATH.relative_to(ROOT).as_posix() not in run1:
        problems.append("frozen fixture tests/fixtures/v18/v18-small.apkg is missing")
    else:
        # A freshly exported fixture must normalize to the committed snapshot, twice.
        committed_snapshot = IMPORT_SNAPSHOT_PATH.read_bytes().replace(b"\r\n", b"\n")
        for attempt in (1, 2):
            with tempfile.TemporaryDirectory(prefix="regen-fresh-") as tmp_name:
                fresh = build_fixture_collection(Lab(oracle, Path(tmp_name)))
                fresh_doc = dump_json(import_snapshot_document(fresh))
            if fresh_doc != committed_snapshot:
                problems.append(
                    f"fresh V18 export #{attempt} differs from the committed snapshot\n"
                    + diff_text("import/v18-small.json", committed_snapshot, fresh_doc)
                )
    problems.extend(check_provenance())

    total = sum(p.stat().st_size for p in GOLDEN_DIR.rglob("*") if p.is_file())
    if total > GOLDEN_SIZE_LIMIT:
        problems.append(f"golden size {total} exceeds {GOLDEN_SIZE_LIMIT} bytes")

    if problems:
        print("regen_golden --check: FAILED")
        for p in problems:
            print(f"- {p}")
        return 1
    print(
        f"regen_golden --check: OK ({len(run1)} golden files, 2 consecutive runs byte-identical, "
        "fresh V18 export normalizes to the committed snapshot, PROVENANCE hashes match)"
    )
    return 0


def cmd_wait_window() -> int:
    wait = seconds_until_window_end(dt.datetime.now())
    if wait:
        print(f"inside the Anki test-mode clock shift window; sleeping {wait}s")
        time.sleep(wait)
    else:
        print("outside 02:00-04:00 local; no wait needed")
    return 0


def cmd_junit_gate(path: Path) -> int:
    """CI rule: an oracle step must run at least one test and skip none."""
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    tests = sum(int(s.get("tests", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    failures = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    print(f"junit: tests={tests} skipped={skipped} failed={failures}")
    if tests == 0 or skipped or failures:
        print("junit-gate: FAILED (need tests > 0, skipped == 0, failed == 0)")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="same as the `check` subcommand")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="regenerate twice and compare with the committed golden")
    sub.add_parser("write", help="regenerate tests/golden and PROVENANCE.json")
    fixture = sub.add_parser("fixture-v18", help="build and freeze the V18 .apkg fixture")
    fixture.add_argument("--force", action="store_true", help="replace the frozen fixture")
    sub.add_parser("wait-window", help="sleep until local time is outside 02:00-04:00")
    gate = sub.add_parser("junit-gate", help="fail on zero tests or any skipped test")
    gate.add_argument("junit_xml", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    command = "check" if args.check else args.command
    if command is None:
        build_parser().print_help()
        return 2
    handlers: dict[str, Callable[[], int]] = {
        "wait-window": cmd_wait_window,
        "junit-gate": lambda: cmd_junit_gate(args.junit_xml),
    }
    try:
        if command in handlers:
            return handlers[command]()
        oracle = Oracle()
        if command == "check":
            return cmd_check(oracle)
        if command == "write":
            return cmd_write(oracle)
        if command == "fixture-v18":
            return cmd_fixture_v18(oracle, args.force)
    except GoldenError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
