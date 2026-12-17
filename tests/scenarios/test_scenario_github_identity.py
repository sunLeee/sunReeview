"""Scenarios G1 and G3: learner identity against a fake GitHub, and how outages show up.

The fake GitHub is a real HTTP server on 127.0.0.1; the authenticator uses its real urllib
transport. The device flow is walked through once so that the token comes from the fake the
way a learner's app would get it.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

import pytest
from _fake_github import DEVICE_GRANT, start_fake_github

from sunreeview.relay.github_auth import (
    AuthError,
    GitHubAuthenticator,
    GitHubRateLimited,
    GitHubServerError,
    GitHubUnavailable,
)


@pytest.fixture
def fake():
    base, state, stop = start_fake_github(with_keys=False)
    state.add_user(31337, "ada")
    try:
        yield base, state
    finally:
        stop()


def _post_form(url: str, **fields: str) -> dict:
    data = urllib.parse.urlencode(fields).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data, method="POST")) as resp:
        return json.loads(resp.read())


def _authenticator(base, state) -> GitHubAuthenticator:
    return GitHubAuthenticator(state.client_id, state.client_secret_file, api_base=base)


def test_device_flow_token_is_accepted_and_foreign_or_dead_tokens_are_not(fake):
    base, state = fake
    start = _post_form(f"{base}/login/device/code", client_id=state.client_id)
    poll = {"client_id": state.client_id, "grant_type": DEVICE_GRANT}
    poll["device_code"] = start["device_code"]
    assert (
        _post_form(f"{base}/login/oauth/access_token", **poll)["error"] == "authorization_pending"
    )
    state.approve_device(start["user_code"], 31337)
    pair = _post_form(f"{base}/login/oauth/access_token", **poll)

    auth = _authenticator(base, state)
    assert auth.authenticate(pair["access_token"]) == 31337

    # A token of another app: GET /user alone would accept it, the app check must not.
    foreign = state.issue_user_token(31337, app_client_id="Iv1.someotherapp", prefix="gho_")
    with pytest.raises(AuthError):
        auth.authenticate(foreign)
    assert state.count("token_check") >= 2

    # Refresh rotates the pair; the old access token still passes until it expires.
    refreshed = _post_form(
        f"{base}/login/oauth/access_token",
        client_id=state.client_id,
        grant_type="refresh_token",
        refresh_token=pair["refresh_token"],
    )
    assert auth.authenticate(refreshed["access_token"]) == 31337
    again = _post_form(
        f"{base}/login/oauth/access_token",
        client_id=state.client_id,
        grant_type="refresh_token",
        refresh_token=pair["refresh_token"],
    )
    assert again["error"] == "bad_refresh_token"

    # Expired, unknown and malformed tokens are all AuthError, and the message holds no token.
    state.expire_token(pair["access_token"])
    for bad in (pair["access_token"], "ghu_unknown", "", "has space"):
        with pytest.raises(AuthError) as err:
            auth.authenticate(bad)
        assert bad == "" or bad not in str(err.value)


def test_wrong_client_secret_is_a_relay_config_problem_not_a_learner_problem(fake):
    base, state = fake
    token = state.issue_user_token(31337)
    state.client_secret_file.write_text("not-the-secret\n", encoding="utf-8")
    with pytest.raises(GitHubUnavailable) as err:
        _authenticator(base, state).authenticate(token)
    assert not isinstance(err.value, AuthError)
    assert "not-the-secret" not in str(err.value) and token not in str(err.value)


def test_rate_limit_and_server_errors_are_told_apart_from_bad_tokens(fake):
    base, state = fake
    token = state.issue_user_token(31337)
    auth = _authenticator(base, state)

    state.fail["token_check"] = "429"
    with pytest.raises(GitHubRateLimited) as limited:
        auth.authenticate(token)
    assert limited.value.retry_after == state.retry_after_s
    assert limited.value.status == 429

    state.fail["token_check"] = "500"
    with pytest.raises(GitHubServerError) as broken:
        auth.authenticate(token)
    assert not isinstance(broken.value, GitHubRateLimited)
    assert broken.value.status == 500

    state.fail["token_check"] = "403rl"
    with pytest.raises(GitHubRateLimited):
        auth.authenticate(token)

    # Both are "unavailable" (E_BUSY), never AuthError (E_AUTH). After the switch is cleared
    # the same token works again.
    state.fail.clear()
    assert auth.authenticate(token) == 31337

    # An unreachable GitHub is also a server error, not a verdict on the token.
    dead = GitHubAuthenticator(
        state.client_id, state.client_secret_file, api_base="http://127.0.0.1:1"
    )
    with pytest.raises(GitHubServerError):
        dead.authenticate(token)
