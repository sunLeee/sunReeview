"""Tests for scripts/check_licenses.py (Phase 1 exit check 7)."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("expr", "ok"),
    [
        ("MIT", True),
        ("BSD-3-Clause", True),
        ("Apache-2.0", True),
        ("PSF-2.0", True),
        ("Unlicense", True),
        ("MIT-0", True),
        ("Apache-2.0 OR GPL-2.0-or-later", True),
        ("GPL-2.0-or-later OR Apache-2.0", True),
        ("GPL-2.0-or-later", False),
        ("MPL-2.0", False),
        ("LGPL-3.0-or-later", False),
        ("MPL-2.0 AND (Apache-2.0 OR MIT)", False),
        ("Apache-2.0 AND BSD-3-Clause", True),
        ("(MIT OR GPL-3.0-only) AND BSD-2-Clause", True),
        ("MIT AND GPL-3.0-only", False),
        ("Totally-Unknown-1.0", False),
        ("GPL-2.0-or-later WITH Classpath-exception-2.0", False),
    ],
)
def test_expression_against_allow_list(check_licenses, expr: str, ok: bool) -> None:
    assert check_licenses.evaluate_expression(expr)[0] is ok


@pytest.mark.parametrize(
    ("name", "spdx"),
    [
        ("BSD 3-Clause License", "BSD-3-Clause"),
        ("Apache Software License", "Apache-2.0"),
        ("  mit   license ", "MIT"),
        ("LGPL-2.1-only", "LGPL-2.1-only"),
        ("some random words", None),
    ],
)
def test_normalize_license(check_licenses, name: str, spdx: str | None) -> None:
    assert check_licenses.normalize_license(name) == spdx


def test_or_records_the_allowed_side(check_licenses) -> None:
    ok, chosen = check_licenses.evaluate_expression("GPL-2.0-or-later OR Apache-2.0")
    assert ok and chosen == ["Apache-2.0"]


@pytest.mark.parametrize("expr", ["", "MIT OR", "(MIT", "MIT)", "AND MIT", "MIT MIT"])
def test_bad_expressions_raise(check_licenses, expr: str) -> None:
    with pytest.raises(check_licenses.ExpressionError):
        check_licenses.evaluate_expression(expr)


def test_allow_list_is_the_plan_list(check_licenses) -> None:
    # Plan v2 section 6.5 plus MIT-0 (added 2026-12-17 without a legal review, owner's choice).
    assert check_licenses.ALLOWED_SPDX == {
        "MIT",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "Apache-2.0",
        "PSF-2.0",
        "Unlicense",
        "MIT-0",
    }


def test_manual_license_is_used_only_when_metadata_is_empty(check_licenses) -> None:
    assert set(check_licenses.MANUAL_LICENSES) == {"clr-loader"}
    spdx, evidence = check_licenses.MANUAL_LICENSES["clr-loader"]
    assert spdx in check_licenses.ALLOWED_SPDX
    assert "LICENSE" in evidence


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


def test_mit_package_passes(check_licenses, fake_site: Path, tmp_path: Path) -> None:
    _fake_dist(fake_site, "fakemit", ["License-Expression: MIT"])
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["fakemit"]))
    assert [(p.name, p.ok) for p in report.packages] == [("fakemit", True)]


def test_gpl_package_fails(check_licenses, fake_site: Path, tmp_path: Path) -> None:
    _fake_dist(fake_site, "fakegpl", ["License-Expression: GPL-2.0-or-later"])
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["fakegpl"]))
    assert not report.packages[0].ok
    assert "allow list" in report.packages[0].reason


def test_missing_license_fails(check_licenses, fake_site: Path, tmp_path: Path) -> None:
    _fake_dist(fake_site, "fakenone", [])
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["fakenone"]))
    assert not report.packages[0].ok
    assert report.packages[0].reason == "license not found"


def test_classifier_and_license_field_fallbacks(
    check_licenses, fake_site: Path, tmp_path: Path
) -> None:
    _fake_dist(fake_site, "fakeclassifier", ["Classifier: License :: OSI Approved :: MIT License"])
    _fake_dist(fake_site, "fakefield", ["License: Apache 2.0"])
    report = check_licenses.shipped_closure(
        _project(tmp_path / "p", ["fakeclassifier", "fakefield"])
    )
    assert all(p.ok for p in report.packages)
    assert {p.source.split(" ")[0] for p in report.packages} == {"Classifier", "License"}


def test_long_license_text_uses_first_line(check_licenses, fake_site: Path, tmp_path: Path) -> None:
    text = "BSD 3-Clause License\n Copyright (c) 2014 Someone\n All rights reserved."
    _fake_dist(fake_site, "faketext", ["License: " + text.replace("\n", "\n        ")])
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["faketext"]))
    assert report.packages[0].ok


def test_transitive_dependency_is_visited(check_licenses, fake_site: Path, tmp_path: Path) -> None:
    _fake_dist(fake_site, "fakeparent", ["License-Expression: MIT"], ["fakechild"])
    _fake_dist(fake_site, "fakechild", ["License-Expression: AGPL-3.0-only"])
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["fakeparent"]))
    assert {p.name: p.ok for p in report.packages} == {"fakeparent": True, "fakechild": False}


def test_marker_false_dependency_is_skipped(
    check_licenses, fake_site: Path, tmp_path: Path
) -> None:
    project = _project(tmp_path / "p", ["nonexistent-pkg; sys_platform == 'nowhere'"])
    report = check_licenses.shipped_closure(project)
    assert report.packages == [] and report.errors == []
    assert len(report.skipped) == 1


def test_uninstalled_required_dependency_is_an_error(check_licenses, tmp_path: Path) -> None:
    report = check_licenses.shipped_closure(_project(tmp_path / "p", ["definitely-not-installed"]))
    assert len(report.errors) == 1


def test_simulated_platform_only_warns(check_licenses, tmp_path: Path) -> None:
    other = "win32" if sys.platform != "win32" else "linux"
    project = _project(tmp_path / "p", [f"definitely-not-installed; sys_platform == '{other}'"])
    report = check_licenses.shipped_closure(project, platform=other)
    assert report.errors == [] and len(report.warnings) == 1


# --------------------------------------------------------------------- vendor manifest


def _repo(tmp_path: Path, manifest: str = "vendor = []\n") -> Path:
    root = tmp_path / "repo"
    (root / "third_party").mkdir(parents=True)
    (root / "third_party" / "vendor.toml").write_text(manifest, encoding="utf-8")
    return root


def _entry(path: str, data: bytes, spdx: str = "MIT", **overrides: str) -> str:
    fields = {
        "name": "thing",
        "version": "1.0",
        "spdx": spdx,
        "url": "https://example.invalid/thing",
        "sha256": hashlib.sha256(data).hexdigest(),
        "path": path,
        **overrides,
    }
    body = "\n".join(f'{k} = "{v}"' for k, v in fields.items())
    return f"[[vendor]]\n{body}\n"


def test_empty_manifest_and_tree_pass(check_licenses, tmp_path: Path) -> None:
    assert check_licenses.check_vendor(_repo(tmp_path)) == []


def test_unlisted_vendor_file_fails(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "lib.js").write_bytes(b"x")
    problems = check_licenses.check_vendor(root)
    assert problems == ["vendored file not listed in vendor.toml: third_party/lib.js"]


def test_unlisted_file_under_src_vendor_dir_fails(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    target = root / "src" / "pkg" / "web" / "static" / "vendor" / "a.js"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x")
    assert any("not listed" in p for p in check_licenses.check_vendor(root))


def test_listed_file_passes(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "lib.js").write_bytes(b"data")
    (root / "third_party" / "vendor.toml").write_text(
        _entry("third_party/lib.js", b"data"), encoding="utf-8"
    )
    assert check_licenses.check_vendor(root) == []


def test_hash_mismatch_fails(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "lib.js").write_bytes(b"changed")
    (root / "third_party" / "vendor.toml").write_text(
        _entry("third_party/lib.js", b"data"), encoding="utf-8"
    )
    assert any("sha256" in p for p in check_licenses.check_vendor(root))


def test_listed_but_missing_file_fails(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "vendor.toml").write_text(
        _entry("third_party/gone.js", b"data"), encoding="utf-8"
    )
    assert any("does not exist" in p for p in check_licenses.check_vendor(root))


def test_disallowed_spdx_fails(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "lib.js").write_bytes(b"data")
    (root / "third_party" / "vendor.toml").write_text(
        _entry("third_party/lib.js", b"data", spdx="GPL-3.0-only"), encoding="utf-8"
    )
    assert any("spdx not allowed" in p for p in check_licenses.check_vendor(root))


def test_missing_field_fails(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "lib.js").write_bytes(b"data")
    (root / "third_party" / "vendor.toml").write_text(
        _entry("third_party/lib.js", b"data", url=""), encoding="utf-8"
    )
    assert any("missing field" in p and "url" in p for p in check_licenses.check_vendor(root))


def test_path_escape_and_anki_code_fail(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "vendor.toml").write_text(
        _entry("../outside.js", b"x") + _entry("third_party/anki/x.py", b"x"), encoding="utf-8"
    )
    problems = check_licenses.check_vendor(root)
    assert any("relative inside the repo" in p for p in problems)
    assert any("anki/aqt" in p for p in problems)


def test_bookkeeping_files_are_not_vendor_files(check_licenses, tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "third_party" / "ported.toml").write_text("ported = []\n", encoding="utf-8")
    (root / "third_party" / "README.md").write_text("notes\n", encoding="utf-8")
    assert check_licenses.check_vendor(root) == []


def test_cli_exit_codes(check_licenses, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    root = _repo(tmp_path)
    _project(root, [])
    assert check_licenses.main(["--root", str(root)]) == 0
    (root / "third_party" / "lib.js").write_bytes(b"x")
    assert check_licenses.main(["--root", str(root)]) == 1
    assert "FAIL" in capsys.readouterr().out
