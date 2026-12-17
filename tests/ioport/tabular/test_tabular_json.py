"""JSON deck reader: the simple format, a note of a deck repository, and bad input."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from sunreeview.ioport.model import CorruptPackageError, ImportLimits, LimitExceededError
from sunreeview.ioport.tabular.json_deck import JsonDeckReader


def write(tmp_path: Path, value: object, name: str = "deck.json") -> Path:
    path = tmp_path / name
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
    return path


def test_simple_format_with_shorthands_nested_decks_and_custom_notetype(tmp_path: Path) -> None:
    deck = {
        "name": "Lang::Korean",
        "description": "words",
        "notetypes": [
            {
                "name": "Vocab",
                "fields": ["Word", "Meaning"],
                "templates": [{"name": "Recall", "front": "{{Word}}", "back": "{{Meaning}}"}],
            }
        ],
        "notes": [
            {"front": "go", "back": "가다", "tags": ["verb", "a1"], "guid": "keep-me"},
            {"text": "{{c1::서울}} is a city"},
            {"fields": {"Word": "사과", "Meaning": "apple"}, "notetype": "Vocab"},
        ],
        "decks": [{"name": "Extra", "notes": [{"fields": ["q", "a"], "deck": "Other"}]}],
    }
    reader = JsonDeckReader()
    path = write(tmp_path, deck)
    assert reader.sniff(path)
    pkg = reader.read(path)
    basic, cloze, vocab, other = pkg.notes
    assert (basic.guid, basic.fields, basic.tags) == ("keep-me", ("go", "가다"), ("verb", "a1"))
    assert basic.deck_path == ("Lang", "Korean")
    assert cloze.notetype_key == "cloze" and cloze.fields == ("{{c1::서울}} is a city", "")
    custom = next(nt for nt in pkg.notetypes if nt.name == "Vocab")
    assert vocab.notetype_key == custom.key and vocab.fields == ("사과", "apple")
    assert other.deck_path == ("Other",)
    assert {d.path: d.description for d in pkg.decks}[("Lang", "Korean")] == "words"
    assert pkg.source_format == "json"


def test_note_file_of_a_deck_repository(tmp_path: Path) -> None:
    note = {
        "format_version": 1,
        "note_id": "e4ajq7ngxz5k2mrw",
        "anki_guid": "Qx:/ab.C",
        "notetype": "k7m2pq4xw3ra",
        "fields": {"1a2b3c4d": "TCP handshake?", "5e6f7a8b": "SYN"},
        "tags": ["tcp"],
    }
    pkg = JsonDeckReader().read(write(tmp_path, note, "note.json"))
    assert pkg.notes[0].guid == "Qx:/ab.C"
    assert pkg.notes[0].fields == ("TCP handshake?", "SYN")


def test_bad_json_and_limits(tmp_path: Path) -> None:
    reader = JsonDeckReader()
    with pytest.raises(CorruptPackageError):
        reader.read(write(tmp_path, "{not json", "bad.json"))
    with pytest.raises(LimitExceededError):  # nested far deeper than max_depth
        reader.read(write(tmp_path, "[" * 5000 + "]" * 5000, "deep.json"))
    notes = [{"front": f"q{i}", "back": "a"} for i in range(5)]
    with pytest.raises(LimitExceededError):
        reader.read(write(tmp_path, notes), replace(ImportLimits(), max_notes=3))
    long = write(tmp_path, [{"front": "x" * 100, "back": "a"}], "long.json")
    pkg = reader.read(long, replace(ImportLimits(), max_field_bytes=10))
    assert pkg.notes[0].fields[0] == "x" * 10
    assert [w.code for w in pkg.warnings] == ["W_TRUNCATED"]
