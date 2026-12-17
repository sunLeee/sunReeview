"""Local web server of sunReeview: security skeleton (Phase 1 Lane D).

``python -m sunreeview.web`` starts it. ``register(subparsers)`` adds the ``serve``
subcommand to the command line; ``sunreeview.cli`` calls it once it is wired in.
"""

from __future__ import annotations

import argparse

__all__ = ["register"]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Add the ``serve`` subcommand. The handler is stored in ``args.handler``."""
    from sunreeview.web.server import add_serve_arguments, run_from_args

    parser = subparsers.add_parser(
        "serve", help="start the local server (127.0.0.1 only, random port by default)"
    )
    add_serve_arguments(parser)
    parser.set_defaults(handler=run_from_args)
