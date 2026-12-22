"""The app shell: start the local server on the real collection and open the window.

``sunreeview`` with no arguments (a double click on the frozen app) lands here through the
``serve`` handler. The shell makes the data folder, builds the ``LocalBackend`` once the
single-instance lock is held, adds the ``/api/state`` routes (first-run hint) and opens the
window. The window comes from the first engine that works: Chrome or Edge app mode,
pywebview or the system browser, in a per-platform order (``appwindow.AUTO_ORDER``;
``SUNREEVIEW_WINDOW`` forces one). When the window closes, the server stops. ``NO_WINDOW=1``
opens nothing.
"""

from __future__ import annotations

import argparse
import functools
import logging
import os
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from sunreeview import catalog
from sunreeview.app import applog, appwindow, paths
from sunreeview.app.course_runtime import CourseRuntime
from sunreeview.web import server
from sunreeview.web.backend import StudyBackend
from sunreeview.web.course_api import course_routes
from sunreeview.web.security import SecurityPolicy

EXIT_ERROR = 1
LOCAL_BACKEND_MODULE = "sunreeview.app.local_backend"
WINDOW_TITLE = "sunReeview"
TITLE_MAX_CHARS = 120  # a very long deck name must not fill the title bar
TITLE_READ_TIMEOUT_S = 2.0
WINDOW_WIDTH = 1100
WINDOW_HEIGHT = 780

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ShellState:
    """What ``/api/state`` reports. ``backend`` is ``local`` or ``demo``."""

    data_dir: Path
    backend: str = "local"
    notice: str | None = None

    def to_dict(self) -> dict[str, Any]:
        first_run = paths.first_run_pending(self.data_dir)
        shown = paths.display_path(self.data_dir)
        return {
            "first_run": first_run,
            "highlight_import": first_run,
            "hint": catalog.get("shell.first_run", data_dir=shown) if first_run else None,
            "data_dir": shown,
            "backend": self.backend,
            "notice": self.notice,
        }


def state_routes(state: ShellState) -> list[Route]:
    """``GET /api/state`` and ``POST /api/state/first-run-done`` (token and Origin rules apply)."""

    async def get_state(request: Request) -> Response:
        return JSONResponse(state.to_dict())

    async def first_run_done(request: Request) -> Response:
        paths.mark_first_run_done(state.data_dir)
        return JSONResponse(state.to_dict())

    return [
        Route("/api/state", get_state, methods=["GET"]),
        Route("/api/state/first-run-done", first_run_done, methods=["POST"]),
    ]


def make_backend_factory(state: ShellState):  # noqa: ANN201 - returns a zero-argument callable
    """Return a function that builds the real backend, or the demo one if there is none yet."""

    def factory() -> StudyBackend:
        try:
            from sunreeview.app.local_backend import LocalBackend
        except ModuleNotFoundError as exc:
            if exc.name != LOCAL_BACKEND_MODULE:
                raise
            from sunreeview.web.demo_backend import DemoBackend

            state.backend = "demo"
            state.notice = catalog.get("shell.demo_fallback")
            print(state.notice, file=sys.stderr)
            return DemoBackend()
        try:
            return LocalBackend(state.data_dir)
        except Exception as exc:  # report once, readable; the process exits with an error
            logger.exception("the data folder could not be opened")
            print(catalog.get("shell.backend_failed", reason=str(exc)), file=sys.stderr)
            raise SystemExit(EXIT_ERROR) from exc

    return factory


def run_serve(args: argparse.Namespace) -> int:
    """Handler of ``serve`` and of the bare start. ``--demo`` keeps the in-memory decks."""
    if not 0 <= args.port <= 65535:
        print(catalog.get("serve.port_range", port=args.port), file=sys.stderr)
        return EXIT_ERROR
    data_dir = paths.resolve_data_dir(args.data_dir)
    demo = getattr(args, "demo", False)
    ops = getattr(args, "ops", False)
    records = getattr(args, "records", None)
    repo = getattr(args, "repo", None)
    if ops and records is None and repo is None:
        print("error: --ops needs --records <folder> or --repo <owner/name>", file=sys.stderr)
        return EXIT_ERROR
    common: dict[str, Any] = {
        "port": args.port,
        "data_dir": data_dir,
        "print_port": args.print_port,
        "launch_file": args.launch_file,
        "no_window": server.no_window_requested(),
        "media_dir": args.media_dir,
        "demo": demo,
    }
    demo_ops = getattr(args, "demo_ops", False)
    if ops or demo_ops:
        # The operator dashboard only reads a records folder: no study backend is opened.
        return server.serve(
            **common,
            records=records if ops else None,
            demo_ops=demo_ops,
            repo=repo if ops else None,
            refresh_minutes=getattr(args, "refresh_minutes", 30),
        )
    if demo or args.media_dir is not None:
        # --media-dir is the skeleton mode: serve that folder under /media/, no study backend.
        return server.serve(**common)
    paths.ensure_data_dir(data_dir)
    applog.setup_file_log(data_dir)
    state = ShellState(data_dir=data_dir)
    # The course and the teacher mode are read from the data folder and can change while the
    # app runs, so the sync screen and the operator routes are always mounted.
    course = CourseRuntime(data_dir)
    window_handle = WindowHandle()
    return server.serve(
        **common,
        backend_factory=make_backend_factory(state),
        extra_routes=[
            *state_routes(state),
            *course_routes(course, logger=logging.getLogger("sunreeview.web")),
        ],
        window_runner=functools.partial(run_window, handle=window_handle),
        on_open_request=make_open_handler(window_handle),
        sync_wiring=course.wire,
        live_ops=course.ops,
    )


def _webview2_registered() -> bool:  # pragma: no cover - Windows only
    # Narrows the type checker to Windows, where winreg has these names; the caller already
    # checks the platform.
    if sys.platform != "win32":
        return False
    import winreg

    guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    places = (
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
        (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"),
    )
    for hive, key in places:
        try:
            with winreg.OpenKey(hive, key) as handle:
                version, _kind = winreg.QueryValueEx(handle, "pv")
        except OSError:
            continue
        if version and version != "0.0.0.0":
            return True
    return False


def webview2_installed() -> bool:
    """True when the Edge WebView2 runtime that pywebview needs on Windows is registered.

    A false negative only sends the user to the browser fallback, so the check is lenient: any
    registered version other than 0.0.0.0 counts. Not Windows: always True.
    """
    return sys.platform != "win32" or _webview2_registered()


def _open_browser(
    policy: SecurityPolicy, data_dir: Path, stop: threading.Event, thread: threading.Thread
) -> None:
    """System browser path. A spent launch value cannot be recovered; it is logged and ends."""
    try:
        server._run_browser(policy, data_dir, stop, thread)
    except RuntimeError:
        logger.exception("the launch value was already used; closing the app")


def _bring_forward(window: Any) -> None:
    """Show the window above the others (a second start asked for it)."""
    for name in ("restore", "show"):
        try:
            getattr(window, name)()
        except Exception:  # an older pywebview, or the window is closing
            logger.debug("window.%s is not available", name, exc_info=True)
    try:
        window.on_top = True
        window.on_top = False  # on top once, not for good
    except Exception:
        logger.debug("window.on_top is not available", exc_info=True)


def _close_window_ourselves(window: Any) -> bool:
    """Handler of the closing event on macOS. Cancels the close and destroys the window.

    Cmd+Q and the Dock menu make Cocoa call ``exit()`` right after the window agrees to
    close, which skips the end of ``serve`` (final sync, lock release). Destroying the window
    from our own thread ends ``webview.start()`` normally instead. Returns False: cancel.
    """
    threading.Thread(target=window.destroy, name="sunreeview-window-close", daemon=True).start()
    return False


class WindowHandle:
    """Holds the open window so a second start can reach it.

    ``window`` is the pywebview window. ``app_browser`` is the Chrome or Edge executable of an
    app-mode window; a second start asks that browser for one more window.
    """

    def __init__(self) -> None:
        self.window: Any = None
        self.app_browser: Path | None = None


def make_open_handler(handle: WindowHandle) -> server.OpenRequestHandler:
    """Build the server hook for a second start: raise or reopen the window, else a browser tab."""

    def on_open(policy: SecurityPolicy, data_dir: Path) -> Path | None:
        window = handle.window
        if window is not None:
            _bring_forward(window)
            return None
        if handle.app_browser is not None:
            appwindow.open_extra_window(handle.app_browser, policy, data_dir)
            return None
        return server._open_in_browser(policy, data_dir)

    return on_open


def _install_cocoa_signals(stop: threading.Event) -> None:  # pragma: no cover - macOS only
    """Let SIGINT and SIGTERM end the app while Cocoa's run loop owns the main thread.

    Python signal handlers only run when the main thread executes Python code, and it is
    blocked in the Cocoa loop. PyObjC's Mach-port signals run the handler inside that loop.
    The handler sets ``stop``; the window watcher then destroys the window and ``serve`` ends
    normally (final sync, lock release, ``instance.json`` removed).
    """
    try:
        from PyObjCTools import MachSignals  # type: ignore[import-not-found]  # macOS-only, optional
    except ImportError:
        logger.debug("PyObjC is not available; signals stay with Python")
        return

    def on_signal(signum: int) -> None:
        logger.info("signal %d received; closing the window", signum)
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        MachSignals.signal(sig, on_signal)


def _cocoa_title_reader(window: Any) -> Callable[[], str | None]:  # pragma: no cover - macOS
    """Return a function that reads the page title of a pywebview window on macOS.

    ``WKWebView.title`` is read on the main thread (the Cocoa UI thread) and no script runs
    in the page: the app's Content-Security-Policy forbids ``eval``, which ``evaluate_js``
    needs. The function uses pywebview's internal ``BrowserView`` registry; a failure is logged
    once by ``follow_page_title`` and the window then keeps its fixed title.
    """
    from PyObjCTools import AppHelper  # type: ignore[import-not-found]  # macOS-only, optional
    from webview.platforms.cocoa import BrowserView  # type: ignore[import-not-found]  # pywebview is optional

    def read() -> str | None:
        box: list[str | BaseException] = []
        ready = threading.Event()

        def on_main_thread() -> None:
            try:
                box.append(str(BrowserView.instances[window.uid].webview.title() or ""))
            except Exception as err:  # reported by the caller
                box.append(err)
            ready.set()

        AppHelper.callAfter(on_main_thread)
        if not ready.wait(TITLE_READ_TIMEOUT_S):
            return None
        result = box[0]
        if isinstance(result, BaseException):
            raise result
        return result

    return read


def follow_page_title(
    window: Any,
    done: threading.Event,
    read_title: Callable[[], str | None],
    interval: float = 1.0,
) -> None:
    """Copy the page's title to the native window title until ``done`` is set.

    pywebview sets the title once at creation and does not follow the page, so the title bar
    and the window list would read "sunReeview" on every screen. Chrome and Edge app windows
    follow the page by themselves and do not use this. A read that fails or gives no text
    (the window is closing or the page is loading) is skipped; the next round tries again.
    The first failure is written to the log, the later ones only at debug level.
    """
    shown = WINDOW_TITLE
    failed_before = False
    while not done.wait(interval):
        try:
            title = read_title()
            if not isinstance(title, str):
                continue
            title = " ".join(title.split())[:TITLE_MAX_CHARS] or WINDOW_TITLE
            if title != shown:
                window.set_title(title)
                shown = title
        except Exception:  # the window may be gone or not ready
            logger.log(
                logging.DEBUG if failed_before else logging.WARNING,
                "could not read or set the window title",
                exc_info=True,
            )
            failed_before = True


def _follow_title_on_cocoa(window: Any, done: threading.Event) -> None:
    """Run ``follow_page_title`` on macOS. A setup failure only loses the title, not the window."""
    try:
        read_title = _cocoa_title_reader(window)
    except Exception:  # PyObjC or pywebview internals are missing or changed
        logger.warning("the window title will not follow the page", exc_info=True)
        return
    follow_page_title(window, done, read_title)


def _run_webview(
    policy: SecurityPolicy, stop: threading.Event, thread: threading.Thread, handle: WindowHandle
) -> bool:
    """Show the app in a pywebview window. False when no window could be made."""
    try:
        import webview  # type: ignore[import-not-found]  # pywebview is optional
    except ImportError:
        logger.warning("pywebview is not installed")
        return False
    if not webview2_installed():
        logger.warning("the WebView2 runtime is missing")
        return False
    try:
        window = webview.create_window(
            WINDOW_TITLE, policy.launch_url(), width=WINDOW_WIDTH, height=WINDOW_HEIGHT
        )
        handle.window = window
        done = threading.Event()
        if sys.platform == "darwin":
            window.events.closing += lambda: _close_window_ourselves(window)

        def watch() -> None:
            while not done.is_set() and not stop.is_set() and thread.is_alive():
                done.wait(0.2)
            if not done.is_set():
                try:
                    window.destroy()
                except Exception:  # the window may be gone already
                    pass

        threading.Thread(target=watch, name="sunreeview-window-watch", daemon=True).start()
        if sys.platform == "darwin":
            # Windows uses Chrome or Edge app windows, which follow the page title themselves.
            threading.Thread(
                target=_follow_title_on_cocoa,
                args=(window, done),
                name="sunreeview-window-title",
                daemon=True,
            ).start()
        if sys.platform == "darwin":
            _install_cocoa_signals(stop)
        try:
            # On Windows the Edge engine is named so that pywebview raises instead of falling
            # back to the old Internet Explorer engine, which cannot show this app.
            webview.start(gui="edgechromium" if sys.platform == "win32" else None)
        finally:
            done.set()
    except Exception:
        # No GUI backend (for example a missing system library). The launch value may be
        # spent; the next engine asks the policy again and fails only if it is expired.
        logger.exception("the pywebview window failed")
        handle.window = None
        return False
    return True


def _run_app_mode(
    kind: str,
    policy: SecurityPolicy,
    data_dir: Path,
    stop: threading.Event,
    thread: threading.Thread,
    handle: WindowHandle,
) -> bool:
    """Show the app in a Chrome or Edge app window. False when it is not installed or failed."""
    exe = appwindow.find_browser(kind)
    if exe is None:
        logger.info("no %s found for an app window", kind)
        return False
    handle.app_browser = exe
    if appwindow.run_app_window(exe, policy, data_dir, stop, thread):
        return True
    handle.app_browser = None
    return False


def run_window(
    policy: SecurityPolicy,
    data_dir: Path,
    stop: threading.Event,
    thread: threading.Thread,
    handle: WindowHandle | None = None,
) -> None:
    """Show the app in the first window engine that works; the system browser is the last.

    The order depends on the platform and on ``SUNREEVIEW_WINDOW`` (see ``appwindow``).
    Closing the window ends this function and so the server. A stop signal or a dead server
    closes the window. A second start of the app leaves an open request; the server's watcher
    calls ``make_open_handler`` and the window comes forward or opens again.
    """
    handle = WindowHandle() if handle is None else handle
    requested = appwindow.requested_engine(os.environ)
    order = appwindow.engine_order(sys.platform, requested)
    logger.info("window engines to try: %s", ", ".join(order))
    for position, engine in enumerate(order):
        if engine == appwindow.BROWSER:
            if position > 0:
                print(catalog.get("shell.window_fallback"), file=sys.stderr)
            _open_browser(policy, data_dir, stop, thread)
            return
        if engine == appwindow.WEBVIEW:
            shown = _run_webview(policy, stop, thread, handle)
        else:
            shown = _run_app_mode(engine, policy, data_dir, stop, thread, handle)
        if shown:
            logger.info("the app window was shown with %s", engine)
            return
        logger.warning("no app window with %s; trying the next engine", engine)
    _open_browser(policy, data_dir, stop, thread)  # an order without the browser: never empty
