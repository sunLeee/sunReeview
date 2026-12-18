import sys

__version__ = "0.1.0"
"""Release version. It is the same value as ``version`` in pyproject.toml (a test pins them).

It is a constant, not a read of the installed metadata, so a frozen bundle (which has no
metadata) prints the same value.
"""


def main() -> None:
    """Console entry point: run the command line and exit with its status code."""
    from sunreeview.cli import main as cli_main

    sys.exit(cli_main())
