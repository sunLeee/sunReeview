"""Unit tests for the pure helpers in scripts/regen_golden.py. No anki needed."""

from __future__ import annotations

import json
from types import ModuleType


def test_dump_json_is_canonical(regen: ModuleType) -> None:
    out = regen.dump_json({"b": [1, 2.5], "a": "한글", "c": {"z": 1, "y": None}})
    text = out.decode("utf-8")
    assert text == "\n".join(
        [
            "{",
            '  "a": "한글",',
            '  "b": [',
            "    1,",
            "    2.5",
            "  ],",
            '  "c": {',
            '    "y": null,',
            '    "z": 1',
            "  }",
            "}",
            "",
        ]
    )
    assert not out.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in out


def test_floats_are_rounded_to_six_decimals_and_zero_is_unsigned(regen: ModuleType) -> None:
    data = json.loads(regen.dump_json({"x": 0.12345678, "z": -0.0000001, "i": 3, "t": True}))
    assert data == {"x": 0.123457, "z": 0.0, "i": 3, "t": True}
    assert regen.dump_json({"z": -0.0000001}) == regen.dump_json({"z": 0.0})
