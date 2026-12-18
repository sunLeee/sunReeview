"""Scenario test of scripts/smoke_bundle.py against the source install (no bundle)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "smoke_bundle.py"

SCRIPT_NAME = "sunreeview.exe" if sys.platform == "win32" else "sunreeview"


def test_smoke_script_passes_on_the_source_install() -> None:
    """The console script of this environment passes every smoke check."""
    exe = Path(sys.executable).parent / SCRIPT_NAME
    if not exe.is_file():
        pytest.skip("no sunreeview console script next to the interpreter")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), str(exe)],
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-500:]
    assert "FAIL" not in done.stdout
    assert "Traceback" not in done.stderr
