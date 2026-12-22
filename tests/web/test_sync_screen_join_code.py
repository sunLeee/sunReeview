"""The real sync screen adapter hands the join code to the manager (it once did not)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sunreeview.app.sync import JoinCodeError
from sunreeview.web.sync_api import SyncError
from sunreeview.web.sync_screen import ManagerScreen


class _Manager:
    def __init__(self, error: JoinCodeError | None = None) -> None:
        self.error = error
        self.seen: list[str] = []

    def set_join_code(self, code: str) -> dict[str, object]:
        if self.error:
            raise self.error
        self.seen.append(code)
        return {"ok": True, "join_code_set": True}

    def screen_status(self) -> dict[str, object]:
        return {"state": "sync_on", "join_code_set": bool(self.seen)}


def _screen(manager: _Manager) -> ManagerScreen:
    schedule = SimpleNamespace(minutes=lambda: None)
    return ManagerScreen(manager, schedule)  # type: ignore[arg-type]  # fake manager has only the used methods


def test_join_code_reaches_manager_and_errors_reach_the_screen() -> None:
    """The screen forwards the code once and turns a refusal into a SyncError."""
    manager = _Manager()
    status = _screen(manager).set_join_code("abc")
    assert manager.seen == ["abc"] and status["join_code_set"] is True

    refusing = _Manager(JoinCodeError("E_AUTH", "Log in before you enter the join code."))
    with pytest.raises(SyncError) as caught:
        _screen(refusing).set_join_code("abc")
    assert caught.value.code == "E_AUTH"
