"""Entry script of the frozen app (PyInstaller analyses this file).

A double click (no arguments) runs ``sunreeview serve`` through ``sunreeview.web.launcher``:
the app shell opens the data folder with the local backend and shows the window. With
``NO_WINDOW=1`` no window is opened and the first output line is ``PORT=<number>``.
"""

from __future__ import annotations

import sys

from sunreeview.web.launcher import main

if __name__ == "__main__":
    sys.exit(main())
