"""An in-memory sync backend for ``sunreeview serve --demo``.

It has the same methods as ``sunreeview.app.sync.SyncManager`` but holds everything in memory:
no network, no file, no token. The login waits a few polls and then approves itself. The
extra method ``simulate(scenario)`` switches on a fault (offline, relogin needed, a refusal of
the server, the server's sync-off state) or an outcome of the login, so every state of the
screen can be reached by clicking.
"""

from __future__ import annotations

import datetime
import threading
import time
from collections.abc import Callable
from typing import Any

from sunreeview.web.sync_api import SyncError

CONSENT_VERSION = "2026-12-a"
CONSENT_ITEMS = [
    "card_id",
    "rating",
    "timestamp",
    "duration",
    "sched_state",
    "device_id",
    "utc_offset",
    "app_version",
    "deck_version",
]
# One real line of the format of data contract 6.8 (a new card answered Good).
SAMPLE_LINE = (
    '{"v":1,"seq":3,"ts":1797471123456,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07",'
    '"rating":3,"rk":0,"fq":"new","did":"m5xk2r7tq3ab","ms":8421,"ivl":-600,"lastivl":0,'
    '"fac":224,"day":"2026-12-17","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6","pe":null,'
    '"after":{"ty":1,"qu":1,"due":1797471723,"ivl":0,"fac":0,"left":1,"s":2.3065,'
    '"d":2.1175,"lrt":1797471123}}'
)
PREVIEW_LINES = [
    SAMPLE_LINE,
    '{"v":1,"seq":4,"ts":1797471730000,"k":"rev","card":"e4ajq7ngxz5k2mrw-t9f3a1c07",'
    '"rating":3,"rk":0,"fq":"learn","did":"m5xk2r7tq3ab","ms":5100,"ivl":1,"lastivl":-600,'
    '"fac":224,"day":"2026-12-17","off":540,"sched":"fsrs6","cv":"a1b2c3d4e5f6",'
    '"pe":"d-k3q7x2m6a4tb:3","after":{"ty":2,"qu":2,"due":"2026-12-18","ivl":1,"fac":2500,'
    '"left":0,"s":2.3065,"d":2.1175,"lrt":1797471730}}',
]
USER_CODE = "WDJB-MJHT"
VERIFICATION_URI = "https://github.com/login/device"
DEMO_LOGIN = "octocat-demo"
FAULTS = ("offline", "relogin", "reject", "server_sync_off")
OUTCOMES = ("login_denied", "login_expired", "more_lines", "erase_done", "reset")
PR_SCENARIOS = ("pr_open", "pr_pending_approval", "pr_rejected", "pr_merged")
PR_URL = "https://github.com/demo-operator/records/pull/7"
MIN_MINUTES = 5


class DemoSyncBackend:
    """Holds the states K0 to K5 of data contract 10.2 in memory."""

    def __init__(
        self,
        *,
        approve_after: int = 2,
        sync_delay: float = 0.8,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._approve_after = approve_after
        self._sync_delay = sync_delay
        self._now = now
        self._sleep = sleep
        self._lock = threading.Lock()
        self._logged_in = False
        self._needs_relogin = False
        self._login_polls: int | None = None  # None: no login is running
        self._login_outcome: str | None = None  # "denied" or "expired" for the next poll
        self._consented = False
        self._enabled = False
        self._epoch = 0
        self._pending = 12
        self._sealed = 0
        self._last_sync_at: float | None = None
        self._erasure = False
        self._erased = False
        self._fault: str | None = None
        self._error: dict[str, str] | None = None
        self._pr: str | None = None  # open, pending_approval, rejected or merged (profile P)
        self._merged = 0
        self._minutes: int | None = None
        self._busy = False

    # ----- status ---------------------------------------------------------------------

    def _state(self) -> str:
        if self._erased:
            return "erased"
        if self._erasure:
            return "erasure_requested"
        if self._needs_relogin:
            return "relogin_required"
        if not self._logged_in:
            return "logged_out"
        if not self._consented:
            return "needs_consent"
        return "sync_on" if self._enabled else "sync_off"

    def sync_status(self) -> dict[str, Any]:
        with self._lock:
            return self._status()

    def _status(self) -> dict[str, Any]:
        last = None
        if self._last_sync_at is not None:
            last = datetime.datetime.fromtimestamp(self._last_sync_at, datetime.UTC).isoformat()
        return {
            "demo": True,
            "state": self._state(),
            "login": DEMO_LOGIN if self._logged_in else None,
            "enabled": self._enabled,
            "epoch": self._epoch,
            "consent_version": CONSENT_VERSION if self._consented else None,
            "last_sync_at": last,
            "pending_lines": self._pending if self._consented else 0,
            "sealed_lines": self._sealed,
            "error": self._error,
            "online": self._fault != "offline",
            "fault": self._fault,
            "syncing": self._busy,
            "periodic_minutes": self._minutes,
            "periodic_min": MIN_MINUTES,
            **self._pr_status(),
        }

    def _pr_status(self) -> dict[str, Any]:
        pr = self._pr
        shown = pr is not None and self._consented
        return {
            "pr_number": 7 if shown else None,
            "pr_url": PR_URL if shown else None,
            "pr_pending": pr in ("open", "pending_approval", "rejected") and self._consented,
            "pr_merged": pr == "merged",
            "merged_prs": self._merged,
            "pending_approval": pr == "pending_approval",
            "rejected": pr == "rejected",
            "reject_codes": ["E_SCHEMA", "E_APPEND"] if pr == "rejected" else [],
        }

    # ----- login ----------------------------------------------------------------------

    def login_start(self) -> dict[str, Any]:
        with self._lock:
            self._login_polls = 0
            self._login_outcome = None
            return {
                "verification_uri": VERIFICATION_URI,
                "user_code": USER_CODE,
                "interval": 1,
                "expires_in": 900,
            }

    def login_poll(self) -> dict[str, Any]:
        with self._lock:
            if self._login_polls is None:
                return {"status": "expired"}
            if self._login_outcome in ("denied", "expired"):
                self._login_polls = None
                return {"status": self._login_outcome}
            self._login_polls += 1
            if self._login_polls <= self._approve_after:
                return {"status": "pending"}
            self._login_polls = None
            self._logged_in = True
            self._needs_relogin = False
            self._erased = False
            self._erasure = False
            self._error = None
            if self._fault == "relogin":
                self._fault = None
            return {"status": "ok", "login": DEMO_LOGIN}

    # ----- consent --------------------------------------------------------------------

    def consent_text(self) -> dict[str, Any]:
        return {
            "items": list(CONSENT_ITEMS),
            "sample_line": SAMPLE_LINE,
            "version": CONSENT_VERSION,
            "preview": "".join(line + "\n" for line in PREVIEW_LINES),
        }

    def grant_consent(self, items: list[str], history: str = "all") -> dict[str, Any]:
        with self._lock:
            self._require_login()
            if sorted(items) != sorted(CONSENT_ITEMS):
                raise SyncError("E_CONSENT", "All nine items must be accepted to send anything.")
            self._consented = True
            self._enabled = True
            self._epoch = max(self._epoch, 1)
            if history == "from_now":  # the lines made so far are sealed, not sent
                self._sealed += self._pending
                self._pending = 0
            return self._status()

    # ----- switch, send, erase, logout ------------------------------------------------

    def set_sync(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._require_login()
            if not self._consented:
                raise SyncError("E_CONSENT", "Accept the consent text first.")
            if enabled and not self._enabled:
                if self._fault == "offline":
                    raise SyncError("E_OFFLINE", "No connection. Try again when you are online.")
                self._epoch += 1
                self._enabled = True
            elif not enabled and self._enabled:
                self._enabled = False
                self._sealed += self._pending  # lines of the off time are never sent
                self._pending = 0
            return self._status()

    def sync_now(self) -> dict[str, Any]:
        with self._lock:
            self._require_login()
            if not self._consented:
                raise SyncError("E_CONSENT", "Accept the consent text before you sync.")
            if not self._enabled:
                raise SyncError("E_SYNC_OFF", "Sync is off. Turn it on to send records.")
            self._fail_on_fault()
            sent = self._pending
            delay = self._sync_delay
            self._busy = True
        try:
            if delay:
                self._sleep(delay)
        finally:
            with self._lock:
                self._busy = False
        with self._lock:
            self._fail_on_fault()
            if sent and self._pr in (None, "merged"):
                self._pr = "open"
            self._pending = 0
            self._last_sync_at = self._now()
            self._error = None
            return {
                "sent_lines": sent,
                "files": 1 if sent else 0,
                "bytes": sent * 420,
                "merged": "queued" if sent else "done",
                "at": datetime.datetime.fromtimestamp(self._last_sync_at, datetime.UTC).isoformat(),
            }

    def set_schedule(self, minutes: int | None) -> dict[str, Any]:
        with self._lock:
            self._minutes = None if minutes is None else max(MIN_MINUTES, minutes)
            return self._status()

    def request_erasure(self) -> dict[str, Any]:
        with self._lock:
            self._require_login()
            self._erasure = True
            self._enabled = False
            self._sealed += self._pending
            self._pending = 0
            return self._status()

    def logout(self) -> None:
        with self._lock:
            self._logged_in = False
            self._needs_relogin = False
            self._login_polls = None
            self._error = None

    # ----- demo only ------------------------------------------------------------------

    def simulate(self, scenario: str) -> dict[str, Any]:
        """Switch on a fault or an outcome. ``reset`` clears faults. Unknown names are errors."""
        with self._lock:
            if scenario in FAULTS:
                self._fault = scenario
            elif scenario == "login_denied":
                self._login_outcome = "denied"
            elif scenario == "login_expired":
                self._login_outcome = "expired"
            elif scenario == "more_lines":
                self._pending += 25
            elif scenario == "erase_done":
                self._erased = True
                self._erasure = False
                self._consented = False
                self._enabled = False
                self._logged_in = False
            elif scenario in PR_SCENARIOS:
                self._pr = scenario.removeprefix("pr_")
                if self._pr == "merged":
                    self._merged += 1
            elif scenario == "reset":
                self._pr = None
                self._fault = None
                self._error = None
                self._login_outcome = None
            else:
                raise SyncError("bad_request", "Unknown demo scenario.", status=400)
            return self._status()

    # ----- helpers --------------------------------------------------------------------

    def _require_login(self) -> None:
        if self._needs_relogin or not self._logged_in:
            raise SyncError("E_AUTH", "Log in with GitHub first.")

    def _fail_on_fault(self) -> None:
        """Raise the error of the active fault and keep it as the last error."""
        fault = self._fault
        if fault is None:
            return
        errors = {
            "offline": SyncError("E_OFFLINE", "No connection. Records stay on this computer."),
            "relogin": SyncError("E_AUTH", "The login has expired. Log in again."),
            "reject": SyncError(
                "E_SCHEMA",
                "The server refused the records.",
                detail={
                    "path": "events/d-k3q7x2m6a4tb/2026-12.jsonl",
                    "line": 12,
                    "detail": "unknown key",
                },
            ),
            "server_sync_off": SyncError("E_SYNC_OFF", "The server says sync is off."),
        }
        error = errors[fault]
        self._error = {"code": error.code, "message": error.message}
        if fault == "relogin":
            self._needs_relogin = True
            self._logged_in = False
        raise error
