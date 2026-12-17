"""Scenarios B and H of the local backend: importing twice and importing hostile files."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest
from _local_helpers import TZ, Clock, write_csv_folder, write_v11_apkg

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.backend import ImportFailedError, NotFoundError


def _open(tmp_path: Path) -> LocalBackend:
    return LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)


def _tree(root: Path) -> dict[str, str]:
    """Every file below ``root`` with the hash of its bytes."""
    return {
        str(p.relative_to(root)): hashlib.sha1(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        # The writer lock file is byte-range locked on Windows: no other handle may read it.
        if p.is_file() and p.name != "lock"
    }


def test_importing_the_same_sources_again_makes_no_duplicates(tmp_path: Path) -> None:
    backend = _open(tmp_path)
    (tmp_path / "in").mkdir()
    apkg = write_v11_apkg(tmp_path / "in" / "words.apkg")
    folder = write_csv_folder(tmp_path / "csv")

    first = backend.import_file(apkg)
    assert first.notes_added == 6 and first.notes_skipped == 0
    csv_first = backend.import_file(folder)
    assert csv_first.source_format == "folder" and csv_first.notes_added == 5
    assert csv_first.decks == ("Spanish", "Spanish::Verbs")
    snapshot = _tree(tmp_path / "data")
    totals = {d.name: d.total_cards for d in backend.list_decks()}
    assert totals["Spanish"] == 5 and totals["Spanish::Verbs"] == 3 and totals["Lang"] == 7

    # The second import finds every note by its guid and writes nothing new.
    second = backend.import_file(apkg)
    csv_second = backend.import_file(folder)
    assert (second.notes_added, second.notes_skipped) == (0, 6)
    assert (csv_second.notes_added, csv_second.notes_skipped) == (0, 5)
    assert {d.name: d.total_cards for d in backend.list_decks()} == totals
    assert _tree(tmp_path / "data") == snapshot

    # A new row adds one note and leaves the others alone.
    (folder / "words.csv").write_text("hola,hello\ngracias,thanks\nadios,bye\n", "utf-8")
    third = backend.import_file(folder)
    assert (third.notes_added, third.notes_updated, third.notes_skipped) == (1, 0, 5)
    assert {d.name: d.total_cards for d in backend.list_decks()}["Spanish"] == 6
    # A restart reads the same collection from the files.
    backend.close()
    backend = _open(tmp_path)
    assert {d.name: d.total_cards for d in backend.list_decks()}["Spanish"] == 6
    backend.close()


def test_media_of_a_package_is_served_by_name(tmp_path: Path) -> None:
    backend = _open(tmp_path)
    apkg = write_v11_apkg(tmp_path / "pic.apkg", {"0": b"\x89PNG data"})
    # The media list names member "0" as Cat.PNG.
    with zipfile.ZipFile(apkg) as z:
        members = {n: z.read(n) for n in z.namelist() if n != "media"}
    with zipfile.ZipFile(apkg, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
        z.writestr("media", '{"0": "Cat.PNG"}')
    assert backend.import_file(apkg).media_added == 1
    assert backend.media_path("Cat.PNG").read_bytes() == b"\x89PNG data"
    for bad in ("../x", "missing.png", "..%2f..%2fetc", "a/b"):
        with pytest.raises(NotFoundError):
            backend.media_path(bad)
    backend.close()


def test_a_hostile_package_is_refused_and_writes_nothing_outside_the_data_folder(
    tmp_path: Path,
) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    evil = write_v11_apkg(inbox / "evil.apkg")
    with zipfile.ZipFile(evil, "a") as z:
        z.writestr("../escape.txt", b"owned")
        z.writestr("../../escape2.txt", b"owned")
    with zipfile.ZipFile(inbox / "media-evil.apkg", "w") as z:
        z.writestr("collection.anki2", b"not a database")
        z.writestr("media", '{"0": "../../media-escape.png"}')
        z.writestr("0", b"x")
    (inbox / "fake.apkg").write_bytes(b"this is not a zip file")
    (inbox / "plain.exe").write_bytes(b"MZ")

    before_outside = _tree(tmp_path)
    backend = _open(tmp_path)
    after_start = _tree(tmp_path / "data")
    for name in ("evil.apkg", "media-evil.apkg", "fake.apkg", "plain.exe"):
        with pytest.raises(ImportFailedError) as caught:
            backend.import_file(inbox / name)
        assert caught.value.detail["code"] in {"E_UNSAFE", "E_CORRUPT", "E_FORMAT"}
        assert str(tmp_path) not in caught.value.message
    # Nothing was written below the data folder and nothing outside it.
    assert _tree(tmp_path / "data") == after_start
    outside = {k: v for k, v in _tree(tmp_path).items() if Path(k).parts[0] != "data"}
    assert outside == before_outside
    assert not list(tmp_path.glob("**/escape*.txt")) and not list(tmp_path.glob("**/media-escape*"))
    assert backend.list_decks() == [] and backend.next_card().card is None
    backend.close()
