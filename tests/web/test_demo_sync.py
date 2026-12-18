"""Scenario check of the demo sync backend: every pull request scenario shows its own state."""

from __future__ import annotations

from sunreeview.web.demo_sync import CONSENT_ITEMS, PR_SCENARIOS, DemoSyncBackend


def test_pull_request_scenarios_reach_their_screen_state() -> None:
    """A signed-in, consenting learner sees each demo PR scenario; approval wait is not a no-op."""
    backend = DemoSyncBackend(approve_after=0, sync_delay=0.0)
    backend.login_start()
    backend.login_poll()
    backend.grant_consent(list(CONSENT_ITEMS))
    assert set(PR_SCENARIOS) == {"pr_open", "pr_pending_approval", "pr_rejected", "pr_merged"}

    status = backend.simulate("pr_pending_approval")
    assert status["pending_approval"] is True
    assert status["pr_pending"] is True
    assert status["pr_number"] == 7
    assert status["rejected"] is False

    status = backend.simulate("pr_rejected")
    assert status["pending_approval"] is False
    assert status["rejected"] is True
    assert status["reject_codes"] == ["E_SCHEMA", "E_APPEND"]

    status = backend.simulate("pr_merged")
    assert status["pr_merged"] is True
    assert status["merged_prs"] == 1

    status = backend.simulate("pr_open")
    assert status["pr_pending"] is True
    assert status["pending_approval"] is False
