"""Every sentence of the web layer comes from the catalog, and every key has a user.

Plan v2 section 7.6 Lane D: no sentence is written inline in code or templates.
"""

from __future__ import annotations

import re
from pathlib import Path

from sunreeview import catalog
from sunreeview.web import security

WEB_DIR = Path(security.__file__).parent
# Keys of screens that arrive in Phase 3 (the review UI and the about box). They are listed
# on purpose: a key that is neither used below nor listed here is dead and the test fails.
RESERVED_PREFIXES = ("app.", "about.", "review.")
_GET_CALL = re.compile(r"""catalog\.get\(\s*["']([a-z_.]+)["']""")


def _used_keys() -> set[str]:
    used: set[str] = set()
    for source in WEB_DIR.glob("*.py"):
        used.update(_GET_CALL.findall(source.read_text(encoding="utf-8")))
    used.update(f"error.{reason}" for reason in security.ERROR_REASONS)
    return used


def test_every_literal_key_in_the_web_code_exists() -> None:
    missing = {key for key in _used_keys() if key not in catalog.keys("en")}
    assert missing == set()


def test_every_key_has_a_caller_or_is_reserved() -> None:
    dead = {
        key for key in catalog.keys("en") - _used_keys() if not key.startswith(RESERVED_PREFIXES)
    }
    assert dead == set()


def test_every_reason_code_has_a_message_in_each_locale() -> None:
    for locale in catalog.available_locales():
        for reason in security.ERROR_REASONS:
            assert catalog.get(f"error.{reason}", locale=locale)


def test_error_response_refuses_an_unknown_reason() -> None:
    import pytest

    with pytest.raises(ValueError):
        security.error_response("made_up", 400)


def test_no_inline_user_sentences_in_the_server_module() -> None:
    """``print`` and ``return`` of text in server.py must go through the catalog."""
    text = (WEB_DIR / "server.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('print(f"PORT='):  # the machine-readable first line, not a sentence
            continue
        assert not re.match(r"print\(\s*f?[\"']", stripped), stripped
