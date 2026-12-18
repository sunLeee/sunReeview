"""Static checks of the packaging files. The real PyInstaller build runs in CI (packaging.yml)."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGING = REPO_ROOT / "packaging"


def test_spec_excludes_oracle_packages_and_ships_license() -> None:
    source = (PACKAGING / "sunreeview.spec").read_text(encoding="utf-8")
    for name in ("anki", "aqt", "merge3"):
        assert f'"{name}"' in source
    assert '"LICENSE"' in source and "SUNREEVIEW_NOTICE" in source


def test_every_schema_file_is_collected_by_the_spec_rule() -> None:
    from sunreeview import events

    folder = Path(events.SCHEMA_DIR)
    on_disk = sorted(p.name for p in folder.glob("*.json"))
    assert on_disk == sorted(events.SCHEMA_FILES)  # the glob in the spec finds exactly these


def test_bundle_carries_the_course_defaults_file() -> None:
    """The spec copies course_defaults.json next to course_config.py, where it is read."""
    source = (PACKAGING / "sunreeview.spec").read_text(encoding="utf-8")
    assert "course_defaults.json" in source and '"sunreeview/app"' in source
    assert (REPO_ROOT / "src" / "sunreeview" / "app" / "course_defaults.json").is_file()
