"""Scenario: the operator asks for a validation run now, against the fake GitHub.

Two stories (plan 4.6, 2026-12-17 spike: the schedule ran every 39 minutes, a dispatch took
22 seconds):

* with a token, the button call gives 202, the fake sees one dispatch, the run shows
  completed/success and a second click inside 60 seconds is refused with 429,
* without a token the answer is ``ops_dispatch_unavailable`` and nothing reaches GitHub.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _fake_github import FakeGitHubState, start_fake_github  # noqa: E402

from sunreeview.app.ops_dispatch import WorkflowDispatcher  # noqa: E402
from sunreeview.stats.teacher import OpsReader  # noqa: E402
from sunreeview.web.app import create_app  # noqa: E402
from sunreeview.web.demo_ops import build_demo_records  # noqa: E402

PORT = 49154
ORIGIN = f"http://127.0.0.1:{PORT}"
OPERATOR_ID = 100
REPO = "course-ops/records"
WORKFLOW = ".github/workflows/validate-records.yml"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def fake() -> Iterator[tuple[str, FakeGitHubState]]:
    base, state, stop = start_fake_github(with_keys=False)
    state.add_user(OPERATOR_ID, "course-ops")
    state.create_repo(OPERATOR_ID, "records", {WORKFLOW: "on: workflow_dispatch\n"})
    yield base, state
    stop()


def open_client(tmp_path: Path, dispatcher: WorkflowDispatcher) -> TestClient:
    from datetime import date

    records = build_demo_records(tmp_path / "records", date(2026, 12, 17))
    app = create_app(port=PORT, ops=OpsReader(records), ops_dispatch=dispatcher)
    client = TestClient(app, base_url=ORIGIN)
    launch = app.state.policy.tokens.launch_value
    assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303
    return client


def test_d1_token_runs_the_workflow_and_a_second_click_waits(
    tmp_path: Path, fake: tuple[str, FakeGitHubState], caplog: pytest.LogCaptureFixture
) -> None:
    """A click dispatches once, the run completes, a burst gets 429 with the seconds left."""
    base, state = fake
    token = state.issue_user_token(OPERATOR_ID, prefix="ghp_", scopes="repo,workflow")
    clock = Clock()
    dispatcher = WorkflowDispatcher(
        lambda: REPO, token=token, api_base=base, logger=logging.getLogger("t"), monotonic=clock
    )
    with open_client(tmp_path, dispatcher) as api, caplog.at_level(logging.DEBUG):
        info = api.get("/api/ops/dispatch").json()
        assert info["available"] is True and info["cooldown_seconds"] == 0
        assert state.requests == []
        # Origin is required on POST
        assert api.post("/api/ops/dispatch").status_code == 403
        assert state.count("dispatch") == 0

        first = api.post("/api/ops/dispatch", headers={"Origin": ORIGIN})
        assert first.status_code == 202 and first.json() == {"accepted": True}
        assert state.count("dispatch") == 1
        assert state.repo(REPO).runs[0]["head_branch"] == "main"

        shown = [api.get("/api/ops/dispatch/run").json() for _ in range(6)]
        assert shown[0]["fresh"] is True and shown[0]["run"]["status"] == "in_progress"
        assert shown[-1]["run"]["status"] == "completed"
        assert shown[-1]["run"]["conclusion"] == "success" and shown[-1]["fresh"] is True

        clock.now += 30
        burst = api.post("/api/ops/dispatch", headers={"Origin": ORIGIN})
        assert burst.status_code == 429
        assert burst.json()["error"] == "ops_dispatch_cooldown"
        assert burst.json()["detail"]["retry_after"] == 30
        assert burst.headers["Retry-After"] == "30"
        assert state.count("dispatch") == 1
        assert api.get("/api/ops/dispatch").json()["cooldown_seconds"] == 30

        clock.now += 31
        assert api.post("/api/ops/dispatch", headers={"Origin": ORIGIN}).status_code == 202
        assert state.count("dispatch") == 2
        everything = first.text + burst.text + caplog.text
        assert token not in everything


def test_d2_without_a_token_nothing_reaches_github(
    tmp_path: Path, fake: tuple[str, FakeGitHubState]
) -> None:
    """No token: the screen is told why, the POST says unavailable, GitHub sees 0 requests."""
    base, state = fake
    dispatcher = WorkflowDispatcher(lambda: REPO, token=None, api_base=base)
    with open_client(tmp_path, dispatcher) as api:
        info = api.get("/api/ops/dispatch").json()
        assert info["available"] is False and info["reason"] == "no_token"
        assert "SUNREEVIEW_GITHUB_TOKEN" in info["message"]
        posted = api.post("/api/ops/dispatch", headers={"Origin": ORIGIN})
        assert posted.status_code == 409
        assert posted.json()["error"] == "ops_dispatch_unavailable"
        assert posted.json()["detail"]["reason"] == "no_token"
        run = api.get("/api/ops/dispatch/run")
        assert run.status_code == 409 and run.json()["error"] == "ops_dispatch_unavailable"
    assert state.requests == []
