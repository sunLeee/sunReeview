"""Tests for the string catalog (src/sunreeview/catalog.py)."""

from __future__ import annotations

import pytest

from sunreeview import catalog


@pytest.fixture(autouse=True)
def _clean_locale_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(catalog.LOCALE_ENV_VAR, raising=False)


def test_default_locale_is_english() -> None:
    # Plan v2 section 1.13: English is complete, Korean is limited to error messages.
    assert catalog.default_locale() == "en"
    assert catalog.get("review.show_answer") == "Show answer"


def test_korean_on_request() -> None:
    assert catalog.get("review.show_answer", locale="ko") == "답 보기"


def test_english_on_request() -> None:
    assert catalog.get("review.show_answer", locale="en") == "Show answer"


def test_locale_variants_are_normalized() -> None:
    assert catalog.get("review.good", locale="en_US.UTF-8") == "Good"
    assert catalog.get("review.good", locale="KO-kr") == "알맞음"


def test_format_substitution() -> None:
    assert "3" in catalog.get("review.cards_due", count=3)
    assert catalog.get("review.cards_due", locale="en", count=3) == "3 cards due"


def test_extra_format_arguments_are_ignored() -> None:
    assert catalog.get("review.good", locale="en", unused=1) == "Good"


def test_missing_key_is_a_clear_error() -> None:
    with pytest.raises(catalog.MissingKeyError) as info:
        catalog.get("no.such.key")
    message = str(info.value)
    assert "'no.such.key'" in message
    assert "en" in message
    assert isinstance(info.value, KeyError)


def test_missing_placeholder_is_a_clear_error() -> None:
    with pytest.raises(catalog.FormatError) as info:
        catalog.get("review.cards_due", locale="en")
    assert "count" in str(info.value)
    assert isinstance(info.value, ValueError)


def test_unknown_locale_uses_default_chain() -> None:
    assert catalog.get("review.good", locale="xx") == catalog.get("review.good")


def test_falls_back_to_english_when_korean_lacks_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(catalog.LOCALE_ENV_VAR, "ko")
    table = {"en": dict(catalog._MESSAGES["en"]), "ko": dict(catalog._MESSAGES["ko"])}
    del table["ko"]["review.good"]
    monkeypatch.setattr(catalog, "_MESSAGES", table)
    assert catalog.get("review.good") == "Good"


def test_env_var_overrides_default_locale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(catalog.LOCALE_ENV_VAR, "ko")
    assert catalog.get("review.good") == "알맞음"
    monkeypatch.setenv(catalog.LOCALE_ENV_VAR, "zz")
    assert catalog.default_locale() == "en"


def test_literal_braces_survive() -> None:
    assert catalog.placeholders("a {x} {{y}} {z.w}") == {"x", "z"}


def test_shipped_tables_are_consistent() -> None:
    assert catalog.problems() == []
    assert catalog.keys("en") == catalog.keys("ko")


def test_problems_detects_inconsistency() -> None:
    bad = {
        "en": {"a": "{x}", "b": "plain"},
        "ko": {"a": "{y}", "c": "only ko", "d": "{"},
    }
    found = catalog.problems(bad)
    assert any("ko:a" in p and "placeholders differ" in p for p in found)
    assert any("ko:c" in p and "missing in en" in p for p in found)
    assert any("ko:d" in p and "bad template" in p for p in found)
