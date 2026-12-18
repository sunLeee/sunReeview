"""The course and teacher-mode parts of the running app, switchable without a restart.

The web server builds its routes once, so the two things a learner or a teacher turns on later
sit behind small stand-ins that always exist:

* ``LiveSync`` is the ``SyncBackend`` of the sync screen. Until a course is connected it answers
  ``sync_unavailable`` (the screen then shows the local-only note); after ``save_course`` it
  forwards to a ``ManagerScreen``.
* ``LiveOps`` plays the reader, the mirror and the dispatcher of the operator screen. Until the
  teacher mode is turned on it raises ``OpsNotEnabled`` (the route answers ``ops_not_enabled``).

``CourseRuntime`` owns both, reads the files of ``course_config`` and does the wiring that
``sync_boot`` and ``records_sync`` need. The routes in ``web/course_api.py`` call it.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sunreeview.app import course_config as cc
from sunreeview.app import records_sync as rs
from sunreeview.app.ops_dispatch import WorkflowDispatcher
from sunreeview.app.sync_boot import start_sync
from sunreeview.app.sync_triggers import SyncTriggers
from sunreeview.stats.teacher import OpsReader
from sunreeview.web.ops_api import OpsNotEnabled
from sunreeview.web.sync_api import UNAVAILABLE_TEXT, SyncError

__all__ = ["CourseRuntime", "LiveOps", "LiveSync", "MirrorBuilder"]

logger = logging.getLogger("sunreeview.course")

MirrorBuilder = Callable[[str, Path, "str | None"], Any]
"""``(records repo, data dir, token)`` to a started-later ``MirrorLoop`` (a fake in tests)."""

REFRESH_MINUTES = 30
STATE_LOGGED_OUT = "logged_out"


class LiveSync:
    """``SyncBackend`` that forwards to the current ``ManagerScreen`` (or says it is not set up)."""

    def __init__(self) -> None:
        self._inner: Any = None

    def set(self, inner: Any) -> None:
        self._inner = inner

    def _need(self) -> Any:
        inner = self._inner
        if inner is None:
            raise SyncError("sync_unavailable", UNAVAILABLE_TEXT, status=501)
        return inner

    def sync_status(self) -> dict[str, Any]:
        return self._need().sync_status()  # type: ignore[no-any-return]

    def login_start(self) -> dict[str, Any]:
        return self._need().login_start()  # type: ignore[no-any-return]

    def login_poll(self) -> dict[str, Any]:
        return self._need().login_poll()  # type: ignore[no-any-return]

    def consent_text(self) -> dict[str, Any]:
        return self._need().consent_text()  # type: ignore[no-any-return]

    def grant_consent(self, items: list[str], history: str = "all") -> dict[str, Any]:
        return self._need().grant_consent(items, history)  # type: ignore[no-any-return]

    def set_sync(self, enabled: bool) -> dict[str, Any]:
        return self._need().set_sync(enabled)  # type: ignore[no-any-return]

    def sync_now(self) -> dict[str, Any]:
        return self._need().sync_now()  # type: ignore[no-any-return]

    def request_erasure(self) -> dict[str, Any]:
        return self._need().request_erasure()  # type: ignore[no-any-return]

    def logout(self) -> None:
        self._need().logout()

    def set_schedule(self, minutes: int | None) -> dict[str, Any]:
        return self._need().set_schedule(minutes)  # type: ignore[no-any-return]

    def set_join_code(self, code: str) -> dict[str, Any]:
        return self._need().set_join_code(code)  # type: ignore[no-any-return]


class LiveOps:
    """Reader, mirror and dispatcher of the operator screen, empty until the mode is on."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reader: OpsReader | None = None
        self._loop: Any = None
        self._dispatcher: WorkflowDispatcher | None = None

    @property
    def enabled(self) -> bool:
        return self._reader is not None

    def set(self, reader: OpsReader, loop: Any, dispatcher: WorkflowDispatcher) -> None:
        with self._lock:
            self._reader, self._loop, self._dispatcher = reader, loop, dispatcher

    def clear(self) -> Any:
        """Forget the parts and return the old mirror loop (the caller stops it)."""
        with self._lock:
            loop = self._loop
            self._reader = self._loop = self._dispatcher = None
        return loop

    def _parts(self) -> tuple[OpsReader, Any, WorkflowDispatcher]:
        with self._lock:
            reader, loop, dispatcher = self._reader, self._loop, self._dispatcher
        if reader is None or dispatcher is None:
            raise OpsNotEnabled
        return reader, loop, dispatcher

    # reader
    def learners(self) -> dict[str, Any]:
        return self._parts()[0].learners()

    def learner(self, gid: int) -> dict[str, Any] | None:
        return self._parts()[0].learner(gid)

    def cohort(self) -> dict[str, Any]:
        return self._parts()[0].cohort()

    # mirror
    def status(self) -> dict[str, Any]:
        return self._parts()[1].status()  # type: ignore[no-any-return]

    def trigger(self) -> None:
        self._parts()[1].trigger()

    # dispatcher
    def availability(self) -> dict[str, Any]:
        return self._parts()[2].availability()

    def dispatch(self) -> None:
        self._parts()[2].dispatch()

    def run_status(self) -> dict[str, Any]:
        return self._parts()[2].run_status()


class CourseRuntime:
    """Reads, saves and applies the course and the teacher-mode settings of one data folder."""

    def __init__(
        self,
        data_dir: Path,
        *,
        env: Mapping[str, str] | None = None,
        defaults_path: Path = cc.DEFAULTS_PATH,
        mirror_builder: MirrorBuilder | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._env = os.environ if env is None else env
        self._defaults = defaults_path
        self._mirror_builder = mirror_builder or self._default_mirror
        self._lock = threading.RLock()
        self._backend: Any = None
        self._screen: Any = None
        self._triggers: SyncTriggers | None = None
        self._wired = False
        self.sync = LiveSync()
        self.ops = LiveOps()

    # ----- start and stop -------------------------------------------------------------

    def wire(self, backend: Any) -> tuple[LiveSync, Callable[[], None]]:
        """The ``sync_wiring`` of the server: apply the saved settings, return the stand-in."""
        with self._lock:
            self._backend = backend
            self._wired = True
            self._connect(self._course())
            try:
                self._start_ops()
            except Exception:  # a broken teacher setup must not stop the learner app
                logger.exception("the teacher mode could not start")
        return self.sync, self.on_close

    def on_close(self) -> None:
        """After the window closed: the final send, then stop the mirror loop."""
        with self._lock:
            triggers = self._triggers
            loop = self.ops.clear()
        if triggers is not None:
            triggers.on_close()
        if loop is not None:
            loop.stop()

    # ----- the course (learner side) ---------------------------------------------------

    def _course(self) -> cc.CourseSettings:
        return cc.load_course(self._data_dir, self._env, self._defaults)

    def _sync_state(self) -> str | None:
        screen = self._screen
        if screen is None:
            return None
        return str(screen.manager.screen_status().get("state"))

    def _connect(self, course: cc.CourseSettings) -> None:
        if not course.ready:
            return
        screen, triggers = start_sync(self._data_dir, self._backend, course, self._env)
        self._screen, self._triggers = screen, triggers
        self.sync.set(screen)

    def course_view(self) -> dict[str, Any]:
        with self._lock:
            course = self._course()
            state = self._sync_state()
        locked = None
        if course.repo_source == cc.SOURCE_ENV:
            locked = "env"
        elif state not in (None, STATE_LOGGED_OUT):
            locked = "logged_in"
        ops = cc.load_ops(self._data_dir, self._env)
        return {
            "sync": {
                "ready": course.ready,
                "operator_repo": course.operator_repo,
                "client_id": course.client_id,
                "repo_source": course.repo_source,
                "client_id_source": course.client_id_source,
                "needs_client_id": course.client_id is None,
                "locked": locked,
            },
            "ops": {
                "enabled": self.ops.enabled,
                "records_repo": ops.records_repo,
                "has_token": ops.has_token,
                "token_from_env": ops.token_from_env,
            },
        }

    def save_course(self, operator_repo: object, client_id: object = None) -> None:
        """Save ``course.json`` and connect the sync without a restart.

        Raises ``CourseConfigError`` for a bad value or when the course may not change now
        (the environment decides it, or the learner is logged in).
        """
        with self._lock:
            current = self._course()
            if current.repo_source == cc.SOURCE_ENV:
                raise cc.CourseConfigError(
                    "course_locked", "The course is set by the environment of this computer."
                )
            if self._sync_state() not in (None, STATE_LOGGED_OUT):
                raise cc.CourseConfigError(
                    "course_logged_in", "Log out of GitHub on the sync screen first."
                )
            if current.client_id_source == cc.SOURCE_ENV:
                client_id = None
            cc.save_course(self._data_dir, operator_repo, client_id)
            self._stop_sync()
            self._connect(self._course())

    def _stop_sync(self) -> None:
        triggers = self._triggers
        if triggers is not None:
            triggers.on_close()  # logged out here: it only stops the periodic loop
        self._screen = self._triggers = None
        self.sync.set(None)

    # ----- the teacher mode ------------------------------------------------------------

    def save_ops(self, records_repo: object, token: object = None, *, set_token: bool) -> None:
        """Save ``ops.json`` (and the token), then start the operator parts without a restart."""
        with self._lock:
            cc.save_ops(self._data_dir, records_repo, token, set_token=set_token)
            self._start_ops()

    def disable_ops(self) -> None:
        with self._lock:
            cc.clear_ops(self._data_dir)
            loop = self.ops.clear()
        if loop is not None:
            loop.stop()

    def _start_ops(self) -> None:
        settings = cc.load_ops(self._data_dir, self._env)
        old = self.ops.clear()
        if old is not None:
            old.stop()
        if settings.records_repo is None:
            return
        repo = settings.records_repo
        token = cc.read_ops_token(self._data_dir, self._env)
        loop = self._mirror_builder(repo, self._data_dir, token)
        reader = OpsReader(loop.folder)
        dispatcher = WorkflowDispatcher(
            lambda: repo,
            token=token,
            api_base=self._env.get("SUNREEVIEW_GITHUB_API_BASE", rs.DEFAULT_API_BASE),
            logger=logging.getLogger("sunreeview.ops"),
        )
        loop.attach(reader.invalidate)
        loop.start()
        self.ops.set(reader, loop, dispatcher)

    def _default_mirror(self, repo: str, data_dir: Path, token: str | None) -> Any:
        return rs.build_loop(
            repo,
            None,
            data_dir,
            REFRESH_MINUTES,
            api_base=self._env.get("SUNREEVIEW_GITHUB_API_BASE"),
            token=token,
        )
