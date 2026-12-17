"""CSV/TSV reader: the cases that show the Anki text rules work."""

from __future__ import annotations

from pathlib import Path

from sunreeview.ioport.model import ImportedPackage
from sunreeview.ioport.tabular.csv_text import TextTableReader


def read(tmp_path: Path, name: str, content: str, encoding: str = "utf-8") -> ImportedPackage:
    path = tmp_path / name
    path.write_bytes(content.encode(encoding))
    reader = TextTableReader()
    assert reader.sniff(path)
    return reader.read(path)


def test_anki_text_export_with_directives(tmp_path: Path) -> None:
    text = (
        "#separator:tab\n#html:true\n#tags column:3\n#deck:Lang::Korean\n"
        '<b>Q1</b>\tA1\tt1 t2\n# a comment line\n"Q2\nsecond line"\tA2\t\n'
    )
    pkg = read(tmp_path, "export.txt", text)
    assert pkg.source_format == "tsv"
    first, second = pkg.notes
    assert first.fields == ("<b>Q1</b>", "A1") and first.tags == ("t1", "t2")
    assert second.fields == ("Q2\nsecond line", "A2")
    assert first.deck_path == ("Lang", "Korean")
    assert first.source_ref == "export.txt:line 5"
    assert [d.path for d in pkg.decks] == [("Lang",), ("Lang", "Korean")]


def test_plain_csv_maps_by_position_and_escapes_text(tmp_path: Path) -> None:
    pkg = read(tmp_path, "words.csv", 'a < b,"x\ny",tag1 tag2\nplain,answer\n')
    assert pkg.source_format == "csv"
    # Two stock fields, then the first free column is the tag column (Anki's rule).
    assert pkg.notes[0].fields == ("a &lt; b", "x<br>y")
    assert pkg.notes[0].tags == ("tag1", "tag2")
    assert pkg.notes[1].fields == ("plain", "answer")
    assert pkg.notes[0].deck_path == ("words",)
    assert [nt.key for nt in pkg.notetypes] == ["basic"]


def test_columns_directive_maps_by_name(tmp_path: Path) -> None:
    text = "#separator:comma\n#columns:Extra,Back,Front\nextra1,b1,f1\n"
    pkg = read(tmp_path, "named.csv", text)
    assert pkg.notes[0].fields == ("f1", "b1")  # Front and Back found by name; Extra is no field
    text = "#notetype:Cloze\n#columns:Text,Back Extra\n{{c1::x}} is y,more\n"
    pkg = read(tmp_path, "cloze.csv", text)
    assert pkg.notetypes[0].kind == "cloze"
    assert pkg.notes[0].fields == ("{{c1::x}} is y", "more")


def test_row_columns_for_notetype_deck_and_guid(tmp_path: Path) -> None:
    text = (
        "#separator:semicolon\n#notetype column:1\n#deck column:2\n#guid column:3\n"
        "Basic;A::B;g-1;q;a\nCloze;C;g-2;{{c1::z}};back\n"
    )
    pkg = read(tmp_path, "mixed.csv", text)
    one, two = pkg.notes
    assert (one.guid, one.notetype_key, one.deck_path, one.fields) == (
        "g-1",
        "basic",
        ("A", "B"),
        ("q", "a"),
    )
    assert (two.guid, two.notetype_key, two.fields) == ("g-2", "cloze", ("{{c1::z}}", "back"))


def test_utf16_with_bom_and_colon_in_text(tmp_path: Path) -> None:
    pkg = read(tmp_path, "u16.csv", "﻿Note: a, b,answer\nNote: c, d,more\n", "utf-16")
    # The colon is not taken as the delimiter: the comma gives two columns in every row.
    assert pkg.notes[0].fields == ("Note: a", " b")
    pkg = read(tmp_path, "bom.csv", "﻿q,a\n", "utf-8")
    assert pkg.notes[0].fields == ("q", "a")


def test_row_with_empty_first_field_is_skipped_with_a_warning(tmp_path: Path) -> None:
    pkg = read(tmp_path, "gaps.csv", "q1,a1\n,orphan\nq2,a2\n")
    assert [n.fields[0] for n in pkg.notes] == ["q1", "q2"]
    assert [w.code for w in pkg.warnings] == ["W_NOTE_SKIPPED"]
