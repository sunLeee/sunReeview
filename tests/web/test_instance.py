"""Single-instance lock and app data folder (requirement 6)."""

from __future__ import annotations

from pathlib import Path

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


def test_app_data_dir_per_platform(tmp_path: Path) -> None:
    home = str(tmp_path)
    assert app_data_dir({"HOME": home}, "darwin") == (
        tmp_path / "Library" / "Application Support" / "sunReeview"
    )
    assert app_data_dir({"HOME": home}, "linux") == tmp_path / ".local" / "share" / "sunreeview"
    assert app_data_dir({"HOME": home, "XDG_DATA_HOME": "/x"}, "linux") == Path("/x/sunreeview")
    # Windows keeps data under Local, never Roaming, even when APPDATA is set.
    assert app_data_dir({"HOME": home, "LOCALAPPDATA": "/l", "APPDATA": "/r"}, "win32") == Path(
        "/l/sunreeview"
    )
    assert app_data_dir({"HOME": home, "APPDATA": "/r"}, "win32") == (
        tmp_path / "AppData" / "Local" / "sunreeview"
    )
