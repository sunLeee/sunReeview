"""Every error reason of the web layer has a catalog message in each locale."""

from __future__ import annotations

from sunreeview import catalog
from sunreeview.web import security


def test_every_reason_code_has_a_message_in_each_locale() -> None:
    for locale in catalog.available_locales():
        for reason in security.ERROR_REASONS:
            assert catalog.get(f"error.{reason}", locale=locale)


def test_error_response_refuses_an_unknown_reason() -> None:
    import pytest

    with pytest.raises(ValueError):
        security.error_response("made_up", 400)
