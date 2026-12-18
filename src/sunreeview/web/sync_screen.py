"""Adapter between ``SyncManager`` and the sync screen (``web/sync_api.py``).

The manager answers with result dicts (``ok`` false plus ``error``) and K-code states. The
screen wants the shape documented in ``sync_api`` and an exception for a failure. This class
translates both ways and adds the periodic setting. It holds no state of its own.
"""

from __future__ import annotations

import datetime
from typing import Any

from sunreeview.app.sync import JoinCodeError, SyncManager
from sunreeview.app.sync_triggers import MIN_MINUTES, Schedule
from sunreeview.web.sync_api import SyncError

NETWORK_CODES = {"E_NETWORK": "E_OFFLINE"}
MESSAGES = {
    "E_OFFLINE": "No connection. Records stay on this computer.",
    "E_AUTH": "Log in with GitHub first.",
    "E_CONSENT": "Accept the consent text first.",
}


def _raise(result: dict[str, Any]) -> None:
    """Turn a failed manager result into a ``SyncError`` the screen can show."""
    error = result.get("error")
    if not isinstance(error, dict):
        return
    code = str(error.get("code") or "internal_error")
    code = NETWORK_CODES.get(code, code)
    detail = str(error.get("detail") or "")
    raise SyncError(code, MESSAGES.get(code) or detail or "The sync did not finish.")


class ManagerScreen:
    """The ``SyncBackend`` of the real app."""

    def __init__(self, manager: SyncManager, schedule: Schedule) -> None:
        self.manager = manager
        self.schedule = schedule

    def sync_status(self) -> dict[str, Any]:
        status = self.manager.screen_status()
        status["periodic_minutes"] = self.schedule.minutes()
        status["periodic_min"] = MIN_MINUTES
        return status

    def login_start(self) -> dict[str, Any]:
        result = self.manager.login_start()
        _raise(result)
        return result

    def login_poll(self) -> dict[str, Any]:
        return self.manager.login_poll()

    def consent_text(self) -> dict[str, Any]:
        return self.manager.consent_text()

    def grant_consent(self, items: list[str], history: str = "all") -> dict[str, Any]:
        _raise(self.manager.grant_consent(items, history=history))
        return self.sync_status()

    def set_sync(self, enabled: bool) -> dict[str, Any]:
        _raise(self.manager.set_sync(enabled))
        return self.sync_status()

    def sync_now(self) -> dict[str, Any]:
        result = self.manager.sync_now()
        _raise(result)
        sent = int(result.get("sent_lines") or 0)
        merged = result.get("merged")
        return {
            "sent_lines": sent,
            "files": 1 if sent else 0,
            "bytes": int(result.get("sent_bytes") or 0),
            "merged": merged if isinstance(merged, str) else None,
            "at": datetime.datetime.now(datetime.UTC).isoformat(),
        }

    def request_erasure(self) -> dict[str, Any]:
        _raise(self.manager.request_erasure())
        return self.sync_status()

    def logout(self) -> None:
        self.manager.logout()

    def set_schedule(self, minutes: int | None) -> dict[str, Any]:
        self.schedule.set_minutes(minutes)
        return self.sync_status()

    def set_join_code(self, code: str) -> dict[str, Any]:
        """Pass the join code to the manager once; only the signature is kept."""
        try:
            self.manager.set_join_code(code)
        except JoinCodeError as err:
            raise SyncError(err.code, str(err)) from err
        return self.sync_status()
