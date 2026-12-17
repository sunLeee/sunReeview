"""When the app syncs: at open, at close, by hand, and optionally every N minutes (2026-12-17).

The moments are the ones of Anki. Without a login, a consent and sync turned on, none of them
sends anything: ``SyncManager.sync_status`` is local, and ``should_sync`` asks it first.

* ``on_open``: one sync in a background thread, so the window does not wait for the network.
* ``on_close``: one last sync with a time limit. A failure or a timeout is only noted: the local
  lines stay on disk and the app closes anyway.
* periodic: off by default. The learner may pick a number of minutes (at least ``MIN_MINUTES``).
  The choice lives in ``<data>/sunreeview/sync-schedule.json``.
* the manual button is ``SyncManager.sync_now`` itself.

Only the standard library is used.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from sunreeview.app.syncstate import atomic_write

__all__ = ["MIN_MINUTES", "Schedule", "SyncTriggers"]

MIN_MINUTES = 5
"""The smallest periodic interval the learner can pick."""
TICK_S = 15.0
"""How often the periodic loop looks at the setting."""
CLOSE_TIMEOUT_S = 12.0
"""The longest the app waits for the final send when the window closes."""


class _Manager(Protocol):
    def sync_status(self) -> dict[str, Any]: ...

    def sync_now(self) -> dict[str, Any]: ...


class Schedule:
    """The periodic setting: ``minutes`` is None (off, the default) or at least ``MIN_MINUTES``."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def minutes(self) -> int | None:
        try:
            data = json.loads(self._path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        value = data.get("periodic_minutes") if isinstance(data, dict) else None
        if isinstance(value, int) and not isinstance(value, bool) and value >= MIN_MINUTES:
            return value
        return None

    def set_minutes(self, minutes: int | None) -> int | None:
        """Store the choice. A value under the minimum is raised to it; None turns it off."""
        if minutes is not None:
            minutes = max(MIN_MINUTES, int(minutes))
        data = {"periodic_minutes": minutes}
        atomic_write(self._path, (json.dumps(data) + "\n").encode("utf-8"))
        return minutes


class SyncTriggers:
    """Runs the manager at the app's moments. One instance per app."""

    def __init__(
        self,
        manager: _Manager,
        schedule: Schedule,
        *,
        close_timeout: float = CLOSE_TIMEOUT_S,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._manager = manager
        self.schedule = schedule
        self._close_timeout = close_timeout
        self._log = log or (lambda _text: None)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.runs: list[str] = []
        """The reasons of the syncs started here (``open``, ``close``, ``periodic``)."""

    def should_sync(self) -> bool:
        """True only when a login, a consent and sync-on are all there. No network call."""
        try:
            status = self._manager.sync_status()
        except Exception:  # a broken local file must not stop the app from opening or closing
            return False
        return bool(
            status.get("logged_in")
            and not status.get("relogin_required")
            and status.get("consented")
            and status.get("sync_enabled")
            and not status.get("erasure_requested")
        )

    def _run(self, reason: str) -> None:
        self.runs.append(reason)
        try:
            result = self._manager.sync_now()
        except Exception as exc:  # the manager never raises; this is a last guard
            self._log(f"sync at {reason} failed: {type(exc).__name__}")
            return
        if not result.get("ok"):
            self._log(f"sync at {reason} did not finish: {(result.get('error') or {}).get('code')}")

    def _spawn(self, reason: str) -> threading.Thread:
        thread = threading.Thread(
            target=self._run, args=(reason,), name=f"sunreeview-sync-{reason}", daemon=True
        )
        self._threads.append(thread)
        thread.start()
        return thread

    def on_open(self) -> bool:
        """Start the sync of the opening, then the periodic loop. True when a sync was started."""
        self._start_periodic()
        if not self.should_sync():
            return False
        self._spawn("open")
        return True

    def on_close(self) -> bool:
        """The final send. Waits at most ``close_timeout``; always returns, never raises."""
        self._stop.set()
        if not self.should_sync():
            return False
        thread = self._spawn("close")
        thread.join(self._close_timeout)
        if thread.is_alive():
            self._log("the final sync took too long; the lines stay on this computer")
        return True

    def _start_periodic(self) -> None:
        thread = threading.Thread(target=self._loop, name="sunreeview-sync-loop", daemon=True)
        thread.start()

    def _loop(self) -> None:
        """Every ``TICK_S`` look at the setting; send when the chosen minutes have passed."""
        waited = 0.0
        while not self._stop.wait(TICK_S):
            minutes = self.schedule.minutes()
            if minutes is None:
                waited = 0.0
                continue
            waited += TICK_S
            if waited >= minutes * 60.0:
                waited = 0.0
                if self.should_sync():
                    self._run("periodic")
