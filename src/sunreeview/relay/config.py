"""Settings of the relay server: a TOML file and ``SUNREEVIEW_RELAY_*`` environment variables.

The environment wins over the file. Secrets are never values here: the client secret and the
App private key are paths to files that only the operator can read.

File example (all keys are the lower case names without the prefix)::

    repo_url = "https://github.com/operator/records.git"
    clone_dir = "/srv/relay/clone"
    port = 8080
    github_client_id = "Iv1.xxxxxxxx"
    github_client_secret_file = "/srv/relay/client-secret"
    github_app_id = "12345"
    github_installation_id = "67890"
    github_private_key_path = "/srv/relay/app-key.pem"
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ENV_PREFIX = "SUNREEVIEW_RELAY_"


class ConfigError(ValueError):
    """The settings are incomplete or wrong. The message never holds a secret."""


@dataclass(frozen=True, slots=True)
class RelayConfig:
    repo_url: str
    clone_dir: Path
    data_dir: Path | None = None
    host: str = "127.0.0.1"
    port: int = 8080
    flush_interval_s: float = 60.0
    min_interval_s: float = 1.0
    source_url: str = "https://github.com/OWNER/sunReeview"
    commit: str = "unknown"
    github_client_id: str | None = None
    github_client_secret_file: Path | None = None
    github_app_id: str | None = None
    github_installation_id: str | None = None
    github_private_key_path: Path | None = None
    github_api_base: str = "https://api.github.com"


_FIELDS = {
    "repo_url": str,
    "clone_dir": Path,
    "data_dir": Path,
    "host": str,
    "port": int,
    "flush_interval_s": float,
    "min_interval_s": float,
    "source_url": str,
    "commit": str,
    "github_client_id": str,
    "github_client_secret_file": Path,
    "github_app_id": str,
    "github_installation_id": str,
    "github_private_key_path": Path,
    "github_api_base": str,
}


def load_config(
    path: Path | None = None, env: Mapping[str, str] | None = None, **overrides: object
) -> RelayConfig:
    """Read the file, then the environment, then ``overrides`` (values of ``None`` are skipped)."""
    values: dict[str, object] = {}
    if path is not None:
        try:
            values.update(tomllib.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"cannot read the config file: {exc}") from None
    source = os.environ if env is None else env
    for name in _FIELDS:
        raw = source.get(ENV_PREFIX + name.upper())
        if raw is not None:
            values[name] = raw
    values.update({k: v for k, v in overrides.items() if v is not None})
    unknown = set(values) - set(_FIELDS)
    if unknown:
        raise ConfigError(f"unknown setting {sorted(unknown)[0]!r}")
    converted: dict[str, object] = {}
    for name, value in values.items():
        try:
            converted[name] = _FIELDS[name](value)
        except (TypeError, ValueError):
            raise ConfigError(f"setting {name!r} has a wrong type") from None
    if "repo_url" not in converted or "clone_dir" not in converted:
        raise ConfigError("repo_url and clone_dir are required")
    return RelayConfig(**converted)  # type: ignore[arg-type]  # _FIELDS converted each value
