"""Build the sync parts of the running app from the environment (2026-12-17 decision).

Sync needs two facts that belong to the operator: the GitHub OAuth client id and the records
repository (``owner/name``). They come from ``SUNREEVIEW_GITHUB_CLIENT_ID`` and
``SUNREEVIEW_OPERATOR_REPO``. Without both, the app has no sync backend and stays local only: it
makes no request at all. ``SUNREEVIEW_GITHUB_API_BASE`` and ``SUNREEVIEW_GITHUB_BASE`` replace
the two GitHub addresses (for a test server). Only the standard library is used.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sunreeview.app.devflow import GITHUB_BASE
from sunreeview.app.gh_transport import GITHUB_API_BASE
from sunreeview.app.sync import SyncManager
from sunreeview.app.sync_triggers import Schedule, SyncTriggers

__all__ = ["wire_sync"]

CLIENT_ID_ENV = "SUNREEVIEW_GITHUB_CLIENT_ID"
REPO_ENV = "SUNREEVIEW_OPERATOR_REPO"


def wire_sync(
    data_dir: Path, backend: Any, env: Mapping[str, str] | None = None
) -> tuple[Any, Callable[[], None] | None]:
    """Return ``(sync backend of the screen, final-sync callback)``, or ``(None, None)``.

    The sync at opening starts here, in a background thread. The callback runs the final send
    with a time limit; it is meant for the moment after the window has closed.
    """
    env = os.environ if env is None else env
    client_id, repo = env.get(CLIENT_ID_ENV), env.get(REPO_ENV)
    if not client_id or not repo:
        return None, None
    from sunreeview.web.sync_screen import ManagerScreen

    manager = SyncManager(
        data_dir,
        client_id=client_id,
        operator_repo=repo,
        api_base=env.get("SUNREEVIEW_GITHUB_API_BASE", GITHUB_API_BASE),
        github_base=env.get("SUNREEVIEW_GITHUB_BASE", GITHUB_BASE),
    )
    if hasattr(backend, "attach") and hasattr(backend, "detach"):
        manager.local_binder = backend
    schedule = Schedule(Path(data_dir) / "sunreeview" / "sync-schedule.json")
    triggers = SyncTriggers(manager, schedule, log=lambda text: print(text, file=sys.stderr))
    triggers.on_open()
    return ManagerScreen(manager, schedule), triggers.on_close
