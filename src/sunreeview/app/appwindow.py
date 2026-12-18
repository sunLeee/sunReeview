"""Chrome or Edge app mode as the app window, and the order in which window engines are tried.

Pure functions (``engine_order``, ``candidate_paths``, ``find_browser``, ``build_app_args``)
decide what to run. ``start_app_window`` and ``run_app_window`` run it. Nothing here imports
pywebview: ``shell.run_window`` owns that engine.

The browser is started on the launch URL itself, so that URL is in the process arguments for
a few seconds (never in a log). See ``start_app_window`` for why no redirect page is used.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from sunreeview.web.security import SecurityPolicy

WINDOW_ENV = "SUNREEVIEW_WINDOW"
AUTO = "auto"
CHROME = "chrome"
EDGE = "edge"
WEBVIEW = "webview"
BROWSER = "browser"
ENGINES = (CHROME, EDGE, WEBVIEW, BROWSER)
CHOICES = (AUTO, *ENGINES)

# Engine order per platform for ``auto``. macOS keeps pywebview first (verified there). Windows
# prefers app mode because pywebview needs WebView2 and pythonnet, which cannot be checked here.
AUTO_ORDER: dict[str, tuple[str, ...]] = {
    "win32": (CHROME, EDGE, WEBVIEW, BROWSER),
    "darwin": (WEBVIEW, CHROME, BROWSER),
    "linux": (CHROME, WEBVIEW, BROWSER),
}
DEFAULT_ORDER = (CHROME, WEBVIEW, BROWSER)

PROFILE_DIR_NAME = "browser-profile"
WINDOW_SIZE = "--window-size=1100,780"
# Seconds a browser process may be gone before its launch value is used. A start that hands
# the window to an already running browser exits at once but the page still loads.
LAUNCH_GRACE_SECONDS = 5.0
TERMINATE_TIMEOUT = 5.0
POLL_SECONDS = 0.2
# A window counts only when both sides are at least this long (menu-bar helpers are 24 high).
MIN_WINDOW_EDGE = 100
# The last window must stay gone this long (seconds) before the app counts as closed.
WINDOW_GONE_SECONDS = 1.0

_WINDOWS_RELATIVE = {
    CHROME: ("Google", "Chrome", "Application", "chrome.exe"),
    EDGE: ("Microsoft", "Edge", "Application", "msedge.exe"),
}
_WINDOWS_ENV_ROOTS = ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
_MAC_APPS = {
    CHROME: ("Google Chrome.app", "Contents", "MacOS", "Google Chrome"),
    EDGE: ("Microsoft Edge.app", "Contents", "MacOS", "Microsoft Edge"),
}
_LINUX_NAMES = {
    CHROME: ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"),
    EDGE: ("microsoft-edge", "microsoft-edge-stable"),
}

logger = logging.getLogger(__name__)


def requested_engine(environ: Mapping[str, str]) -> str:
    """The engine named in ``SUNREEVIEW_WINDOW``; unknown or empty values mean ``auto``."""
    raw = environ.get(WINDOW_ENV, "").strip().lower()
    if raw and raw not in CHOICES:
        logger.warning("%s=%s is not one of %s; using auto", WINDOW_ENV, raw, ", ".join(CHOICES))
        return AUTO
    return raw or AUTO


def engine_order(platform: str, requested: str = AUTO) -> tuple[str, ...]:
    """Engines to try, first to last. A forced engine falls back to the browser only."""
    if requested == AUTO:
        return AUTO_ORDER.get(platform, DEFAULT_ORDER)
    if requested == BROWSER:
        return (BROWSER,)
    return (requested, BROWSER)


def candidate_paths(kind: str, platform: str, environ: Mapping[str, str], home: Path) -> list[Path]:
    """Install locations to look at for ``chrome`` or ``edge``. Linux uses ``which`` instead."""
    if platform == "win32":
        roots = [environ[name] for name in _WINDOWS_ENV_ROOTS if environ.get(name)]
        return [Path(root, *_WINDOWS_RELATIVE[kind]) for root in roots]
    if platform == "darwin" and kind in _MAC_APPS:
        return [
            Path("/Applications", *_MAC_APPS[kind]),
            Path(home, "Applications", *_MAC_APPS[kind]),
        ]
    return []


def registry_app_path(exe_name: str) -> Path | None:  # pragma: no cover - Windows only
    """The App Paths registry entry of an installed program, or None."""
    if sys.platform != "win32":
        return None
    import winreg

    key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key_path) as key:
                value, _kind = winreg.QueryValueEx(key, "")
        except OSError:
            continue
        if value:
            return Path(str(value).strip('"'))
    return None


def find_browser(
    kind: str,
    *,
    platform: str = sys.platform,
    environ: Mapping[str, str] | None = None,
    home: Path | None = None,
    is_file: Callable[[Path], bool] = Path.is_file,
    which: Callable[[str], str | None] = shutil.which,
    registry: Callable[[str], Path | None] = registry_app_path,
) -> Path | None:
    """Path of an installed Chrome (``chrome``) or Edge (``edge``) executable, or None.

    The collaborators are arguments so tests can run any platform's logic on any machine.
    """
    env = os.environ if environ is None else environ
    if platform == "win32":
        registered = registry(_WINDOWS_RELATIVE[kind][-1])
        if registered is not None and is_file(registered):
            return registered
    for path in candidate_paths(kind, platform, env, Path.home() if home is None else home):
        if is_file(path):
            return path
    if platform.startswith("linux"):
        for name in _LINUX_NAMES[kind]:
            found = which(name)
            if found:
                return Path(found)
    return None


def build_app_args(exe: Path, target: str, data_dir: Path) -> list[str]:
    """Command line of an app-mode window on ``target`` with the app's own browser profile.

    The dedicated ``--user-data-dir`` keeps this window apart from the user's daily browser,
    and makes a second start hand its window to this browser instead of starting another.
    """
    return [
        str(exe),
        f"--app={target}",
        f"--user-data-dir={data_dir / PROFILE_DIR_NAME}",
        "--no-first-run",
        "--no-default-browser-check",
        WINDOW_SIZE,
        "--disable-features=Translate",
    ]


def start_app_window(
    exe: Path,
    policy: SecurityPolicy,
    data_dir: Path,
    *,
    popen: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
) -> subprocess.Popen[bytes]:
    """Start the browser on a new launch URL and return the process.

    The launch URL is in the process arguments (it is not logged). It is one-time and
    short-lived, and only processes of the same account can read it. A private ``file://``
    redirect page (as the system-browser path uses) does not work here: the session cookie is
    ``SameSite=Strict``, and Chrome does not send it on the redirect that follows a
    navigation started from a ``file://`` page, so the window would end on "launch needed".

    Raises:
        OSError: the executable cannot start.
        RuntimeError: the launch value is already spent or expired.
    """
    return popen(
        build_app_args(exe, policy.launch_url(), data_dir),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def open_extra_window(exe: Path, policy: SecurityPolicy, data_dir: Path) -> None:
    """A second start of the app: ask the running browser for one more window.

    Chrome and Edge pass the arguments to the instance that owns the same profile and exit.
    """
    try:
        process = start_app_window(exe, policy, data_dir)
    except (OSError, RuntimeError):
        logger.exception("could not open another app window")
        return
    # The hand-off process ends at once; wait for it in a thread so it is not left defunct.
    threading.Thread(target=process.wait, name="sunreeview-app-reap", daemon=True).start()


def count_app_windows(pid: int) -> int | None:  # pragma: no cover - macOS only
    """Number of windows (minimized ones too) that process ``pid`` owns, or None if unknown.

    On macOS Chrome and Edge keep running after their last window closes, so the process end
    cannot signal a closed window there. Quartz (a pywebview dependency) lists the windows
    without any permission. The 24-pixel-high strips are Chrome's menu-bar helper windows.
    """
    if sys.platform != "darwin":
        return None
    try:
        import Quartz  # type: ignore[import-not-found]
    except ImportError:
        return None
    rows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID)
    count = 0
    for row in rows or ():
        bounds = row["kCGWindowBounds"]
        if row["kCGWindowOwnerPID"] == pid and row["kCGWindowLayer"] == 0:
            count += bounds["Width"] >= MIN_WINDOW_EDGE and bounds["Height"] >= MIN_WINDOW_EDGE
    return count


def run_app_window(
    exe: Path,
    policy: SecurityPolicy,
    data_dir: Path,
    stop: threading.Event,
    thread: threading.Thread,
    *,
    popen: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
    clock: Callable[[], float] | None = None,
    window_counter: Callable[[int], int | None] = count_app_windows,
) -> bool:
    """Show the app in a Chrome or Edge app window until it closes. True when it was shown.

    The profile is the app's own, so the first browser process lives as long as the window:
    when it ends the window is closed and this function returns (and so the server stops).
    Where the process outlives its windows (macOS) ``window_counter`` tells when the last
    window is gone. A stop signal or a dead server terminates the process. False means no
    window appeared (the process could not start, or ended before the page used its launch
    value).
    """
    now = time.monotonic if clock is None else clock
    try:
        process = start_app_window(exe, policy, data_dir, popen=popen)
    except (OSError, RuntimeError):
        logger.exception("the %s app window could not start", exe.name)
        return False
    logger.info("app window started with %s", exe.name)
    ended_at: float | None = None
    windows_seen = False
    empty_since: float | None = None
    try:
        while not stop.is_set() and thread.is_alive():
            if process.poll() is not None:
                ended_at = now() if ended_at is None else ended_at
                if policy.tokens.launch_value is None:
                    return True  # the window was shown and then closed
                if now() - ended_at >= LAUNCH_GRACE_SECONDS:
                    logger.warning("%s ended before the page loaded", exe.name)
                    return False
            else:
                count = window_counter(process.pid)
                if count:
                    windows_seen, empty_since = True, None
                elif count == 0 and windows_seen:
                    empty_since = now() if empty_since is None else empty_since
                    if now() - empty_since >= WINDOW_GONE_SECONDS:
                        logger.info("the last app window was closed")
                        return True
            stop.wait(POLL_SECONDS)
        return True  # stopped from outside: the caller must not open another window
    finally:
        _end_process(process)


def _end_process(process: subprocess.Popen[bytes]) -> None:
    """Terminate the browser if it still runs (the server ended first)."""
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(TERMINATE_TIMEOUT)
    except subprocess.TimeoutExpired:
        process.kill()
