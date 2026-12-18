"""Helpers of the open enrollment scenarios: run the real validator zipapp against the fake."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def sweep_pyz(base: str, repo: str, token: str, main_files: dict[str, bytes], tmp: Path) -> str:
    """Run ``tools/validate.pyz`` of the operator repository once and return its output.

    The archive is taken from the files of ``main``, so the test runs what the operator ships.
    ``-S -I`` leaves out site-packages: the archive must work with the standard library alone.
    """
    pyz = tmp / "validate.pyz"
    pyz.write_bytes(main_files["tools/validate.pyz"])
    env = {"PYTHONPATH": "", "SUNREEVIEW_TEST_ENROLL_TOKEN": token}
    if "SYSTEMROOT" in os.environ:  # Windows needs it to open any socket
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    cmd = [sys.executable, "-S", "-I", str(pyz), "--repo", repo, "--api-base", base]
    done = subprocess.run(
        [*cmd, "--token-env", "SUNREEVIEW_TEST_ENROLL_TOKEN", "--once"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert token not in done.stdout + done.stderr
    return done.stdout
