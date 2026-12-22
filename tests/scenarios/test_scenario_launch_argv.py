"""Scenario lane 'window': the launch value never reaches the browser's command line.

Chrome and Edge app mode get the ``file://`` URL of a private redirect page. No real browser:
Popen is a fake. The page is checked for its mode, its folder, its content, and for the moment
it is deleted.
"""

from __future__ import annotations

import logging
import re
import stat
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from sunreeview.app import appwindow
from sunreeview.web.security import SecurityPolicy, TokenStore

POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
CHROME = Path("/x/chrome")


class FakeProcess:
    """Stands in for ``subprocess.Popen``; ``alive`` says whether the window is still open."""

    def __init__(self, args: list[str]) -> None:
        self.args = args
        self.pid = 4242
        self.alive = True

    def poll(self) -> int | None:
        return None if self.alive else 0

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def terminate(self) -> None:
        self.alive = False

    def kill(self) -> None:
        self.alive = False


def _policy() -> SecurityPolicy:
    return SecurityPolicy(port=4321, tokens=TokenStore())


def _launch_value(policy: SecurityPolicy) -> str:
    value = policy.tokens.launch_value
    assert value is not None
    return value


def _pages(data_dir: Path) -> list[Path]:
    return sorted((data_dir / appwindow.LAUNCH_PAGE_DIR_NAME).glob("*.html"))


@POSIX_ONLY
def test_page_is_private_and_unique_and_argv_and_logs_hold_no_value(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The page is 0600 in a 0700 folder, redirects by refresh and link, argv names only it."""
    policy = _policy()
    value = _launch_value(policy)
    started: list[FakeProcess] = []

    def fake_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        started.append(FakeProcess(args))
        return started[-1]

    with caplog.at_level(logging.DEBUG):
        _process, page = appwindow.start_app_window(
            CHROME,
            policy,
            tmp_path,
            popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        )
        policy.tokens.reissue_launch()
        _process2, page2 = appwindow.start_app_window(
            CHROME,
            policy,
            tmp_path,
            popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        )

    folder = tmp_path / appwindow.LAUNCH_PAGE_DIR_NAME
    assert page.parent == folder and page2.parent == folder
    assert page != page2  # a random name each time
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stat.S_IMODE(page.stat().st_mode) == 0o600

    text = page.read_text(encoding="utf-8")
    target = f"http://127.0.0.1:4321/?launch={value}"
    assert f'<meta http-equiv="refresh" content="0;url={target}">' in text
    assert f'<a href="{target}">' in text
    assert "<script" not in text

    for process in started:
        joined = " ".join(process.args)
        assert "launch=" not in joined
        assert value not in joined
    assert started[0].args[1] == f"--app={page.as_uri()}"
    assert started[0].args[1].startswith("--app=file:///")
    assert not re.search(r"launch=|[A-Za-z0-9_-]{43}", started[0].args[1])
    assert value not in caplog.text


def test_page_is_deleted_when_the_value_is_spent_and_when_the_window_closes(
    tmp_path: Path,
) -> None:
    """Spent value: gone while the window runs. Window closed or start failed: gone at once."""
    server_thread = threading.Thread(target=threading.Event().wait, args=(10,), daemon=True)
    server_thread.start()
    policy = _policy()
    value = _launch_value(policy)
    started: list[FakeProcess] = []
    page_seen: list[Path] = []

    def fake_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        started.append(FakeProcess(args))
        page_seen.extend(_pages(tmp_path))
        return started[-1]

    def load_then_close() -> None:
        while not started:
            threading.Event().wait(0.01)
        assert _pages(tmp_path) == page_seen  # not loaded yet: the page is still there
        assert policy.tokens.consume_launch(value)  # the window loaded the page
        for _ in range(100):
            if not _pages(tmp_path):
                break
            threading.Event().wait(0.05)
        assert _pages(tmp_path) == []  # deleted while the window is still open
        started[0].alive = False

    closer = threading.Thread(target=load_then_close)
    closer.start()
    assert appwindow.run_app_window(
        CHROME,
        policy,
        tmp_path,
        threading.Event(),
        server_thread,
        popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        window_counter=lambda pid: None,
    )
    closer.join()
    assert len(page_seen) == 1 and not page_seen[0].exists()

    # The window closes before the page was used (stop signal): the page does not stay.
    stop_now = threading.Event()
    stop_now.set()
    unused = _policy()
    assert appwindow.run_app_window(
        CHROME,
        unused,
        tmp_path,
        stop_now,
        server_thread,
        popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        window_counter=lambda pid: None,
    )
    assert _pages(tmp_path) == []
    assert unused.tokens.launch_value is not None  # still unspent, yet the page is gone

    # The browser cannot start: no page is left behind.
    def broken_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        raise OSError("no such file")

    with pytest.raises(OSError, match="no such file"):
        appwindow.start_app_window(
            CHROME,
            _policy(),
            tmp_path,
            popen=broken_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        )
    assert _pages(tmp_path) == []


def test_stale_pages_of_an_earlier_run_are_removed_at_start(tmp_path: Path) -> None:
    """A page left by a killed run is deleted when the next run opens its window."""
    server_thread = threading.Thread(target=threading.Event().wait, args=(10,), daemon=True)
    server_thread.start()
    folder = tmp_path / appwindow.LAUNCH_PAGE_DIR_NAME
    folder.mkdir()
    stale = folder / "launch-old.html"
    stale.write_text("<html></html>", encoding="utf-8")
    kept = folder / "notes.txt"  # only redirect pages are touched
    kept.write_text("x", encoding="utf-8")
    seen_at_popen: list[bool] = []

    def fake_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        seen_at_popen.append(stale.exists())
        return FakeProcess(args)

    stop_now = threading.Event()
    stop_now.set()
    assert appwindow.run_app_window(
        CHROME,
        _policy(),
        tmp_path,
        stop_now,
        server_thread,
        popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        window_counter=lambda pid: None,
    )
    assert seen_at_popen == [False]
    assert kept.exists()


def test_extra_window_page_is_deleted_once_its_value_is_spent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second start hands its page to a running browser; the page goes when the value does."""
    policy = _policy()
    value = _launch_value(policy)
    started: list[FakeProcess] = []

    def fake_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        started.append(FakeProcess(args))
        return started[-1]

    real_start = appwindow.start_app_window
    monkeypatch.setattr(
        appwindow,
        "start_app_window",
        lambda exe, pol, data_dir: real_start(exe, pol, data_dir, popen=fake_popen),  # type: ignore[arg-type]  # fake Popen has only the used methods
    )
    appwindow.open_extra_window(CHROME, policy, tmp_path)
    assert len(started) == 1 and len(_pages(tmp_path)) == 1
    assert value not in " ".join(started[0].args)
    assert policy.tokens.consume_launch(value)
    for _ in range(100):
        if not _pages(tmp_path):
            break
        threading.Event().wait(0.05)
    assert _pages(tmp_path) == []


def test_a_failed_delete_does_not_stop_the_window_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A page that cannot be deleted is logged and never keeps the browser process alive."""
    page = tmp_path / "launch-x.html"
    page.write_text("x", encoding="utf-8")

    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    with caplog.at_level("WARNING"):
        appwindow._discard_page(page)
    assert "could not delete the launch page" in caplog.text
