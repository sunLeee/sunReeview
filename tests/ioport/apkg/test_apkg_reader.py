"""Core behaviour of the apkg reader: V18 fixture, V11 package, media, missing zstd."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

import pytest
from _apkg_helpers import write_v11_package

from sunreeview.ioport.apkg import ApkgReader, ZstdMissingError, zstd_available
from sunreeview.ioport.model import MissingDependencyError, PackageReader

ROOT = Path(__file__).resolve().parents[3]
V18_FIXTURE = ROOT / "tests" / "fixtures" / "v18" / "v18-small.apkg"
V18_SNAPSHOT = ROOT / "tests" / "golden" / "import" / "v18-small.json"

needs_zstd = pytest.mark.skipif(
    not zstd_available(), reason="no zstd (Python < 3.14, no zstandard)"
)


def test_reader_follows_the_protocol_and_sniffs_zip() -> None:
    reader = ApkgReader()
    assert isinstance(reader, PackageReader)
    assert reader.sniff(V18_FIXTURE)
    assert not reader.sniff(Path(__file__))


@needs_zstd
def test_v18_fixture_matches_the_golden_snapshot() -> None:
    expected = json.loads(V18_SNAPSHOT.read_bytes().decode("utf-8"))["expected"]
    with ApkgReader().read(V18_FIXTURE) as package:
        assert package.source_format == "apkg-v18"
        by_key = {nt.key: nt for nt in package.notetypes}
        got = [
            {
                "notetype": by_key[n.notetype_key].name,
                "fields": list(n.fields),
                "tags": sorted(n.tags),
            }
            for n in package.notes
        ]
        key = lambda n: (n["notetype"], n["fields"])  # noqa: E731
        assert sorted(got, key=key) == sorted(expected["notes"], key=key)
        assert sorted("::".join(d.path) for d in package.decks) == [
            d for d in expected["decks"] if d != "Default"
        ]
        cloze = next(nt for nt in package.notetypes if nt.name == "Cloze")
        assert cloze.kind == "cloze" and len(cloze.templates) == 1
        # The fixture has answered cards; they come in as new cards with a notice.
        assert any(w.code == "W_UNSUPPORTED" for w in package.warnings)


def test_v11_package_notes_decks_media_and_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scratch_root = tmp_path / "scratch"
    scratch_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch_root))
    pic = b"\x89PNG fake picture"
    notes = [
        (1, "g1", 10, " a b ", 'front <img src="pic.png">\x1fback [sound:gone.mp3]'),
        (2, "g1", 10, "", "same guid\x1fdropped"),
        (3, "", 11, "", "{{c1::x}}\x1fextra"),
        (4, "g4", 10, "", "only one field"),
        (5, "g5", 99, "", "a\x1fb"),
    ]
    path = write_v11_package(
        tmp_path / "p.apkg", notes, media={"0": pic, "1": b"x"}, media_map={"0": "pic.png"}
    )
    with ApkgReader().read(path) as package:
        assert package.source_format == "apkg-v11"
        assert [n.guid for n in package.notes] == ["g1", ""]
        first = package.notes[0]
        assert first.tags == ("a", "b")
        assert first.deck_path == ("Lang", "Korean")
        assert first.field_map(["Front", "Back"])["Back"].startswith("back")
        assert [nt.kind for nt in package.notetypes] == ["standard", "cloze"]
        assert [d.path for d in package.decks] == [("Lang", "Korean")]
        (media,) = package.media
        assert media.name == "pic.png" and media.sha1 == hashlib.sha1(pic).hexdigest()
        assert media.data_path is not None and media.data_path.read_bytes() == pic
        codes = [w.code for w in package.warnings]
        # empty guid, duplicate guid, wrong field count, unknown notetype, missing sound file
        assert codes.count("W_NOTE_SKIPPED") == 3
        assert "W_GUID_REPLACED" in codes
        assert [w.source_ref for w in package.warnings if w.code == "W_MEDIA_MISSING"] == [
            "gone.mp3"
        ]
        workdir = package.workdir
    assert workdir is not None and not workdir.exists()
    assert list(scratch_root.iterdir()) == []  # cleanup() leaves no scratch folder behind
    with ApkgReader().read(write_v11_package(tmp_path / "q.apkg", [])) as bare:
        assert bare.workdir is None
    assert list(scratch_root.iterdir()) == []


@needs_zstd
def test_v18_package_without_a_zstd_decoder_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "zstandard", None)
    monkeypatch.setitem(sys.modules, "compression.zstd", None)
    with pytest.raises(MissingDependencyError) as info:
        ApkgReader().read(V18_FIXTURE)
    assert isinstance(info.value, ZstdMissingError)
    assert info.value.code == "E_DEPENDENCY" and info.value.reason == "E_ZSTD_MISSING"
