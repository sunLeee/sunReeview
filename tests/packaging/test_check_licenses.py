"""Tests for scripts/check_licenses.py (Phase 1 exit check 7)."""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_real_repository_passes(check_licenses) -> None:
    code, summary = check_licenses.run(REPO_ROOT, None, strict=False)
    assert summary["vendor_problems"] == []
    assert [p for p in summary["packages"] if not p["ok"]] == []
    assert summary["errors"] == []
    assert code == 0


# ------------------------------------------------------------------ fake installed packages


def _fake_dist(base: Path, name: str, license_lines: list[str], requires: list[str] = ()) -> None:
    info = base / f"{name}-1.0.dist-info"
    info.mkdir(parents=True)
    lines = ["Metadata-Version: 2.4", f"Name: {name}", "Version: 1.0", *license_lines]
    lines += [f"Requires-Dist: {r}" for r in requires]
    (info / "METADATA").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _project(root: Path, deps: list[str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    quoted = ", ".join(f'"{d}"' for d in deps)
    path = root / "pyproject.toml"
    path.write_text(
        f'[project]\nname = "demo"\nversion = "0.0.1"\ndependencies = [{quoted}]\n',
        encoding="utf-8",
    )
    return path


@pytest.fixture
def fake_site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    site = tmp_path / "site"
    site.mkdir()
    monkeypatch.syspath_prepend(str(site))
    return site


def test_gpl_package_fails(check_licenses, fake_site: Path, tmp_path: Path) -> None:
    _fake_dist(fake_site, "fakegpl", ["License-Expression: GPL-2.0-or-later"])
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["fakegpl"]))
    assert not report.packages[0].ok
    assert "allow list" in report.packages[0].reason


# --------------------------------------------------------------------- vendor manifest
