"""``sunreeview relay``: build the relay from the settings and run it with uvicorn."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from sunreeview.relay.config import ConfigError, RelayConfig, load_config
from sunreeview.relay.credentials import GitCredentials, NoCredentials


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, default=None, help="TOML settings file")
    parser.add_argument("--repo-url", default=None, help="records repository URL or local path")
    parser.add_argument("--clone-dir", type=Path, default=None, help="folder of the server clone")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)


def build(config: RelayConfig):  # noqa: ANN201 - returns a Starlette app
    """Wire the git clone, the credentials and the authenticator from ``config``."""
    from sunreeview.relay.app import create_app
    from sunreeview.relay.repo import RecordsClone

    credentials: GitCredentials = NoCredentials()
    needs_app = config.github_installation_id and config.github_private_key_path
    if not config.github_client_id or config.github_client_secret_file is None:
        raise ConfigError("github_client_id and github_client_secret_file are required")
    # github_auth.py belongs to another lane; it is imported only here.
    from sunreeview.relay import github_auth

    if needs_app:
        credentials = github_auth.InstallationCredentials(
            app_id=config.github_app_id,
            client_id=config.github_client_id,
            installation_id=config.github_installation_id,
            private_key_path=config.github_private_key_path,
            api_base=config.github_api_base,
        )
    authenticator = github_auth.GitHubAuthenticator(
        config.github_client_id, config.github_client_secret_file, api_base=config.github_api_base
    )
    repo = RecordsClone(config.repo_url, config.clone_dir, credentials=credentials)
    repo.ensure_clone()
    return create_app(
        repo,
        authenticator,
        data_dir=config.data_dir,
        min_interval_s=config.min_interval_s,
        flush_interval_s=config.flush_interval_s,
        source_url=config.source_url,
        commit=config.commit,
    )


def run_from_args(args: argparse.Namespace) -> int:
    import uvicorn

    try:
        config = load_config(
            args.config,
            repo_url=args.repo_url,
            clone_dir=args.clone_dir,
            host=args.host,
            port=args.port,
        )
        app = build(config)
    except ConfigError as exc:
        print(f"relay: {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # No access log: it would hold client addresses (contract 11.4 requirement 6).
    uvicorn.run(app, host=config.host, port=config.port, access_log=False, log_level="info")
    return 0
