"""ensure_safe_path (requirement 7)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sunreeview.web.paths import UnsafePathError, ensure_safe_path


@pytest.fixture
def root(tmp_path: Path) -> Path:
    base = tmp_path / "root"
    (base / "sub").mkdir(parents=True)
    (base / "sub" / "f.txt").write_text("x", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("o", encoding="utf-8")
    return base


def test_plain_and_nested_paths_resolve_inside_the_root(root: Path) -> None:
    assert ensure_safe_path(root, "sub/f.txt") == (root / "sub" / "f.txt").resolve()
    assert ensure_safe_path(root, "./sub//f.txt") == (root / "sub" / "f.txt").resolve()
    assert ensure_safe_path(root, "missing.txt") == (root / "missing.txt").resolve()


@pytest.mark.parametrize("bad", ["", ".", "../outside.txt", "sub/f.txt:stream"])
def test_unsafe_paths_are_refused(root: Path, bad: str) -> None:
    with pytest.raises(UnsafePathError):
        ensure_safe_path(root, bad)


def test_symlink_to_a_file_outside_is_refused(root: Path, tmp_path: Path) -> None:
    (root / "link").symlink_to(tmp_path / "outside.txt")
    with pytest.raises(UnsafePathError):
        ensure_safe_path(root, "link")
