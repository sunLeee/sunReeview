"""The Actions validator of the public records repository (profile P, contract 11.5).

This package must import with the standard library only: it is packed into one zipapp that
runs on a runner without sunReeview. ``register`` adds the ``ops`` subcommand to the CLI.
"""

from __future__ import annotations

import argparse

__all__ = ["register"]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ops = subparsers.add_parser("ops", help="operator tools of the records repository")
    ops_sub = ops.add_subparsers(dest="ops_command", required=True)
    init = ops_sub.add_parser(
        "init-records-repo", help="create the skeleton of a public records repository"
    )
    init.add_argument("folder", help="new folder (must be empty or missing)")
    init.add_argument("--records-repo", default="OWNER/records", help="owner/name on GitHub")
    init.add_argument("--title", default="sunReeview course", help="course title")
    init.set_defaults(handler=_run_init)


def _run_init(args: argparse.Namespace) -> int:
    from pathlib import Path

    from sunreeview.validator.init_repo import RepoInitError, init_records_repo

    try:
        written = init_records_repo(
            Path(args.folder), records_repo=args.records_repo, title=args.title
        )
    except RepoInitError as exc:
        print(f"error: {exc}")
        return 1
    for rel in written:
        print(rel)
    return 0
