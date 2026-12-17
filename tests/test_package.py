"""Basic sanity check that the sunreeview package imports."""

import sunreeview


def test_package_exposes_main() -> None:
    assert callable(sunreeview.main)
