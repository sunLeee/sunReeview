"""Tests for scripts/check_dist.py (Phase 1 exit check 6)."""

from __future__ import annotations

import io
import shutil
import tarfile
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def test_clean_archives_pass(check_dist, tmp_path: Path) -> None:
    problems, info = check_dist.check_dir(_dist(tmp_path, CLEAN_SDIST, CLEAN_WHEEL))
    assert problems == []
    assert len(info) == 2 and all("files: 0" in line for line in info)


@pytest.mark.parametrize("sub", ["tests/oracle/test_smoke.py", "tests/golden/smoke/s4.json"])
def test_forbidden_file_in_sdist_fails(check_dist, tmp_path: Path, sub: str) -> None:
    dist = _dist(tmp_path, [*CLEAN_SDIST, f"demo-1.0/{sub}"], CLEAN_WHEEL)
    problems, info = check_dist.check_dir(dist)
    assert any("forbidden file" in p and sub in p for p in problems)
    assert any("files: 1" in line for line in info)


def test_forbidden_file_in_wheel_fails(check_dist, tmp_path: Path) -> None:
    dist = _dist(tmp_path, CLEAN_SDIST, [*CLEAN_WHEEL, "tests/oracle/conftest.py"])
    assert any("forbidden file" in p for p in check_dist.check_dir(dist)[0])


def test_similar_names_are_not_forbidden(check_dist) -> None:
    for member in ["demo/tests/oracle_helpers.py", "demo/tests/goldenrod/a.py", "demo/oracle/a.py"]:
        assert check_dist.member_problems("a", member, True) == []


def test_directory_entries_do_not_count(check_dist) -> None:
    assert check_dist.member_problems("a", "demo/tests/oracle/", False) == []


def test_oracle_packages_fail(check_dist, tmp_path: Path) -> None:
    dist = _dist(tmp_path, CLEAN_SDIST, [*CLEAN_WHEEL, "anki/__init__.py"])
    assert any("oracle package" in p for p in check_dist.check_dir(dist)[0])
    dist2 = tmp_path / "d2"
    dist2.mkdir()
    _make_sdist(dist2 / "demo-1.0.tar.gz", [*CLEAN_SDIST, "demo-1.0/src/aqt/x.py"])
    _make_wheel(dist2 / "demo-1.0-py3-none-any.whl", CLEAN_WHEEL)
    assert any("oracle package" in p for p in check_dist.check_dir(dist2)[0])


def test_missing_license_fails(check_dist, tmp_path: Path) -> None:
    dist = _dist(tmp_path, ["demo-1.0/src/sunreeview/__init__.py"], CLEAN_WHEEL)
    assert any("LICENSE is missing" in p for p in check_dist.check_dir(dist)[0])


def test_missing_archives_fail(check_dist, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    problems, _ = check_dist.check_dir(empty)
    assert len(problems) == 2


def test_cli_with_dist_dir(check_dist, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    dist = _dist(tmp_path, [*CLEAN_SDIST, "demo-1.0/tests/oracle/x.py"], CLEAN_WHEEL)
    assert check_dist.main(["--dist-dir", str(dist)]) == 1
    assert "FAIL" in capsys.readouterr().out
    clean = tmp_path / "clean"
    clean.mkdir()
    _make_sdist(clean / "demo-1.0.tar.gz", CLEAN_SDIST)
    _make_wheel(clean / "demo-1.0-py3-none-any.whl", CLEAN_WHEEL)
    assert check_dist.main(["--dist-dir", str(clean)]) == 0


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is required to build")
def test_real_build_has_no_oracle_or_golden_files(check_dist, tmp_path: Path) -> None:
    out = tmp_path / "dist"
    out.mkdir()
    try:
        check_dist.build(out, REPO_ROOT)
    except SystemExit as exc:
        if check_dist.looks_like_network_failure(str(exc)):
            pytest.skip("uv build needs the network to fetch the build backend")
        raise
    problems, _ = check_dist.check_dir(out)
    assert problems == []


def test_network_failures_are_told_apart_from_build_errors(check_dist) -> None:
    offline = "Packages were unavailable because the network was disabled"
    assert check_dist.looks_like_network_failure(offline)
    assert check_dist.looks_like_network_failure("error sending request for url (https://x)")
    assert not check_dist.looks_like_network_failure("error: pyproject.toml is invalid")


def test_build_reports_failure_output_in_the_exit_message(
    check_dist, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 2, stdout="network was disabled\n")

    monkeypatch.setattr(check_dist.subprocess, "run", fake_run)
    with pytest.raises(SystemExit) as info:
        check_dist.build(tmp_path, REPO_ROOT)
    assert check_dist.looks_like_network_failure(str(info.value))


@pytest.mark.parametrize(
    "member",
    [
        "demo-1.0/.hypothesis/constants/abc",
        "demo-1.0/.mypy_cache/3.11/x.json",
        "demo-1.0/tests/golden_tests/test_x.py",
        "demo-1.0/tests/fixtures/v18/v18-small.apkg",
        "demo-1.0/scripts/regen_golden.py",
    ],
)
def test_oracle_derived_files_and_tool_caches_are_refused(check_dist, member: str) -> None:
    assert check_dist.member_problems("sdist", member, True) != []


def test_the_pyproject_excludes_match_the_gate() -> None:
    """Every folder that the gate refuses is also excluded from the sdist."""
    import tomllib

    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    excluded = set(config["tool"]["hatch"]["build"]["targets"]["sdist"]["exclude"])
    for path in (
        "/.hypothesis",
        "/.mypy_cache",
        "/.pytest_cache",
        "/.ruff_cache",
        "/tests/golden_tests",
        "/tests/fixtures/v18",
        "/scripts/regen_golden.py",
    ):
        assert path in excluded, path
