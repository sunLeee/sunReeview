"""Write the synthetic demo records folder of the operator dashboard.

Usage::

    uv run python scripts/make_demo_records.py OUT_DIR [--today YYYY-MM-DD]

The output is a pure function of ``--today`` (default: today's date). Then run
``sunreeview serve --ops --records OUT_DIR``, or ``sunreeview serve --demo-ops`` to skip this
step. ``OUT_DIR`` must be missing or empty.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from sunreeview.web.demo_ops import build_demo_records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    if args.out.exists() and any(args.out.iterdir()):
        print("error: the output folder is not empty", file=sys.stderr)
        return 2
    build_demo_records(args.out, args.today or date.today())
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
