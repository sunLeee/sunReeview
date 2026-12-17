"""Portability: ``zoneinfo`` works from the ``tzdata`` package alone (plan v2 H15).

Windows has no system time-zone database, so the app depends on ``tzdata`` there
(``tzdata; sys_platform == 'win32'`` in pyproject.toml). On other machines the system database
normally hides that dependency, so these tests force the tzdata path: a child interpreter
empties ``zoneinfo.TZPATH`` before any lookup, which leaves the ``tzdata`` package as the only
source. If ``tzdata`` is not importable it is installed into a temporary directory with
``uv pip install --target``; when that is impossible (no network) the tests are skipped.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

_CHILD = textwrap.dedent(
    """
    import sys
    extra, mode = sys.argv[1], sys.argv[2]
    if extra:
        sys.path.insert(0, extra)
    if mode == "block":
        sys.modules["tzdata"] = None  # import tzdata now fails
    import zoneinfo
    zoneinfo.reset_tzpath(to=[])      # no system database: only the tzdata package remains
    assert zoneinfo.TZPATH == (), zoneinfo.TZPATH
    from datetime import datetime, timedelta, timezone
    try:
        seoul = zoneinfo.ZoneInfo("Asia/Seoul")
    except zoneinfo.ZoneInfoNotFoundError:
        print("NOTFOUND")
        raise SystemExit(3)
    assert seoul.utcoffset(datetime(2026, 12, 17)) == timedelta(hours=9)
    ny = zoneinfo.ZoneInfo("America/New_York")
    assert datetime(2026, 7, 1, tzinfo=ny).utcoffset() == timedelta(hours=-4)
    assert datetime(2026, 1, 1, tzinfo=ny).utcoffset() == timedelta(hours=-5)
    # Round trip through UTC across a DST change.
    aware = datetime(2026, 3, 8, 6, 59, tzinfo=timezone.utc).astimezone(ny)
    assert aware.utcoffset() == timedelta(hours=-5)
    aware = datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc).astimezone(ny)
    assert aware.utcoffset() == timedelta(hours=-4)
    import tzdata
    print("OK", tzdata.IANA_VERSION)
    """
)


def _run_child(extra_path: str, mode: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", _CHILD, extra_path, mode],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.fixture(scope="module")
def tzdata_path(tmp_path_factory: pytest.TempPathFactory) -> str:
    """Directory to put on sys.path so ``import tzdata`` works ('' if already importable)."""
    probe = subprocess.run(
        [sys.executable, "-c", "import tzdata"], capture_output=True, timeout=60, check=False
    )
    if probe.returncode == 0:
        return ""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("tzdata is not installed and uv is not available to install it")
    target = tmp_path_factory.mktemp("tzdata_target")
    result = subprocess.run(
        [
            uv,
            "pip",
            "install",
            "--quiet",
            "--python",
            sys.executable,
            "--target",
            str(target),
            "tzdata",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip(f"could not install tzdata: {result.stderr.strip()[-200:]}")
    return str(target)


def test_zoneinfo_works_from_tzdata_package_alone(tzdata_path: str) -> None:
    result = _run_child(tzdata_path, "use")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("OK ")


def test_forced_path_really_depends_on_tzdata(tzdata_path: str) -> None:
    """Control: with the tzdata package blocked and no system path, lookups must fail."""
    result = _run_child(tzdata_path, "block")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "NOTFOUND" in result.stdout


def test_pyproject_requires_tzdata_on_windows_only() -> None:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = [d.replace(" ", "") for d in data["project"]["dependencies"]]
    assert "tzdata;sys_platform=='win32'" in deps
