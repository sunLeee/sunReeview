"""Tests for the string catalog (src/sunreeview/catalog.py)."""

from __future__ import annotations

import pytest

from sunreeview import catalog


@pytest.fixture(autouse=True)
def _clean_locale_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(catalog.LOCALE_ENV_VAR, raising=False)


def test_missing_key_is_a_clear_error() -> None:
    with pytest.raises(catalog.MissingKeyError) as info:
        catalog.get("no.such.key")
    message = str(info.value)
    assert "'no.such.key'" in message
    assert "en" in message
    assert isinstance(info.value, KeyError)


def test_problems_detects_inconsistency() -> None:
    bad = {
        "en": {"a": "{x}", "b": "plain"},
        "ko": {"a": "{y}", "c": "only ko", "d": "{"},
    }
    found = catalog.problems(bad)
    assert any("ko:a" in p and "placeholders differ" in p for p in found)
    assert any("ko:c" in p and "missing in en" in p for p in found)
    assert any("ko:d" in p and "bad template" in p for p in found)
