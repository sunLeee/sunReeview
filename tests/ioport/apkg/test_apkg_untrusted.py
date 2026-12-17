"""The apkg reader on hostile or damaged files."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from _apkg_helpers import write_v11_package

from sunreeview.ioport.apkg import ApkgReader, zstd_available
from sunreeview.ioport.model import ImportLimits, PackageImportError

NOTES = [(1, "g1", 10, "", "a\x1fb")]


def _read_error(path: Path, limits: ImportLimits | None = None) -> PackageImportError:
    reader = ApkgReader()
    with pytest.raises(PackageImportError) as info:
        reader.read(path) if limits is None else reader.read(path, limits)
    return info.value


def test_member_name_that_leaves_the_folder_is_refused(tmp_path: Path) -> None:
    path = write_v11_package(tmp_path / "p.apkg", NOTES)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("../evil", b"x")
    assert _read_error(path).code == "E_UNSAFE"


def test_media_name_with_a_path_is_refused(tmp_path: Path) -> None:
    path = write_v11_package(
        tmp_path / "p.apkg", NOTES, media={"0": b"x"}, media_map={"0": "../../outside.txt"}
    )
    assert _read_error(path).code == "E_UNSAFE"
    assert not (tmp_path.parent / "outside.txt").exists()


def test_compression_bomb_is_stopped_by_ratio_and_by_total_size(tmp_path: Path) -> None:
    path = write_v11_package(
        tmp_path / "p.apkg", NOTES, media={"0": bytes(16 << 20)}, media_map={"0": "z.bin"}
    )
    assert _read_error(path).code == "E_LIMIT"  # ratio of a single member
    small = write_v11_package(tmp_path / "q.apkg", NOTES)
    assert _read_error(small, ImportLimits(max_expanded_bytes=1024)).code == "E_LIMIT"


@pytest.mark.skipif(not zstd_available(), reason="no zstd")
def test_zstd_bomb_inside_a_v18_package_is_counted_while_decompressing(tmp_path: Path) -> None:
    try:
        from compression import zstd

        frame = zstd.compress(bytes(64 << 20))
    except ImportError:
        import zstandard

        frame = zstandard.ZstdCompressor().compress(bytes(64 << 20))
    path = tmp_path / "bomb.apkg"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("meta", b"\x08\x03")
        z.writestr("collection.anki21b", frame)
        z.writestr("media", b"")
    assert _read_error(path, ImportLimits(max_expanded_bytes=4 << 20)).code == "E_LIMIT"


def test_truncated_and_foreign_files_fail_with_a_stable_code(tmp_path: Path) -> None:
    path = write_v11_package(tmp_path / "p.apkg", NOTES)
    cut = tmp_path / "cut.apkg"
    cut.write_bytes(path.read_bytes()[:-40])
    assert _read_error(cut).code == "E_CORRUPT"
    text = tmp_path / "t.apkg"
    text.write_text("not a zip")
    assert _read_error(text).code == "E_FORMAT"
