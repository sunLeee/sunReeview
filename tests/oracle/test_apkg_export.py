"""The apkg reader against packages that Anki itself exports (V11 and V18).

One collection with a standard note, a cloze note, tags, a nested deck, unicode and two media
files is exported with ``legacy=True`` (V11) and ``legacy=False`` (V18). Both packages must
read back to the same notes, tags, decks and media.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

pytest.importorskip("anki.collection")

from anki.collection import Collection, ExportAnkiPackageOptions  # noqa: E402

from sunreeview.ioport.apkg import ApkgReader, zstd_available  # noqa: E402

PIC = b"\x89PNG\r\n fake picture bytes"
SOUND = b"ID3 fake sound"


def _export(tmp_path: Path, *, legacy: bool) -> Path:
    col = Collection(str(tmp_path / f"c{int(legacy)}.anki2"))
    try:
        col.media.write_data("pic.png", PIC)
        col.media.write_data("한글.mp3", SOUND)
        deck = col.decks.id("Lang::Korean")
        basic = col.new_note(col.models.by_name("Basic"))
        basic["Front"] = '안녕 <img src="pic.png">'
        basic["Back"] = "hello<br>[sound:한글.mp3]\nline two"
        basic.tags = ["greeting", "ko::basic"]
        col.add_note(basic, deck)
        cloze = col.new_note(col.models.by_name("Cloze"))
        cloze["Text"] = "{{c1::Seoul}} is the capital of {{c2::Korea}}"
        col.add_note(cloze, deck)
        out = tmp_path / f"out{int(legacy)}.apkg"
        col.export_anki_package(
            out_path=str(out),
            options=ExportAnkiPackageOptions(
                with_scheduling=False, with_deck_configs=False, with_media=True, legacy=legacy
            ),
            limit=None,
        )
        return out
    finally:
        col.close()


@pytest.mark.parametrize("legacy", [True, False], ids=["v11", "v18"])
def test_reads_what_anki_exported(tmp_path: Path, legacy: bool) -> None:
    if not legacy and not zstd_available():
        pytest.skip("no zstd")
    path = _export(tmp_path, legacy=legacy)
    with ApkgReader().read(path) as package:
        assert package.source_format == ("apkg-v11" if legacy else "apkg-v18")
        names = {nt.key: nt.name for nt in package.notetypes}
        got = sorted((names[n.notetype_key], n.fields, n.tags, n.deck_path) for n in package.notes)
        assert got == [
            (
                "Basic",
                ('안녕 <img src="pic.png">', "hello<br>[sound:한글.mp3]\nline two"),
                ("greeting", "ko::basic"),
                ("Lang", "Korean"),
            ),
            (
                "Cloze",
                ("{{c1::Seoul}} is the capital of {{c2::Korea}}", ""),
                (),
                ("Lang", "Korean"),
            ),
        ]
        assert [d.path for d in package.decks] == [("Lang",), ("Lang", "Korean")]
        cloze = next(nt for nt in package.notetypes if nt.name == "Cloze")
        assert cloze.kind == "cloze" and [f.name for f in cloze.fields] == ["Text", "Back Extra"]
        media = {m.name: m for m in package.media}
        assert set(media) == {"pic.png", "한글.mp3"}
        for name, data in (("pic.png", PIC), ("한글.mp3", SOUND)):
            assert media[name].sha1 == hashlib.sha1(data).hexdigest()
            assert media[name].data_path is not None
            assert media[name].data_path.read_bytes() == data
        assert not [w for w in package.warnings if w.code.startswith("W_MEDIA")]
