"""``python -m sunreeview.web [serve] [options]``: start the local server."""

from __future__ import annotations

import sys

from sunreeview.web.launcher import main

if __name__ == "__main__":
    sys.exit(main())
