"""Scenario lane 'window': which window engine is tried, in which order, with which arguments.

No real browser and no real window: Popen, pywebview and the system browser are fakes.
"""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sunreeview.app import appwindow, shell
from sunreeview.web.security import SecurityPolicy, TokenStore


class FakeProcess:
    """Stands in for ``subprocess.Popen``; ``alive`` says whether the window is still open."""

    def __init__(self, args: list[str]) -> None:
        self.args = args
        self.pid = 4242
        self.alive = True
        self.terminated = False

    def poll(self) -> int | None:
        return None if self.alive else 0

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def terminate(self) -> None:
        self.terminated = True
        self.alive = False

    def kill(self) -> None:
        self.alive = False


class FakeEvents:
    """The ``window.events.closing += handler`` syntax of pywebview."""

    def __init__(self) -> None:
        self.closing = self

    def __iadd__(self, handler: Any) -> FakeEvents:
        return self


def _policy() -> SecurityPolicy:
    return SecurityPolicy(port=4321, tokens=TokenStore())


def test_detection_and_arguments_never_expose_the_launch_value(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Candidate paths per platform, the argv of the app window and the logs hold no secret."""
    home = tmp_path / "home"
    exists = {
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        home / "Applications" / "Microsoft Edge.app" / "Contents" / "MacOS" / "Microsoft Edge",
        Path("C:/pf86", "Google", "Chrome", "Application", "chrome.exe"),
        Path("C:/local", "Microsoft", "Edge", "Application", "msedge.exe"),
    }
    env = {"ProgramFiles": "C:/pf", "ProgramFiles(x86)": "C:/pf86", "LOCALAPPDATA": "C:/local"}
    common: dict[str, Any] = {"environ": env, "home": home, "is_file": exists.__contains__}

    def no_registry(_name: str) -> None:
        return None

    mac_chrome = appwindow.find_browser("chrome", platform="darwin", **common)
    assert mac_chrome == Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    mac_edge = appwindow.find_browser("edge", platform="darwin", **common)
    assert mac_edge is not None and mac_edge.is_relative_to(home / "Applications")
    win_args = {**common, "registry": no_registry}
    assert appwindow.find_browser("chrome", platform="win32", **win_args) == Path(
        "C:/pf86", "Google", "Chrome", "Application", "chrome.exe"
    )
    assert appwindow.find_browser("edge", platform="win32", **win_args) == Path(
        "C:/local", "Microsoft", "Edge", "Application", "msedge.exe"
    )
    registered = Path("D:/apps/chrome.exe")
    exists.add(registered)
    found = appwindow.find_browser(
        "chrome", platform="win32", **common, registry=lambda _: registered
    )
    assert found == registered  # the App Paths entry wins over the folders
    on_path = {"chromium": "/usr/bin/chromium"}
    assert appwindow.find_browser("chrome", platform="linux", **common, which=on_path.get) == Path(
        "/usr/bin/chromium"
    )
    assert appwindow.find_browser("edge", platform="linux", **common, which=on_path.get) is None

    policy = _policy()
    launch_value = policy.tokens.launch_value
    assert launch_value is not None
    started: list[FakeProcess] = []

    def fake_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        started.append(FakeProcess(args))
        return started[-1]

    data = tmp_path / "data"
    data.mkdir()
    with caplog.at_level(logging.DEBUG):
        process, page = appwindow.start_app_window(
            mac_chrome,
            policy,
            data,
            popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        )
    argv = started[0].args
    assert process is started[0]
    assert argv[0] == str(mac_chrome)
    assert argv[1] == f"--app={page.as_uri()}"  # a redirect page, not the launch URL
    assert f"--user-data-dir={data / 'browser-profile'}" in argv
    for flag in ("--no-first-run", "--no-default-browser-check", "--window-size=1100,780"):
        assert flag in argv
    assert "--disable-features=Translate" in argv
    assert launch_value not in " ".join(argv)  # the value is in the page only
    assert launch_value in page.read_text(encoding="utf-8")
    assert launch_value not in caplog.text


def test_run_window_tries_engines_in_order_and_moves_on_after_a_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Platform order, SUNREEVIEW_WINDOW, fall-through, and what closing the window does."""
    calls: list[str] = []
    installed = {appwindow.CHROME: Path("/x/chrome"), appwindow.EDGE: Path("/x/msedge")}
    app_mode_works = {appwindow.CHROME: True, appwindow.EDGE: True}
    webview_works = {"value": True}

    def fake_find(kind: str, **_kwargs: Any) -> Path | None:
        return installed.get(kind)

    def fake_run_app_window(exe: Path, *_args: Any, **_kwargs: Any) -> bool:
        calls.append(exe.name)
        return app_mode_works[exe.name.replace("msedge", "edge")]

    def fake_start(**_kwargs: Any) -> None:
        calls.append("webview")
        if not webview_works["value"]:
            raise RuntimeError("no GUI backend")

    fake_webview = SimpleNamespace(
        create_window=lambda *a, **k: SimpleNamespace(events=FakeEvents()),
        start=fake_start,
    )
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    monkeypatch.setattr(appwindow, "find_browser", fake_find)
    monkeypatch.setattr(appwindow, "run_app_window", fake_run_app_window)
    monkeypatch.setattr(shell, "webview2_installed", lambda: True)
    monkeypatch.setattr(shell, "_install_cocoa_signals", lambda stop: None)
    monkeypatch.setattr(shell, "_open_browser", lambda *a, **k: calls.append("browser"))
    monkeypatch.delenv(appwindow.WINDOW_ENV, raising=False)

    stop, thread = threading.Event(), threading.Thread(target=lambda: None)

    def run(platform: str, choice: str | None = None) -> list[str]:
        calls.clear()
        fake_sys = SimpleNamespace(platform=platform, stderr=sys.stderr)
        monkeypatch.setattr(shell, "sys", fake_sys)
        if choice is not None:
            monkeypatch.setenv(appwindow.WINDOW_ENV, choice)
        shell.run_window(_policy(), tmp_path, stop, thread, shell.WindowHandle())
        monkeypatch.delenv(appwindow.WINDOW_ENV, raising=False)
        return list(calls)

    assert run("win32") == ["chrome"]
    installed.pop(appwindow.CHROME)
    assert run("win32") == ["msedge"]
    app_mode_works[appwindow.EDGE] = False
    webview_works["value"] = False
    assert run("win32") == ["msedge", "webview", "browser"]  # each failure moves on
    webview_works["value"] = True
    assert run("win32") == ["msedge", "webview"]
    assert run("darwin") == ["webview"]  # macOS keeps the verified engine first
    installed[appwindow.CHROME] = Path("/x/chrome")
    assert run("darwin", "chrome") == ["chrome"]  # forced
    app_mode_works[appwindow.CHROME] = False
    assert run("darwin", "chrome") == ["chrome", "browser"]  # forced, then the browser only
    assert run("darwin", "nonsense") == ["webview"]  # unknown value means auto
    assert run("linux") == ["chrome", "webview"]
    assert run("linux", "browser") == ["browser"]

    # Closing the window ends the run and the process; a stop signal ends the process.
    monkeypatch.undo()
    exe = Path("/x/chrome")
    started: list[FakeProcess] = []
    popen_called = threading.Event()

    def fake_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        started.append(FakeProcess(args))
        popen_called.set()
        return started[-1]

    def dead_popen(args: list[str], **_kwargs: Any) -> FakeProcess:
        started.append(FakeProcess(args))
        started[-1].alive = False
        return started[-1]

    server_thread = threading.Thread(target=threading.Event().wait, args=(10,), daemon=True)
    server_thread.start()
    policy = _policy()
    launch_value = policy.tokens.launch_value
    assert launch_value is not None

    def load_then_close() -> None:
        popen_called.wait(5)
        assert policy.tokens.consume_launch(launch_value)  # the page loaded in the window
        started[0].alive = False  # the user closes the window

    closer = threading.Thread(target=load_then_close)
    closer.start()
    shown = appwindow.run_app_window(
        exe,
        policy,
        tmp_path,
        threading.Event(),
        server_thread,
        popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        window_counter=lambda pid: None,
    )
    closer.join()
    assert shown

    # macOS: the browser outlives its last window, so the window count says it was closed.
    counts = iter([0, 1, 1, 0, 0, 0, 0, 0, 0, 0])  # 0 before the page shows must not count
    counted = _policy()
    assert counted.tokens.launch_value is not None
    ticks = iter(range(0, 1000))  # a fake clock: each look at it is one second later
    assert appwindow.run_app_window(
        exe,
        counted,
        tmp_path,
        threading.Event(),
        server_thread,
        popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        clock=lambda: float(next(ticks)),
        window_counter=lambda pid: next(counts),
    )
    assert started[-1].terminated  # the browser was ended with the last window

    ticks = iter(range(0, 1000, 3))  # a fake clock: each look at it is 3 seconds later
    assert not appwindow.run_app_window(
        exe,
        _policy(),
        tmp_path,
        threading.Event(),
        server_thread,
        popen=dead_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        clock=lambda: float(next(ticks)),
    )

    stop_now = threading.Event()
    stop_now.set()
    assert appwindow.run_app_window(
        exe,
        _policy(),
        tmp_path,
        stop_now,
        server_thread,
        popen=fake_popen,  # type: ignore[arg-type]  # fake Popen has only the used methods
        window_counter=lambda pid: None,
    )
    assert started[-1].terminated
