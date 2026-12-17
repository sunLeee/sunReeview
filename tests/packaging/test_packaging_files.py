"""Static checks of the packaging files. The real PyInstaller build runs in CI (packaging.yml)."""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGING = REPO_ROOT / "packaging"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"pkg_{name}", PACKAGING / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_spec_is_valid_python_and_onedir_only() -> None:
    source = (PACKAGING / "sunreeview.spec").read_text(encoding="utf-8")
    ast.parse(source)
    assert "exclude_binaries=True" in source  # EXE without binaries + COLLECT = onedir
    assert "COLLECT(" in source
    # In a onefile build a.binaries/a.datas are passed to EXE; here they only go to COLLECT.
    exe_call = source[source.index("EXE(") : source.index("main_a =")]
    assert "a.binaries" not in exe_call and "a.datas" not in exe_call
    assert not re.search(r"--onefile|onefile\s*=\s*True|-F\b", source.replace("onefile is not", ""))


def test_spec_excludes_oracle_packages_and_ships_license() -> None:
    source = (PACKAGING / "sunreeview.spec").read_text(encoding="utf-8")
    for name in ("anki", "aqt", "merge3"):
        assert f'"{name}"' in source
    assert '"LICENSE"' in source and "SUNREEVIEW_NOTICE" in source


def test_spec_does_not_sign_by_default() -> None:
    source = (PACKAGING / "sunreeview.spec").read_text(encoding="utf-8")
    assert 'os.environ.get("SUNREEVIEW_CODESIGN_IDENTITY") or None' in source


def test_entry_runs_the_serve_command_through_the_launcher() -> None:
    # The frozen app and `python -m sunreeview.web` share one start path (`sunreeview serve`).
    tree = ast.parse((PACKAGING / "entry.py").read_text(encoding="utf-8"))
    imports = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert any(n.module == "sunreeview.web.launcher" for n in imports)


def test_build_script_parses_options() -> None:
    build = _load("build")
    assert build.MAX_BUNDLE_MB == 250
    with pytest.raises(SystemExit) as info:
        build.main(["--help"])
    assert info.value.code == 0


def test_scan_bundle_flags_forbidden_names(tmp_path: Path) -> None:
    build = _load("build")
    (tmp_path / "_internal" / "anki").mkdir(parents=True)
    (tmp_path / "_internal" / "merge3.cpython-311-darwin.so").write_bytes(b"x")
    (tmp_path / "_internal" / "git").write_bytes(b"x")
    (tmp_path / "_internal" / "starlette").mkdir()
    (tmp_path / "LICENSE").write_text("x")
    scan = build.scan_bundle(tmp_path)
    assert len(scan["forbidden"]) == 3
    assert scan["present"] == ["LICENSE"] and scan["missing"] == ["NOTICE"]


def test_scan_bundle_clean(tmp_path: Path) -> None:
    build = _load("build")
    (tmp_path / "_internal" / "starlette").mkdir(parents=True)
    (tmp_path / "LICENSE").write_text("x")
    (tmp_path / "NOTICE").write_text("x")
    assert build.scan_bundle(tmp_path) == {
        "forbidden": [],
        "dev_only": [],
        "present": ["LICENSE", "NOTICE"],
        "missing": [],
    }


def test_dir_size_counts_files(tmp_path: Path) -> None:
    build = _load("build")
    (tmp_path / "a").write_bytes(b"123")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b").write_bytes(b"45")
    assert build.dir_size(tmp_path) == (5, 2)


def _good_result() -> dict:
    return {
        "start_runs": [{"ok": True}],
        "scan": {"forbidden": [], "dev_only": [], "missing": []},
        "bundle_mb": 40.0,
    }


def test_verdict(tmp_path: Path) -> None:
    build = _load("build")
    good = _good_result()
    assert build.verdict(good, False) == 0
    assert build.verdict({**good, "bundle_mb": 300.0}, False) == build.EXIT_TOO_BIG
    assert build.verdict({**good, "bundle_mb": 300.0}, True) == 0
    assert build.verdict({**good, "start_runs": [{"ok": False}]}, True) == build.EXIT_FAIL
    bad_scan = {"forbidden": ["anki"], "dev_only": [], "missing": []}
    assert build.verdict({**good, "scan": bad_scan}, True) == build.EXIT_FAIL


GOOD_PROBE = {
    "sqlite": {"ok": True},
    "schema": {"ok": True},
    "tzdata": {"ok": True},
    "zstandard": {"ok": True},
}


def test_verdict_reads_the_probe() -> None:
    """Review finding packaging-1: a bad probe result must fail the build."""
    build = _load("build")
    base = {**_good_result(), "installed": {"tzdata": True, "zstandard": True}}
    assert build.verdict({**base, "probe": GOOD_PROBE}, False) == 0
    for name in ("sqlite", "schema", "tzdata", "zstandard"):
        broken = {**GOOD_PROBE, name: {"ok": False}}
        assert build.verdict({**base, "probe": broken}, False) == build.EXIT_FAIL, name
    # installed in the build environment but not in the bundle (ok is None) is a failure
    gone = {**GOOD_PROBE, "zstandard": {"ok": None, "reason": "not in the bundle"}}
    assert build.verdict({**base, "probe": gone}, False) == build.EXIT_FAIL
    assert build.verdict({**base, "probe": {"error": "probe timed out"}}, False) == build.EXIT_FAIL


def test_optional_packages_are_only_required_when_installed_or_asked_for() -> None:
    build = _load("build")
    probe = {**GOOD_PROBE, "tzdata": {"ok": False}, "zstandard": {"ok": None}}
    plain = {**_good_result(), "probe": probe, "installed": {"tzdata": False, "zstandard": False}}
    assert build.verdict(plain, False) == 0  # a default macOS or Linux run has neither
    assert build.verdict(plain, False, ("tzdata",)) == build.EXIT_FAIL
    assert build.verdict(plain, False, ("zstandard",)) == build.EXIT_FAIL
    assert build.verdict(_good_result(), False, ("tzdata",)) == build.EXIT_FAIL  # no probe


def test_verdict_fails_on_dev_only_packages_in_the_bundle() -> None:
    build = _load("build")
    scan = {"forbidden": [], "dev_only": ["_internal/yaml"], "missing": []}
    assert build.verdict({**_good_result(), "scan": scan}, False) == build.EXIT_FAIL


def test_scan_bundle_finds_dev_only_packages(tmp_path: Path) -> None:
    build = _load("build")
    (tmp_path / "_internal" / "yaml").mkdir(parents=True)
    (tmp_path / "_internal" / "_pytest").mkdir()
    (tmp_path / "_internal" / "uvicorn").mkdir()
    scan = build.scan_bundle(tmp_path)
    assert sorted(scan["dev_only"]) == ["_internal/_pytest", "_internal/yaml"]


def test_build_script_has_the_require_flags() -> None:
    build = _load("build")
    parser_source = (PACKAGING / "build.py").read_text(encoding="utf-8")
    assert "--require-tzdata" in parser_source and "--require-zstandard" in parser_source
    assert build.OPTIONAL_PROBED == ("tzdata", "zstandard")


def test_spec_collects_the_schema_files_and_excludes_dev_packages() -> None:
    """Review findings packaging-2 and packaging-3."""
    source = (PACKAGING / "sunreeview.spec").read_text(encoding="utf-8")
    assert '"sunreeview/schema"' in source  # destination next to the frozen events module
    for name in ("_rsbridge", "_pytest", "yaml", "pytest", "hypothesis"):
        assert f'"{name}"' in source, name


def test_every_schema_file_is_collected_by_the_spec_rule() -> None:
    from sunreeview import events

    folder = Path(events.SCHEMA_DIR)
    on_disk = sorted(p.name for p in folder.glob("*.json"))
    assert on_disk == sorted(events.SCHEMA_FILES)  # the glob in the spec finds exactly these


def test_probe_checks_the_schema_files() -> None:
    probe = _load("probe_entry")
    report = probe.check_schema()
    assert report["ok"] is True and report["files"] == 7


def test_probe_entry_reports_json(capsys: pytest.CaptureFixture) -> None:
    probe = _load("probe_entry")
    assert probe.main() == 0
    import json

    report = json.loads(capsys.readouterr().out)
    assert report["sqlite"]["ok"] is True
    assert report["frozen"] is False
