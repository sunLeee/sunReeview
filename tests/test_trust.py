"""The OS certificate store switch works and can be repeated."""

from sunreeview.trust import use_system_trust


def test_use_system_trust_is_repeatable() -> None:
    """Two calls both succeed (the second changes nothing)."""
    assert use_system_trust() is True
    assert use_system_trust() is True
