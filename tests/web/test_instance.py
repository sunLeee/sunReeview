"""Single-instance lock and app data folder (requirement 6)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sunreeview.web import instance
from sunreeview.web.instance import InstanceLock, app_data_dir


def test_second_lock_is_refused_until_the_first_is_released(tmp_path: Path) -> None:
    first, second = InstanceLock(tmp_path), InstanceLock(tmp_path)
    assert first.acquire()
    try:
        assert not second.acquire()
    finally:
        first.release()
    assert second.acquire()
    second.release()


def test_info_round_trip_and_cleanup(tmp_path: Path) -> None:
    lock = InstanceLock(tmp_path)
    assert lock.read_info() is None
    assert lock.acquire()
    lock.write_info(4321)
    info = lock.read_info()
    assert info is not None and info["port"] == 4321
    assert "token" not in lock.info_path.read_text(encoding="utf-8").lower()
    lock.release()
    assert not lock.info_path.exists()


def test_garbage_info_is_ignored(tmp_path: Path) -> None:
    lock = InstanceLock(tmp_path)
    lock.info_path.write_text("{not json", encoding="utf-8")
    assert lock.read_info() is None
    lock.info_path.write_text('{"port": "x"}', encoding="utf-8")
    assert lock.read_info() is None


def test_lock_file_name_follows_the_plan(tmp_path: Path) -> None:
    assert InstanceLock(tmp_path).lock_path.name == "instance.lock"


def test_app_data_dir_per_platform(tmp_path: Path) -> None:
    home = str(tmp_path)
    assert app_data_dir({"HOME": home}, "darwin") == (
        tmp_path / "Library" / "Application Support" / "sunreeview"
    )
    assert app_data_dir({"HOME": home}, "linux") == tmp_path / ".local" / "share" / "sunreeview"
    assert app_data_dir({"HOME": home, "XDG_DATA_HOME": "/x"}, "linux") == Path("/x/sunreeview")
    assert app_data_dir({"HOME": home, "APPDATA": "/a"}, "win32") == Path("/a/sunreeview")
    assert app_data_dir({"HOME": home}, "win32") == (
        tmp_path / "AppData" / "Roaming" / "sunreeview"
    )


def test_data_dir_override(tmp_path: Path) -> None:
    assert app_data_dir({instance.DATA_DIR_ENV: str(tmp_path / "d")}, "linux") == tmp_path / "d"


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
def test_default_is_below_a_sunreeview_folder(platform: str, tmp_path: Path) -> None:
    assert app_data_dir({"HOME": str(tmp_path)}, platform).name == "sunreeview"
