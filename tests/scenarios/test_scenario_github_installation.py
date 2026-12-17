"""Scenario G2: installation tokens for git, cached and refreshed, with no token in a URL.

The JWT is signed by the real ``openssl`` command and checked by the fake GitHub with the
public key. The clock is passed in, so expiry needs no sleeping.
"""

from __future__ import annotations

import base64
import os
import subprocess
import time

import pytest
from _fake_github import start_fake_github

from sunreeview.relay.github_auth import (
    GitHubConfigError,
    GitHubRateLimited,
    GitHubServerError,
    InstallationCredentials,
)


class Clock:
    def __init__(self) -> None:
        self.t = time.time()

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def fake():
    base, state, stop = start_fake_github()
    try:
        yield base, state
    finally:
        stop()


def _creds(base, state, clock, **kw) -> InstallationCredentials:
    return InstallationCredentials(
        installation_id=state.installation_id,
        private_key_path=state.private_key_path,
        now=clock,
        api_base=base,
        **kw,
    )


def test_token_is_cached_refreshed_before_expiry_and_kept_out_of_urls(fake, tmp_path):
    base, state = fake
    clock = Clock()
    creds = _creds(base, state, clock, app_id=state.app_id)

    env = creds.git_env()
    assert state.count("installation_token") == 1
    claims = state.jwts_seen[0]
    assert claims["iss"] == str(state.app_id)
    assert claims["exp"] - claims["iat"] == 600

    token = state.installation_tokens[0]
    assert len(token) > 100  # no length or format is assumed
    header = env["GIT_CONFIG_VALUE_0"]
    assert env["GIT_CONFIG_KEY_0"] == "http.extraHeader"
    assert header.startswith("Authorization: Basic ")
    decoded = base64.b64decode(header.removeprefix("Authorization: Basic ")).decode()
    assert decoded == f"x-access-token:{token}"
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("credential.helper", "")
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert all(token not in v for k, v in env.items() if k != "GIT_CONFIG_VALUE_0")

    # Git accepts this environment and writes the token nowhere on disk.
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True)
    work = tmp_path / "work"
    subprocess.run(
        ["git", "clone", "-q", f"file://{bare}", str(work)], check=True, capture_output=True
    )
    run = subprocess.run(
        ["git", "-C", str(work), "ls-remote", "origin"],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0
    assert token not in (work / ".git" / "config").read_text()

    # Still fresh: no new request. Inside the 5 minute margin: a new token.
    clock.t += 3000
    assert creds.git_env() == env
    assert state.count("installation_token") == 1
    clock.t += 400
    fresh = creds.git_env()
    assert state.count("installation_token") == 2
    assert fresh["GIT_CONFIG_VALUE_0"] != header

    # The client id works as issuer too, and the issuer rule lives in one place.
    other = _creds(base, state, clock, client_id=state.client_id)
    other.git_env()
    assert state.jwts_seen[-1]["iss"] == state.client_id


def test_failures_while_minting_keep_a_valid_token_and_are_told_apart(fake, tmp_path):
    base, state = fake
    clock = Clock()
    creds = _creds(base, state, clock, app_id=state.app_id)
    first = creds.git_env()

    # Inside the margin but not expired: a 500 does not stop pushes, the old token is used.
    clock.t += 3400
    state.fail["installation_token"] = "500"
    assert creds.git_env() == first

    # Expired for real: now the errors surface, as different exception types.
    clock.t += 400
    with pytest.raises(GitHubServerError):
        creds.git_env()
    state.fail["installation_token"] = "429"
    with pytest.raises(GitHubRateLimited) as limited:
        creds.git_env()
    assert limited.value.retry_after == state.retry_after_s
    state.fail.clear()
    assert creds.git_env() != first

    # A wrong installation id and an unusable key are config errors with no secret in them.
    wrong = InstallationCredentials(
        installation_id=1,
        private_key_path=state.private_key_path,
        app_id=state.app_id,
        api_base=base,
        now=clock,
    )
    with pytest.raises(GitHubConfigError):
        wrong.git_env()
    junk = tmp_path / "junk.pem"
    junk.write_text("not a key\n")
    bad_key = InstallationCredentials(
        installation_id=state.installation_id,
        private_key_path=junk,
        app_id=state.app_id,
        api_base=base,
        now=clock,
    )
    with pytest.raises(GitHubConfigError) as err:
        bad_key.git_env()
    assert "not a key" not in str(err.value)
