"""Git credentials of the relay server (contract 11.4 requirements 4 and 5).

A credentials object hands out environment variables for one git command. The values use the
``GIT_CONFIG_COUNT`` family, so a token never lands in ``.git/config`` or in a remote URL.
``RecordsRepo`` asks for fresh variables before every fetch and push, because an
installation token lives for about one hour.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol


class GitCredentials(Protocol):
    def git_env(self) -> dict[str, str]:
        """Environment variables for the next git command (``GIT_CONFIG_*`` style)."""
        ...


class NoCredentials:
    """Default for ``file://`` remotes and local bare repositories: nothing to add."""

    def git_env(self) -> dict[str, str]:
        return {}


def config_env(pairs: Mapping[str, str]) -> dict[str, str]:
    """Build ``GIT_CONFIG_COUNT``, ``GIT_CONFIG_KEY_n`` and ``GIT_CONFIG_VALUE_n`` variables.

    Example: ``config_env({"http.extraHeader": "Authorization: Basic ..."})``. The variables
    exist only in the environment of the child process.
    """
    env = {"GIT_CONFIG_COUNT": str(len(pairs))}
    for index, (key, value) in enumerate(pairs.items()):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    return env
