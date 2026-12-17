"""Entry script of the frozen app (PyInstaller analyses this file).

It runs ``sunreeview serve`` through ``sunreeview.web.launcher``, the same path as
``python -m sunreeview.web``. With ``NO_WINDOW=1`` no window is opened and the first output
line is ``PORT=<number>`` (plan v2 section 7.6, Lane D).
"""

from __future__ import annotations

import sys

from sunreeview.web.launcher import main

if __name__ == "__main__":
    sys.exit(main())
