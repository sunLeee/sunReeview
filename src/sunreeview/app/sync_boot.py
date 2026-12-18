"""Build the sync parts of the running app from the course settings (2026-12-18 decision).

Sync needs two facts that belong to the course: the GitHub OAuth client id and the records
repository (``owner/name``). ``course_config.load_course`` resolves them (environment, then
``course.json``, then the bundled defaults). Without both, the app has no sync backend and stays
local only: it makes no request at all. ``SUNREEVIEW_GITHUB_API_BASE`` and
``SUNREEVIEW_GITHUB_BASE`` replace the two GitHub addresses (for a test server). Only the
standard library is used.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sunreeview.app.course_config import CourseSettings
from sunreeview.app.devflow import GITHUB_BASE
from sunreeview.app.gh_transport import GITHUB_API_BASE
from sunreeview.app.sync import SyncManager
from sunreeview.app.sync_triggers import Schedule, SyncTriggers

__all__ = ["start_sync"]


def start_sync(
    data_dir: Path, backend: Any, course: CourseSettings, env: Mapping[str, str] | None = None
) -> tuple[Any, SyncTriggers]:
    """Return ``(sync backend of the screen, triggers)`` for a course that is ``ready``.

    The sync at opening starts here, in a background thread. ``triggers.on_close`` runs the final
    send with a time limit; it is meant for the moment after the window has closed.
    """
    env = os.environ if env is None else env
    if course.operator_repo is None or course.client_id is None:
        raise ValueError("the course needs operator_repo and client_id")
    from sunreeview.web.sync_screen import ManagerScreen

    manager = SyncManager(
        data_dir,
        client_id=course.client_id,
        operator_repo=course.operator_repo,
        api_base=env.get("SUNREEVIEW_GITHUB_API_BASE", GITHUB_API_BASE),
        github_base=env.get("SUNREEVIEW_GITHUB_BASE", GITHUB_BASE),
    )
    if hasattr(backend, "attach") and hasattr(backend, "detach"):
        manager.local_binder = backend
    schedule = Schedule(Path(data_dir) / "sunreeview" / "sync-schedule.json")
    triggers = SyncTriggers(manager, schedule, log=lambda text: print(text, file=sys.stderr))
    triggers.on_open()
    return ManagerScreen(manager, schedule), triggers
