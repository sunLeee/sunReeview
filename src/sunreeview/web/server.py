"""Run the local server: bind, announce the port, optionally open the window, shut down.

Start order (plan v2 section 1.19): single-instance lock, bind ``127.0.0.1`` with the
requested port (0 lets the OS choose), create the per-run tokens, print ``PORT=<n>``, open the
window. The server runs in uvicorn (h11) inside this process, on a worker thread, so the main
thread stays free for signals and for the pywebview window.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import html
import logging
import os
import signal
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path
from types import FrameType
from typing import Any

import uvicorn
from starlette.routing import Route

from sunreeview import catalog
from sunreeview.app.join_code_store import read_join_code
from sunreeview.stats.teacher import OpsReader
from sunreeview.store.contentrepo import RepoFormatError, RepoPathError
from sunreeview.store.fsutil import O_BINARY, replace_file
from sunreeview.web.app import create_app
from sunreeview.web.backend import StudyBackend
from sunreeview.web.instance import InstanceLock, app_data_dir
from sunreeview.web.security import LOOPBACK_HOST, SecurityPolicy

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_ERROR = 1
OPEN_POLL_SECONDS = 0.3
STARTUP_TIMEOUT = 10.0
SHUTDOWN_TIMEOUT = 5.0
GRACEFUL_SHUTDOWN_S = 2
"""How long uvicorn lets a request in flight (a pending login poll) finish before it cancels."""
SERVER_JOIN_S = GRACEFUL_SHUTDOWN_S + 1.0
"""Wait for the server thread: the graceful period plus a little. It is a daemon thread."""


WindowRunner = Callable[[SecurityPolicy, Path, threading.Event, threading.Thread], None]
OpenRequestHandler = Callable[[SecurityPolicy, Path], "Path | None"]
"""Reopens the app window after a second start. The policy already holds a fresh launch value
(``policy.launch_url()``). May return a private page that the watcher deletes once it is spent."""
SyncWiring = Callable[[Any], "tuple[Any, Callable[[], None] | None]"]
"""Gets the study backend; returns the sync backend of the screen and the final-sync callback."""


def no_window_requested() -> bool:
    """``NO_WINDOW=1`` starts the server without a window (CI, frozen binary smoke test)."""
    return os.environ.get("NO_WINDOW", "").strip().lower() in {"1", "true", "yes"}


def add_serve_arguments(parser: argparse.ArgumentParser) -> None:
    """Options of ``serve``. There is no host option: the bind address is fixed.

    The everyday options come first. The ones for development and scripts sit in the
    "advanced" group of ``--help``; names and behavior are the same either way.
    """
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="port on 127.0.0.1; 0 lets the OS choose a free one (default: 0)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="app data folder (default: the OS app data folder or $SUNREEVIEW_DATA_DIR)",
    )
    parser.add_argument(
        "--ops",
        action="store_true",
        help="operator dashboard (read-only) for the records folder given by --records",
    )
    parser.add_argument(
        "--records",
        type=Path,
        default=None,
        help="local clone of the records repository (the folder with learners/)",
    )
    parser.add_argument(
        "--repo",
        default=None,
        metavar="OWNER/NAME",
        help="with --ops: keep the records folder up to date from this public GitHub repository "
        "(a git URL or a local path also works); the folder is kept in the app data folder",
    )
    parser.add_argument(
        "--refresh-minutes",
        type=int,
        default=30,
        help="with --repo: minutes between fetches (default: 30)",
    )
    advanced = parser.add_argument_group("advanced options (development and scripts)")
    advanced.add_argument(
        "--demo",
        action="store_true",
        help="study two sample decks held in memory (nothing is read or written on disk)",
    )
    advanced.add_argument(
        "--demo-ops",
        action="store_true",
        help="operator dashboard on a synthetic records folder made in a temporary folder",
    )
    advanced.add_argument(
        "--media-dir",
        type=Path,
        default=None,
        help="folder served under /media/ (every path goes through ensure_safe_path)",
    )
    advanced.add_argument(
        "--launch-file",
        type=Path,
        default=None,
        help="write the one-time launch value to this new file (mode 0600) instead of a window",
    )
    advanced.add_argument(
        "--print-port",
        action="store_true",
        help="print PORT=<number> as the first output line (always done without a window)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m sunreeview.web", description="sunReeview local server"
    )
    add_serve_arguments(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return run_from_args(args)


def run_from_args(args: argparse.Namespace) -> int:
    if not 0 <= args.port <= 65535:
        print(catalog.get("serve.port_range", port=args.port), file=sys.stderr)
        return EXIT_ERROR
    data_dir = args.data_dir if args.data_dir is not None else app_data_dir()
    records = getattr(args, "records", None)
    repo = getattr(args, "repo", None)
    if getattr(args, "ops", False) and records is None and repo is None:
        print("error: --ops needs --records <folder> or --repo <owner/name>", file=sys.stderr)
        return EXIT_ERROR
    return serve(
        repo=repo if getattr(args, "ops", False) else None,
        refresh_minutes=getattr(args, "refresh_minutes", 30),
        port=args.port,
        data_dir=data_dir,
        print_port=args.print_port,
        launch_file=args.launch_file,
        no_window=no_window_requested(),
        media_dir=args.media_dir,
        demo=getattr(args, "demo", False),
        records=records if getattr(args, "ops", False) else None,
        demo_ops=getattr(args, "demo_ops", False),
    )


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform != "win32":  # on Windows SO_REUSEADDR would let others share the port
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((LOOPBACK_HOST, port))
    except OSError:
        sock.close()
        raise
    return sock


def _write_private_file(path: Path, text: str) -> None:
    """Publish ``text`` at ``path`` in one step, so a watcher never reads a half-written file.

    A caller that polls for the launch file may open it the moment it exists. Creating the final
    name first and writing after left a window where that read returned an empty string.
    """
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | O_BINARY, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(text.encode("utf-8"))
        replace_file(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def serve(
    *,
    port: int,
    data_dir: Path,
    print_port: bool,
    launch_file: Path | None,
    no_window: bool,
    media_dir: Path | None = None,
    demo: bool = False,
    backend: StudyBackend | None = None,
    backend_factory: Callable[[], StudyBackend | None] | None = None,
    extra_routes: Sequence[Route] = (),
    window_runner: WindowRunner | None = None,
    on_open_request: OpenRequestHandler | None = None,
    sync_wiring: SyncWiring | None = None,
    records: Path | None = None,
    demo_ops: bool = False,
    repo: str | None = None,
    refresh_minutes: int = 30,
    api_base: str | None = None,
    live_ops: Any = None,
) -> int:
    """Run until a signal or the window ends. Returns the process exit code.

    ``demo`` serves the in-memory sample decks; ``backend`` serves a given backend instead.
    ``backend_factory`` builds the backend after the single-instance lock is held, so a
    second app never opens the same data folder. ``extra_routes`` are added to the app
    and ``window_runner`` replaces the default window (the shell passes its own).
    ``on_open_request`` reopens the window when a second start left an open request (default:
    a new browser tab); the window runner of a native window passes its own.
    ``sync_wiring(backend)`` builds the sync backend of the screen and a final-sync callback
    that runs when the window has closed, before the server stops (2026-12-17 decision).
    ``records`` serves the operator dashboard of that records folder; ``demo_ops`` builds a
    synthetic one in a temporary folder first (removed when the server stops). ``repo`` keeps
    the folder under the data folder up to date from the public records repository (no
    ``records`` needed); ``api_base`` is for tests only. ``live_ops`` is the switchable stand-in
    of the app (``app.course_runtime.LiveOps``): the operator routes are always mounted and answer
    ``ops_not_enabled`` until the teacher turns the mode on.
    """
    with contextlib.ExitStack() as stack:
        ops = None
        if demo_ops and records is None:
            from sunreeview.web.demo_ops import make_demo_records_dir

            records = stack.enter_context(make_demo_records_dir())
        mirror_loop = None
        if repo is not None:
            from sunreeview.app import records_sync as rs

            mirror_loop = rs.build_loop(
                repo,
                records,
                data_dir,
                refresh_minutes,
                api_base=api_base,
                token=os.environ.get("SUNREEVIEW_GITHUB_TOKEN"),
            )
            records = mirror_loop.folder
        dispatcher = None
        if records is not None:
            from sunreeview.app.ops_dispatch import WorkflowDispatcher
            from sunreeview.stats.teacher import OpsReader

            ops = OpsReader(records)
            dispatcher = WorkflowDispatcher(
                _records_repo_resolver(repo, ops),
                token=os.environ.get("SUNREEVIEW_GITHUB_TOKEN"),
                api_base=api_base or "https://api.github.com",
                logger=logging.getLogger("sunreeview.ops"),
            )
            if mirror_loop is not None:
                mirror_loop.attach(ops.invalidate)
                mirror_loop.start()
                stack.callback(mirror_loop.stop)
        if live_ops is not None:
            ops, mirror_loop, dispatcher = live_ops, live_ops, live_ops
        return _serve(
            port=port,
            data_dir=data_dir,
            print_port=print_port,
            launch_file=launch_file,
            no_window=no_window,
            media_dir=media_dir,
            demo=demo,
            backend=backend,
            backend_factory=backend_factory,
            extra_routes=extra_routes,
            window_runner=window_runner,
            on_open_request=on_open_request,
            sync_wiring=sync_wiring,
            ops=ops,
            ops_mirror=mirror_loop,
            ops_dispatch=dispatcher,
        )


def _records_repo_resolver(repo: str | None, ops: Any) -> Callable[[], str | None]:
    """The records repository: the ``--repo`` value, else ``records_repo`` of course.json."""

    def resolve() -> str | None:
        if repo is not None:
            from sunreeview.app.records_sync import parse_repo_spec

            if parse_repo_spec(repo) is not None:
                return repo
        try:
            records_repo: str | None = ops.repo.course().records_repo  # ops is Any
            return records_repo
        except (RepoPathError, RepoFormatError, OSError):
            return None

    return resolve


def _serve(
    *,
    port: int,
    data_dir: Path,
    print_port: bool,
    launch_file: Path | None,
    no_window: bool,
    media_dir: Path | None,
    demo: bool,
    backend: StudyBackend | None,
    backend_factory: Callable[[], StudyBackend | None] | None,
    extra_routes: Sequence[Route],
    window_runner: WindowRunner | None,
    on_open_request: OpenRequestHandler | None,
    sync_wiring: SyncWiring | None,
    ops: OpsReader | None,
    ops_mirror: Any = None,
    ops_dispatch: Any = None,
) -> int:
    sync_backend = None
    on_stop: Callable[[], None] | None = None
    if demo and backend is None:
        from sunreeview.web.demo_actions import DemoActionsBackend
        from sunreeview.web.demo_sync import DemoSyncBackend

        backend = DemoActionsBackend()
        sync_backend = DemoSyncBackend()
    lock = InstanceLock(data_dir)
    if not lock.acquire():
        _reopen_running_instance(lock)
        return EXIT_OK  # for the user this is a success: the running app was brought back
    sock: socket.socket | None = None
    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    watcher: threading.Thread | None = None
    stop = threading.Event()
    signals_received: list[int] = []
    launch_written = False
    try:
        try:
            sock = _bind(port)
        except OSError as exc:
            message = catalog.get(
                "serve.cannot_listen", host=LOOPBACK_HOST, port=port, reason=exc.strerror
            )
            print(message, file=sys.stderr)
            return EXIT_ERROR
        real_port = sock.getsockname()[1]
        if backend_factory is not None and backend is None:
            backend = backend_factory()
        if sync_wiring is not None:
            sync_backend, on_stop = sync_wiring(backend)
        app = create_app(
            port=real_port,
            media_dir=media_dir,
            backend=backend,
            extra_routes=extra_routes,
            ops=ops,
            ops_mirror=ops_mirror,
            ops_dispatch=ops_dispatch,
            ops_join_code=functools.partial(read_join_code, data_dir),
            sync_backend=sync_backend,
        )
        policy = app.state.policy
        config = uvicorn.Config(
            app,
            host=LOOPBACK_HOST,
            port=real_port,
            http="h11",
            ws="none",
            lifespan="off",
            loop="asyncio",
            interface="asgi3",
            log_level="warning",
            access_log=False,  # access lines would carry the launch value in the query
            server_header=False,
            date_header=False,
            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, name="sunreeview-web", daemon=True
        )
        thread.start()
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        if not server.started:
            print(catalog.get("serve.not_started"), file=sys.stderr)
            return EXIT_ERROR

        # before PORT is printed: a caller may signal at once
        signals_received = _install_signal_handlers(stop)
        lock.write_info(real_port)
        if print_port or no_window:
            print(f"PORT={real_port}", flush=True)
        if launch_file is not None:
            _write_private_file(launch_file, policy.launch_url() + "\n")
            launch_written = True

        if no_window or launch_file is not None:
            _wait_until_stopped(stop, thread)
        else:
            watcher = threading.Thread(
                target=_watch_open_requests,
                args=(lock, policy, data_dir, stop, thread, on_open_request or _open_in_browser),
                name="sunreeview-open-watch",
                daemon=True,
            )
            watcher.start()
            (window_runner or _run_window)(policy, data_dir, stop, thread)
        return EXIT_OK
    finally:
        stop.set()
        for signum in signals_received[:1]:  # logged here: a signal handler must not log
            logger.info("stop requested by signal %s", signal.Signals(signum).name)
        if server is not None:
            # Start the server's graceful period first. A request in flight (for example a
            # login poll waiting on GitHub) is cancelled after it, in step with the final sync
            # below instead of after it.
            server.should_exit = True
        if watcher is not None:
            watcher.join(SHUTDOWN_TIMEOUT)
        if on_stop is not None:  # the final sync (time limited); a failure never blocks the exit
            with contextlib.suppress(Exception):
                on_stop()
        if thread is not None:
            thread.join(SERVER_JOIN_S)
            if thread.is_alive() and server is not None:
                server.force_exit = True
                thread.join(1.0)
        if sock is not None:
            sock.close()
        if launch_written and launch_file is not None:
            with contextlib.suppress(OSError):
                launch_file.unlink()
        lock.release()


def _reopen_running_instance(lock: InstanceLock) -> None:
    """Tell the running app to reopen its window, then say so. No address is printed.

    The marker holds no secret: the running app issues a new launch value itself.
    """
    if lock.read_info() is None:  # the first run is still starting and opens its own window
        print(catalog.get("serve.already_starting"), file=sys.stderr)
        return
    lock.request_open()
    logger.info("second start: asked the running app to reopen its window")
    print(catalog.get("serve.already_running"), file=sys.stderr)


def _watch_open_requests(
    lock: InstanceLock,
    policy: SecurityPolicy,
    data_dir: Path,
    stop: threading.Event,
    thread: threading.Thread,
    on_open: OpenRequestHandler,
) -> None:
    """Poll for the open request; on one, issue a new launch value and reopen the window.

    Any process of the same account can create the marker. That only reopens the app window
    (and replaces a launch link nobody has used yet), so the marker needs no secret.
    """
    pages: list[Path] = []

    def drop_pages(keep: int) -> None:
        while len(pages) > keep:
            pages.pop(0).unlink(missing_ok=True)

    try:
        while not stop.is_set() and thread.is_alive():
            if lock.take_open_request():
                policy.tokens.reissue_launch()
                page = on_open(policy, data_dir)
                if page is not None:
                    pages.append(page)
            # An older page holds a replaced value. The newest stays until its value is used.
            drop_pages(keep=1 if policy.tokens.launch_value is not None else 0)
            stop.wait(OPEN_POLL_SECONDS)
    finally:
        with contextlib.suppress(OSError):
            drop_pages(keep=0)


def _open_in_browser(policy: SecurityPolicy, data_dir: Path) -> Path:
    """Open a new browser tab on a private redirect page (the launch value is not in argv)."""
    page = write_redirect_page(data_dir, policy.launch_url())
    webbrowser.open(page.as_uri())
    return page


def _install_signal_handlers(stop: threading.Event) -> list[int]:
    """Make SIGINT and SIGTERM set ``stop``. Returns the list that collects the signal numbers."""
    received: list[int] = []

    def handler(signum: int, frame: FrameType | None) -> None:
        received.append(signum)  # no logging here; the main thread logs once the stop is seen
        stop.set()

    # SIGBREAK exists on Windows only. A parent cannot send SIGTERM there (it is a hard kill),
    # so CTRL_BREAK_EVENT is the one way to ask this process to shut down cleanly.
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, handler)
    return received


def _wait_until_stopped(stop: threading.Event, thread: threading.Thread) -> None:
    while not stop.is_set() and thread.is_alive():
        stop.wait(0.2)


def write_redirect_page(directory: Path, url: str) -> Path:
    """Write a private (mode 0600) HTML page that only redirects to ``url``.

    The system browser is opened on this file, not on ``url``: a URL given to
    ``webbrowser.open`` becomes a command-line argument on Linux, which every local user can
    read in ``ps`` or ``/proc/<pid>/cmdline``. ``tempfile.mkstemp`` creates the file with
    mode 0600 and a name nobody can guess.
    """
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0;url={html.escape(url, quote=True)}">'
        "<title>sunReeview</title></head><body></body></html>\n"
    )
    fd, name = tempfile.mkstemp(prefix="launch-", suffix=".html", dir=directory)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(page)
    return Path(name)


def _run_window(
    policy: SecurityPolicy, data_dir: Path, stop: threading.Event, thread: threading.Thread
) -> None:
    """Open the app window. Falls back to the system browser when pywebview is missing.

    Not exercised by the automated tests: they never open a window.
    """
    try:
        import webview  # type: ignore[import-not-found]  # optional dependency
    except ImportError:
        _run_browser(policy, data_dir, stop, thread)
        return
    webview.create_window("sunReeview", policy.launch_url())
    webview.start()


def _run_browser(
    policy: SecurityPolicy, data_dir: Path, stop: threading.Event, thread: threading.Thread
) -> None:
    """Open the system browser on a private redirect page and delete the page when spent."""
    page = write_redirect_page(data_dir, policy.launch_url())
    try:
        # A file URL has no secret in it. The launch value stays in the browser history
        # after the redirect; it is one-time and short-lived.
        webbrowser.open(page.as_uri())
        while not stop.is_set() and thread.is_alive():
            if page.exists() and policy.tokens.launch_value is None:
                page.unlink(missing_ok=True)  # the launch value was used or has expired
            stop.wait(0.2)
    finally:
        with contextlib.suppress(OSError):
            page.unlink(missing_ok=True)
