"""The ``sunreeview serve`` command line (review finding spec-1)."""

from __future__ import annotations

import pytest

from sunreeview.web import launcher, server


def test_serve_runs_the_server_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    monkeypatch.setattr(
        server, "serve", lambda **kw: seen.append(kw) or 0
    )  # no real server in this test
    assert launcher.main(["serve", "--port", "0", "--print-port"]) == 0
    assert seen[0]["port"] == 0 and seen[0]["print_port"] is True
