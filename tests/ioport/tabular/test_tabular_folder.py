"""Folder reader and file detection."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from sunreeview.ioport.model import (
    ImportedNote,
    ImportedNotetype,
    ImportedPackage,
    ImportLimits,
    LimitExceededError,
    UnsafePackageError,
)
from sunreeview.ioport.tabular import detect
from sunreeview.ioport.tabular.folder import FolderReader
from sunreeview.render.types import CardTemplate, Field


def make_folder(root: Path) -> Path:
    deck = root / "Lang"
    (deck / "Korean").mkdir(parents=True)
    (deck / "words.csv").write_text("hi,안녕\nbye,잘가\n", encoding="utf-8")
    (deck / "Korean" / "verbs.json").write_text(
        json.dumps({"notes": [{"front": "go", "back": "가다"}]}), encoding="utf-8"
    )
    (deck / "Korean" / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (deck / "notes.docx").write_bytes(b"PK\x03\x04 not a deck")
    (deck / ".hidden.csv").write_text("x,y\n", encoding="utf-8")
    return deck


def test_folder_becomes_deck_hierarchy_with_media(tmp_path: Path) -> None:
    deck = make_folder(tmp_path)
    reader = FolderReader()
    assert reader.sniff(deck)
    with reader.read(deck) as pkg:
        decks = {n.deck_path for n in pkg.notes}
        assert decks == {("Lang",), ("Lang", "Korean")}
        assert len(pkg.notes) == 3
        assert [d.path for d in pkg.decks] == [("Lang",), ("Lang", "Korean")]
        (media,) = pkg.media
        assert media.name == "pic.png" and media.data_path is not None
        assert media.data_path.read_bytes().startswith(b"\x89PNG")
        workdir = pkg.workdir
    assert workdir is not None and not workdir.exists()


def test_reimport_gives_the_same_guids(tmp_path: Path) -> None:
    deck = make_folder(tmp_path)
    reader = FolderReader()
    with reader.read(deck) as first, reader.read(deck) as second:
        assert [n.guid for n in first.notes] == [n.guid for n in second.notes]
        assert len({n.guid for n in first.notes}) == 3


def test_symlinks_are_not_followed_and_limits_hold(tmp_path: Path) -> None:
    deck = make_folder(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.csv").write_text("s,s\n", encoding="utf-8")
    os.symlink(outside, deck / "link-dir")
    os.symlink(outside / "secret.csv", deck / "link.csv")
    reader = FolderReader()
    with reader.read(deck) as pkg:
        assert all(n.fields[0] != "s" for n in pkg.notes)
        assert [w.message for w in pkg.warnings].count("symbolic link skipped") == 2
    with pytest.raises(LimitExceededError):
        reader.read(deck, replace(ImportLimits(), max_files=3))
    with pytest.raises(LimitExceededError):
        reader.read(deck, replace(ImportLimits(), max_depth=1))


def test_deck_repository_layout(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    nt = repo / "notetypes" / "k7m2pq4xw3ra"
    (nt / "templates" / "11112222").mkdir(parents=True)
    nt.joinpath("notetype.json").write_text(
        json.dumps(
            {
                "name": "Basic",
                "kind": "standard",
                "fields": [
                    {"field_id": "1a2b3c4d", "name": "Front"},
                    {"field_id": "5e6f7a8b", "name": "Back"},
                ],
                "templates": [{"template_id": "11112222", "name": "Card 1"}],
            }
        )
    )
    nt.joinpath("style.css").write_text(".card {}")
    (nt / "templates" / "11112222" / "front.html").write_text("{{Front}}")
    (nt / "templates" / "11112222" / "back.html").write_text("{{Back}}")
    for slug, did, name, parent in (("net", "aaaa", "Net", None), ("tcp", "bbbb", "TCP", "aaaa")):
        d = repo / "decks" / slug
        (d / "notes" / "e4").mkdir(parents=True)
        d.joinpath("deck.json").write_text(
            json.dumps({"deck_id": did, "name": name, "parent": parent, "description": ""})
        )
    note = {
        "note_id": "e4ajq7ngxz5k2mrw",
        "anki_guid": "G1",
        "notetype": "k7m2pq4xw3ra",
        "fields": {"1a2b3c4d": "SYN?", "5e6f7a8b": "first packet"},
        "tags": ["tcp"],
    }
    (repo / "decks" / "tcp" / "notes" / "e4" / "e4ajq7ngxz5k2mrw.json").write_text(json.dumps(note))
    with FolderReader().read(repo) as pkg:
        (only,) = pkg.notes
        assert only.deck_path == ("Net", "TCP") and only.guid == "G1"
        assert only.fields == ("SYN?", "first packet") and only.tags == ("tcp",)
        assert pkg.notetypes[0].templates[0].afmt == "{{Back}}"


class _StubApkg:
    name = "apkg"
    extensions = (".apkg",)

    def sniff(self, path: Path) -> bool:
        return True

    def read(self, path: Path, limits: ImportLimits) -> ImportedPackage:
        nt = ImportedNotetype(
            "1700", "Basic", "standard", (Field("F"),), (CardTemplate("c", "{{F}}", ""),)
        )
        note = ImportedNote("g", "1700", ("x",), (), ("Inner",), "stub")
        return ImportedPackage("apkg-v11", (nt,), (note,), (), ())


def test_apkg_in_a_folder_goes_through_the_apkg_reader(tmp_path: Path) -> None:
    deck = tmp_path / "Pack"
    deck.mkdir()
    (deck / "a.apkg").write_bytes(b"PK\x03\x04rest")
    with FolderReader(apkg_reader=_StubApkg()).read(deck) as pkg:
        (note,) = pkg.notes
        assert note.deck_path == ("Pack", "Inner")
        assert note.notetype_key == pkg.notetypes[0].key == "a1:1700"


def test_detect_by_extension_and_magic_bytes(tmp_path: Path) -> None:
    def put(name: str, data: bytes) -> Path:
        path = tmp_path / name
        path.write_bytes(data)
        return path

    assert detect.detect(put("a.apkg", b"PK\x03\x04..")) == "apkg"
    assert detect.detect(put("fake.apkg", b"hello")) is None
    assert detect.detect(put("noext", b"PK\x03\x04..")) == "apkg"
    assert detect.detect(put("a.json", b"\xef\xbb\xbf [1]")) == "json"
    assert detect.detect(put("a.tsv", b"a\tb\n")) == "table"
    assert detect.detect(put("bin.csv", b"\x00\x01\x02\x03")) is None
    assert detect.detect(put("export.txt", b"#separator:tab\na\tb")) == "table"
    assert detect.detect(put("readme.txt", b"just words")) is None
    assert detect.detect(tmp_path) == "folder"


def test_deck_repository_ignores_paths_outside_the_folder(tmp_path: Path) -> None:
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "front.html").write_text("SECRET")
    repo = tmp_path / "repo"
    (repo / "notetypes" / "n1").mkdir(parents=True)
    (repo / "decks" / "d1").mkdir(parents=True)
    nt = {"name": "N", "fields": [{"field_id": "f1", "name": "F"}], "templates": []}
    # a deck parent that is not a string must not crash the reader
    (repo / "decks" / "d1" / "deck.json").write_text(json.dumps({"name": "D", "parent": ["x"]}))
    nt["templates"] = [{"template_id": "../../../outside", "name": "c"}]
    (repo / "notetypes" / "n1" / "notetype.json").write_text(json.dumps(nt))
    with pytest.raises(UnsafePackageError):
        FolderReader().read(repo)
    nt["templates"] = [{"template_id": "t1", "name": "c"}]
    (repo / "notetypes" / "n1" / "notetype.json").write_text(json.dumps(nt))
    with FolderReader().read(repo) as pkg:
        assert pkg.decks[0].path == ("D",)
