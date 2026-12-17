"""Every warning code the importers can emit has a Korean and an English sentence in the UI."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src" / "sunreeview"
SOURCES = [*(ROOT / "ioport").rglob("*.py"), ROOT / "app" / "local_backend.py"]
SOURCES.append(ROOT / "web" / "demo_backend.py")
CODE = re.compile(r"\"(W_[A-Z0-9_]+)\"")


def test_every_import_warning_code_has_ui_text() -> None:
    codes = {code for path in SOURCES for code in CODE.findall(path.read_text(encoding="utf-8"))}
    assert {"W_UNSUPPORTED", "W_NOTE_SKIPPED", "W_MEDIA_MISSING"} <= codes
    i18n = (ROOT / "web" / "static" / "i18n.js").read_text(encoding="utf-8")
    keys = re.findall(r"\"import\.warn\.(W_[A-Z0-9_]+)\"", i18n)
    for code in sorted(codes):
        # Once for English and once for Korean.
        assert keys.count(code) == 2, code
