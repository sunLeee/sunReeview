"""Relay server of profile R (contract 11.4). ``sunreeview relay`` starts it.

``register(subparsers)`` adds the ``relay`` subcommand the same way ``web.register`` adds
``serve``. The heavy imports happen only when the command runs.
"""

from __future__ import annotations

import argparse

__all__ = ["register"]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    from sunreeview.relay.cli import add_arguments, run_from_args

    parser = subparsers.add_parser(
        "relay", help="run the relay server of the records repository (operator only)"
    )
    add_arguments(parser)
    parser.set_defaults(handler=run_from_args)
