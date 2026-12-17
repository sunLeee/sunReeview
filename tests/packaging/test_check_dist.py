"""Tests for scripts/check_dist.py (Phase 1 exit check 6)."""

from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

import pytest


def _make_sdist(path: Path, names: list[str]) -> None:
    with tarfile.open(path, "w:gz") as tar:
        for name in names:
            data = b"x"
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def _make_wheel(path: Path, names: list[str]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            zf.writestr(name, "x")


def _dist(tmp_path: Path, sdist_names: list[str], wheel_names: list[str]) -> Path:
    out = tmp_path / "dist"
    out.mkdir()
    _make_sdist(out / "demo-1.0.tar.gz", sdist_names)
    _make_wheel(out / "demo-1.0-py3-none-any.whl", wheel_names)
    return out


CLEAN_SDIST = ["demo-1.0/LICENSE", "demo-1.0/src/sunreeview/__init__.py", "demo-1.0/tests/a.py"]
CLEAN_WHEEL = ["sunreeview/__init__.py", "demo-1.0.dist-info/licenses/LICENSE"]


def test_cli_with_dist_dir(check_dist, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    dist = _dist(tmp_path, [*CLEAN_SDIST, "demo-1.0/tests/oracle/x.py"], CLEAN_WHEEL)
    assert check_dist.main(["--dist-dir", str(dist)]) == 1
    assert "FAIL" in capsys.readouterr().out
    clean = tmp_path / "clean"
    clean.mkdir()
    _make_sdist(clean / "demo-1.0.tar.gz", CLEAN_SDIST)
    _make_wheel(clean / "demo-1.0-py3-none-any.whl", CLEAN_WHEEL)
    assert check_dist.main(["--dist-dir", str(clean)]) == 0
