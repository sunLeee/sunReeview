"""Command line of sunReeview. Subcommands: ``verify`` (contract 8.4) and ``serve``.

With no arguments, or with only ``serve`` options, ``serve`` runs: the app opens on the local
data folder (the double-click start).

    sunreeview verify [--level L0|L1|L2|L3] [--cache CACHE.sqlite] [--repair] RECORDS
    sunreeview serve [--port N] [--data-dir DIR] ...
    sunreeview --version

``sr`` is a short alias of ``sunreeview`` (same entry point).

``RECORDS`` is the records folder (the one that holds ``events/<device id>/``). The levels
are cumulative: ``--level L2`` runs L0, L1 and L2. The exit code is 0 when nothing is wrong
and 1 when a level found a violation. L3 only warns. Usage errors exit with 2.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from sunreeview import __version__, relay, validator, web
from sunreeview import verify as verify_mod
from sunreeview.app import shell

EXIT_OK = 0
EXIT_VIOLATION = 1
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sunreeview",
        description="sunReeview command line. With no command it opens the app (same as serve).",
        epilog="Development options of serve: sunreeview serve --help (advanced options).",
    )
    parser.add_argument("--version", action="version", version=f"sunreeview {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{serve,ops,verify,relay}")
    # Help lists the commands in this order: everyday ones first.
    web.register(sub)  # adds the ``serve`` subcommand (handler stored in args.handler)
    sub.choices["serve"].set_defaults(handler=shell.run_serve)  # real collection, window
    validator.register(sub)  # adds ``ops init-records-repo`` (profile P operator tool)
    v = sub.add_parser("verify", help="check a records folder (contract 8.4)")
    v.add_argument(
        "--level",
        type=verify_mod.parse_level,
        default="L1",
        metavar="{L0,L1,L2,L3}",
        help="highest level to run; the lower levels run too (default: L1)",
    )
    v.add_argument(
        "--cache",
        type=Path,
        default=None,
        help="cache file that L2 compares with a full rebuild",
    )
    v.add_argument(
        "--repair",
        action="store_true",
        help="L2: throw a wrong cache file away and rebuild it",
    )
    v.add_argument("records", type=Path, help="records folder (holds events/<device id>/)")
    relay.register(sub)  # adds the ``relay`` subcommand (server-based transport, optional)
    return parser


def normalize(argv: Sequence[str]) -> list[str]:
    """Insert the implicit ``serve`` for a bare start or a leading option.

    ``-h``, ``--help`` and ``--version`` stay as they are.
    """
    args = list(argv)
    if not args or (args[0].startswith("-") and args[0] not in {"-h", "--help", "--version"}):
        return ["serve", *args]
    return args


def _cmd_verify(args: argparse.Namespace) -> int:
    report = verify_mod.verify(args.records, args.level, cache_path=args.cache, repair=args.repair)
    for finding in report.findings:
        print(finding.format())
    errors, warnings = len(report.errors), len(report.warnings)
    verdict = "OK" if report.ok else "FAILED"
    print(f"verify {report.level}: {verdict} ({errors} error(s), {warnings} warning(s))")
    return report.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line. Returns the process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(normalize(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:  # argparse exits with 2 on a usage error and 0 on --help
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE
    handler = getattr(args, "handler", None)
    if handler is not None:
        return int(handler(args))
    if args.command == "verify":
        return _cmd_verify(args)
    parser.print_usage(sys.stderr)  # pragma: no cover - argparse requires a command
    return EXIT_USAGE  # pragma: no cover
