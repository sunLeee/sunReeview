"""The native window title follows the page title (pywebview does not do it itself)."""

from __future__ import annotations

import threading

from sunreeview.app.shell import TITLE_MAX_CHARS, WINDOW_TITLE, follow_page_title


class _Window:
    """A window and a reader whose page title changes on each read; the last read ends the loop."""

    def __init__(self, titles: list[object], done: threading.Event) -> None:
        self._titles = list(titles)
        self._done = done
        self.set_to: list[str] = []

    def read(self) -> object:
        title = self._titles.pop(0)
        if not self._titles:
            self._done.set()
        if isinstance(title, Exception):
            raise title
        return title

    def set_title(self, title: str) -> None:
        self.set_to.append(title)


def test_title_follows_the_page_and_survives_bad_reads() -> None:
    """Changed titles are set once; failed or odd reads are skipped; long names are cut."""
    done = threading.Event()
    long_name = "x" * 500
    window = _Window(
        [
            "덱 - sunReeview",
            "덱 - sunReeview",  # unchanged: no second call
            RuntimeError("page is loading"),  # skipped, the next round tries again
            None,  # not text: skipped
            "  통계 \n - sunReeview ",  # whitespace is collapsed
            "",  # empty falls back to the app name
            long_name,
        ],
        done,
    )
    follow_page_title(window, done, window.read, interval=0)  # type: ignore[arg-type]  # fake window has only the used methods
    assert window.set_to == [
        "덱 - sunReeview",
        "통계 - sunReeview",
        WINDOW_TITLE,
        "x" * TITLE_MAX_CHARS,
    ]
