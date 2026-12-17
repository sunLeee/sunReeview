"""The frozen V18 fixture (tests/fixtures/v18). Layout checks never need zstd.

Decompressing collection.anki21b needs zstd: stdlib compression.zstd on Python 3.14+, the
zstandard package (oracle group) below. The app's own zstd adapter is not decided until the
S3 spike, so that one test skips where no zstd is available and the skip is reported.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
APKG = ROOT / "tests" / "fixtures" / "v18" / "v18-small.apkg"
SNAPSHOT = ROOT / "tests" / "golden" / "import" / "v18-small.json"


def _has_zstd() -> bool:
    if sys.version_info >= (3, 14):
        return True
    try:
        import zstandard  # noqa: F401
    except ImportError:
        return False
    return True


def test_fixture_directory_holds_only_the_frozen_apkg() -> None:
    files = sorted(p.name for p in APKG.parent.iterdir())
    assert files == ["v18-small.apkg"]


def test_v18_zip_layout() -> None:
    with zipfile.ZipFile(APKG) as z:
        assert z.testzip() is None
        assert z.namelist() == ["meta", "collection.anki21b", "collection.anki2", "media"]
        assert z.read("meta") == b"\x08\x03"  # protobuf: version = 3 (V18)


def test_legacy_stub_inside_the_v18_package(tmp_path: Path) -> None:
    with zipfile.ZipFile(APKG) as z:
        stub = tmp_path / "stub.sqlite"
        stub.write_bytes(z.read("collection.anki2"))
    with closing(sqlite3.connect(stub)) as db:
        assert db.execute("select ver from col").fetchone() == (11,)
        assert db.execute("select count(*) from notes").fetchone() == (1,)


def test_decompressed_collection_matches_the_golden_snapshot(
    regen: ModuleType, tmp_path: Path
) -> None:
    if not _has_zstd():
        pytest.skip("no zstd on Python < 3.14 without zstandard (S3 spike pending)")
    db = regen.read_v18_collection(APKG, tmp_path / "collection.sqlite")
    with closing(sqlite3.connect(db)) as con:
        assert con.execute("select ver from col").fetchone() == (18,)
        assert con.execute("select count(*) from notes").fetchone() == (4,)
    snapshot = json.loads(SNAPSHOT.read_bytes().replace(b"\r\n", b"\n").decode("utf-8"))
    normalized = regen.normalize_v18_collection(db)
    assert normalized == snapshot["expected"]
