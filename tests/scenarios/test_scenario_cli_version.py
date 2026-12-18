"""Scenario 'version': ``sunreeview --version`` prints the pyproject version and exits with 0.

The frozen app starts through ``sunreeview.web.launcher`` and not through ``cli``, so the
same flag is checked there too.
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from sunreeview.web import launcher

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def project_version() -> str:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]


def test_version_flag_prints_the_pyproject_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "sunreeview", "--version"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == f"sunreeview {project_version()}\n"


def test_frozen_entry_prints_the_same_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert launcher.main(["--version"]) == 0
    assert capsys.readouterr().out == f"sunreeview {project_version()}\n"


def test_short_wrapper_and_alias_reach_the_same_entry(tmp_path: Path) -> None:
    scripts = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["sr"] == scripts["sunreeview"]
    wrapper = "sr.cmd" if sys.platform == "win32" else "sr"
    result = subprocess.run(
        [str(PYPROJECT.parent / wrapper), "--version"],
        cwd=tmp_path,  # the wrapper must move to the repository root by itself
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == f"sunreeview {project_version()}\n"
