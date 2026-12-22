"""Log file and safe standard streams for the windowed app.

A double-clicked app has no console. On Windows ``sys.stdout`` and ``sys.stderr`` are ``None``
then (uvicorn calls ``sys.stderr.isatty()`` at start and would crash), and on macOS the output
goes nowhere anybody reads. ``ensure_std_streams`` gives the process working streams, and
``setup_file_log`` writes the ``sunreeview`` loggers and the stream text to
``<data folder>/logs/app.log`` (rotated, owner only).
"""

from __future__ import annotations

import io
import logging
import sys
import threading
from io import TextIOWrapper
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import cast

LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "app.log"
MAX_LOG_BYTES = 512 * 1024
LOG_BACKUPS = 2
STREAM_LOGGER = "sunreeview.stdio"
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class _LfRotatingFileHandler(RotatingFileHandler):
    """Rotating log file that always ends lines with LF (Windows would write CR LF)."""

    def _open(self) -> TextIOWrapper:
        # open() with a variable mode is typed IO[Any]; the mode here is always text
        return cast(
            TextIOWrapper, open(self.baseFilename, self.mode, encoding=self.encoding, newline="\n")
        )


class LogStream(io.TextIOBase):
    """A text stream that turns every written line into one log record.

    A write made while a record is being logged is dropped: a log handler that prints its own
    failure to ``sys.stderr`` (this stream) would otherwise log again without end.
    """

    def __init__(self, logger: logging.Logger, level: int) -> None:
        self._logger = logger
        self._level = level
        self._pending = ""
        self._busy = threading.local()

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False

    def _log(self, line: str) -> None:
        if getattr(self._busy, "active", False):
            return
        self._busy.active = True
        try:
            self._logger.log(self._level, "%s", line.rstrip())
        finally:
            self._busy.active = False

    def write(self, text: str) -> int:
        self._pending += text
        *lines, self._pending = self._pending.split("\n")
        for line in lines:
            if line.strip():
                self._log(line)
        return len(text)

    def flush(self) -> None:
        if self._pending.strip():
            self._log(self._pending)
        self._pending = ""


def ensure_std_streams() -> None:
    """Replace a missing ``sys.stdout`` or ``sys.stderr`` with a stream that logs its text."""
    if sys.stdout is None or sys.stderr is None:
        # Until setup_file_log adds the file handler a warning would reach logging.lastResort,
        # which writes to sys.stderr, that is to the stream below: a loop. A handler on the
        # parent stops it. With real streams the notice may still reach the console.
        logging.getLogger("sunreeview").addHandler(logging.NullHandler())
    logger = logging.getLogger(STREAM_LOGGER)
    if sys.stdout is None:
        sys.stdout = LogStream(logger, logging.INFO)  # type: ignore[unreachable]  # None without a console
    if sys.stderr is None:
        sys.stderr = LogStream(logger, logging.WARNING)  # type: ignore[unreachable]  # None without a console


def log_path(data_dir: Path) -> Path:
    return data_dir / LOG_DIR_NAME / LOG_FILE_NAME


def setup_file_log(data_dir: Path) -> Path | None:
    """Log to ``logs/app.log`` in the data folder. Returns the path, or None if it fails.

    Only the ``sunreeview`` loggers are routed there. The call is safe to repeat: the handler
    is added once per file. A log that cannot be written never stops the app.
    """
    path = log_path(data_dir)
    root = logging.getLogger("sunreeview")
    root.addHandler(logging.NullHandler())  # nobody sees the "no handler" notice
    for handler in root.handlers:
        if getattr(handler, "baseFilename", None) == str(path):
            return path
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        handler = _LfRotatingFileHandler(
            path, maxBytes=MAX_LOG_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
        )
    except OSError:
        return None
    handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(handler)
    if root.level == logging.NOTSET:
        root.setLevel(logging.INFO)
    return path
