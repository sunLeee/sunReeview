"""An in-memory ``SettingsBackend`` for ``sunreeview serve --demo``.

``DemoSettingsBackend`` is the demo study backend plus the three settings methods. Nothing is
written to disk. Each deck gets its own preset. The first deck has a teacher preset (steps and
a retention) so the screen shows values from all three sources. Writes go through the same
validation as the real backend (``cfg`` events are checked by ``events.event_from_dict``).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from sunreeview import events as ev
from sunreeview.ids import new_base32_id
from sunreeview.web.backend import BadRequestError, NotFoundError
from sunreeview.web.demo_backend import DemoBackend
from sunreeview.web.settings_api import SettingsInputs

_TEACHER_PRESET: dict[str, Any] = {
    "learn_steps_min": [2.0, 15.0],
    "desired_retention": 0.92,
    "graduating_interval_days": 2,
}


class DemoSettingsBackend(DemoBackend):
    """The demo backend with editable study settings."""

    def __init__(self) -> None:
        super().__init__()
        self._preset_of: dict[str, str] = {}
        self._presets: dict[str, dict[str, Any]] = {}
        self._cfg: dict[tuple[str, str], Any] = {}
        self.cfg_lines: list[dict[str, Any]] = []

    def _preset_for(self, deck_id: str) -> str:
        preset_id = self._preset_of.get(deck_id)
        if preset_id is None:
            preset_id = new_base32_id()
            self._preset_of[deck_id] = preset_id
            first = next(iter(self._decks), None)
            self._presets[preset_id] = copy.deepcopy(_TEACHER_PRESET) if deck_id == first else {}
        return preset_id

    def settings_inputs(self, deck_id: str) -> SettingsInputs:
        deck = self._decks.get(deck_id)
        if deck is None:
            raise NotFoundError("There is no such deck.")
        preset_id = self._preset_for(deck_id)
        return SettingsInputs(
            deck_id=deck_id,
            deck_name=deck.name,
            preset_id=preset_id,
            preset=copy.deepcopy(self._presets[preset_id]),
            cfg=dict(self._cfg),
        )

    def write_cfg(self, key: str, scope: str, val: Any) -> None:
        line = {"v": 1, "seq": len(self.cfg_lines) + 1, "ts": 1, "k": "cfg"}
        line.update(key=key, scope=scope, val=val)
        try:
            ev.event_from_dict(line)
        except ev.EventError as exc:
            raise BadRequestError("The setting was refused.") from exc
        self.cfg_lines.append(line)
        if val is None:
            self._cfg.pop((key, scope), None)
        else:
            self._cfg[(key, scope)] = val

    def write_preset(self, preset_id: str, values: Mapping[str, Any]) -> None:
        preset = self._presets.get(preset_id)
        if preset is None:
            raise NotFoundError("There is no such preset.")
        for name, value in values.items():
            if value is None:
                preset.pop(name, None)
            else:
                preset[name] = value
