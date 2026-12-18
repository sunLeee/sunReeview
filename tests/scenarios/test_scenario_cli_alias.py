"""Scenario 'short start': ``./sr --version`` prints the version; ``sr`` is the same entry."""

from __future__ import annotations

import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.mark.skipif(os.name == "nt" or shutil.which("uv") is None, reason="needs POSIX sh and uv")
def test_sr_wrapper_prints_the_version_from_any_directory(tmp_path: Path) -> None:
    result = subprocess.run(
        [str(ROOT / "sr"), "--version"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == f"sunreeview {PYPROJECT['project']['version']}\n"


def test_sr_and_sunreeview_share_one_entry_point() -> None:
    scripts = PYPROJECT["project"]["scripts"]
    assert scripts["sr"] == scripts["sunreeview"] == "sunreeview:main"
