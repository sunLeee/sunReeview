import sys


def main() -> None:
    """Console entry point: run the command line and exit with its status code."""
    from sunreeview.cli import main as cli_main

    sys.exit(cli_main())
