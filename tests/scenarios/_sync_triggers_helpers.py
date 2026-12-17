"""Helpers of the sync trigger scenarios: an app data folder with local lines, the real
``SyncManager`` and ``SyncTriggers``, and the PR flow of ``_fake_github`` (never a real server)."""

from __future__ import annotations

from pathlib import Path

from _fake_github import FakeGitHubState
from _p_e2e_helpers import read_file
from _sync_client_helpers import T0, Clock, make_rev

from sunreeview.app.sync import SyncManager
from sunreeview.app.sync_triggers import Schedule, SyncTriggers
from sunreeview.ids import new_device_id
from sunreeview.store.eventlog import EventLogWriter, LocalLayout, list_devices
from sunreeview.store.profile import CONSENT_ITEMS

OP = 1
REPO = "op/records"


class Binder:
    """The study backend's side of the move: it records detach and attach calls."""

    def __init__(self, layout: LocalLayout) -> None:
        self.layout = layout
        self.device: str | None = None
        self.calls: list[str] = []

    def detach(self) -> None:
        self.calls.append("detach")

    def attach(self, layout: LocalLayout, device_id: str | None) -> None:
        self.calls.append("attach")
        self.layout = layout
        devices = list_devices(layout.events_root) if layout.events_root.is_dir() else []
        self.device = device_id or (devices[0] if devices else new_device_id())


class App:
    """One learner install: local lines in ``local/learners/1``, a manager, the triggers."""

    def __init__(self, tmp_path: Path, base: str, state: FakeGitHubState, uid: int, name: str):
        self.state, self.uid = state, uid
        state.add_user(uid, name)
        self.data = tmp_path / f"data-{name}"
        self.clock = Clock()
        self.mgr = SyncManager(
            self.data,
            client_id=state.client_id,
            operator_repo=REPO,
            api_base=base,
            github_base=base,
            now=self.clock.now,
            sleep=self.clock.sleep,
        )
        self.binder = Binder(LocalLayout(self.data / "local" / "learners" / "1"))
        self.mgr.local_binder = self.binder
        self.triggers = SyncTriggers(self.mgr, Schedule(self.data / "sunreeview" / "s.json"))
        self._ms = T0

    def study(self, count: int, *, device: str = "d-aaaaaaaaaaaa") -> None:
        """Write lines the way the study backend does: into its current folder and device."""
        layout = self.binder.layout
        device = self.binder.device or device
        with EventLogWriter(layout, device, clock=self._tick, durable=False) as writer:
            for _ in range(count):
                writer.append_new(lambda seq, ts: make_rev(seq, ts, 1))

    def _tick(self) -> int:
        self._ms += 1000
        return self._ms

    def login(self) -> None:
        start = self.mgr.login_start()
        self.state.approve_device(start["user_code"], self.uid)
        self.clock.advance(start["interval"] + 1)
        assert self.mgr.login_poll()["status"] == "ok"

    def consent(self, history: str = "all") -> None:
        assert self.mgr.grant_consent(list(CONSENT_ITEMS), history=history)["ok"]

    def lines_on_server(self, login: str) -> int:
        """Lines of this learner's events on the fork branch (the open pull request)."""
        total = 0
        layout = self.mgr._layout(self.uid)
        for path in sorted(layout.events_root.glob("d-*/*.jsonl")):
            remote = f"learners/{self.uid}/events/{path.parent.name}/{path.name}"
            data = read_file(
                self.state_base, None, f"{login}/records", remote, f"learner/{self.uid}"
            )
            total += (data or b"").count(b"\n")
        return total

    state_base = ""
