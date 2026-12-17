"""The ``sunreeview serve`` command line (review finding spec-1)."""

from __future__ import annotations

import pytest

from sunreeview import cli
from sunreeview.web import launcher, server


def test_serve_help_exits_zero(capsys: pytest.CaptureFixture) -> None:
    assert launcher.main(["serve", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--port" in out and "--print-port" in out
    assert "--host" not in out


def test_top_level_help_lists_serve(capsys: pytest.CaptureFixture) -> None:
    assert launcher.main(["--help"]) == 0
    assert "serve" in capsys.readouterr().out


def test_bare_start_and_leading_options_mean_serve() -> None:
    assert launcher.normalize([]) == ["serve"]
    assert launcher.normalize(["--port", "0", "--print-port"]) == [
        "serve",
        "--port",
        "0",
        "--print-port",
    ]
    assert launcher.normalize(["serve", "--port", "0"]) == ["serve", "--port", "0"]
    assert launcher.normalize(["-h"]) == ["-h"]


def test_unknown_command_is_a_usage_error(capsys: pytest.CaptureFixture) -> None:
    assert launcher.main(["bogus"]) == 2


def test_serve_runs_the_server_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    monkeypatch.setattr(
        server, "serve", lambda **kw: seen.append(kw) or 0
    )  # no real server in this test
    assert launcher.main(["serve", "--port", "0", "--print-port"]) == 0
    assert seen[0]["port"] == 0 and seen[0]["print_port"] is True


def _cli_knows_serve() -> bool:
    try:
        cli.build_parser().parse_args(["serve", "--port", "0", "--print-port"])
    except SystemExit:
        return False
    return True


@pytest.mark.xfail(
    not _cli_knows_serve(),
    strict=True,
    reason=(
        "sunreeview.cli (Lane A) does not call web.register yet; once it does, this test "
        "runs for real (strict xfail turns an unexpected pass into a failure)"
    ),
)
def test_the_real_cli_has_a_serve_command(capsys: pytest.CaptureFixture) -> None:
    assert cli.main(["serve", "--help"]) == 0
    assert "--print-port" in capsys.readouterr().out
