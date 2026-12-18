"""One start path for the local server: ``sunreeview serve --port 0 --print-port``.

The frozen app (``packaging/entry.py``), ``python -m sunreeview.web`` and the exit-check
script all start the server here, through the same ``serve`` subcommand that
``sunreeview.web.register`` adds to the command line. ``sunreeview.cli`` registers the same
subcommand once it calls ``web.register``; until then this module is the only caller of it.

With no arguments (a double click on the frozen app) the command is ``serve``. Arguments that
start with ``-`` (except ``-h``, ``--help`` and ``--version``) are options of ``serve``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from sunreeview import __version__
from sunreeview.app.applog import ensure_std_streams
from sunreeview.app.shell import run_serve
from sunreeview.trust import use_system_trust
from sunreeview.web import register

EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sunreeview", description="sunReeview")
    parser.add_argument("--version", action="version", version=f"sunreeview {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    register(sub)
    sub.choices["serve"].set_defaults(handler=run_serve)  # real collection, window
    return parser


def normalize(argv: Sequence[str]) -> list[str]:
    """Insert the implicit ``serve`` command for a bare start or a leading option."""
    args = list(argv)
    if not args or (args[0].startswith("-") and args[0] not in {"-h", "--help", "--version"}):
        return ["serve", *args]
    return args


def main(argv: Sequence[str] | None = None) -> int:
    """Run ``sunreeview <argv>``. Returns the process exit code."""
    ensure_std_streams()  # a windowed app has no stdout; uvicorn would crash on it
    use_system_trust()
    parser = build_parser()
    try:
        args = parser.parse_args(normalize(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:  # argparse exits with 2 on a usage error and 0 on --help
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE
    return int(args.handler(args))
