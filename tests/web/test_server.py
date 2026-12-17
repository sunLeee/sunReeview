"""Server start-up pieces that need no real server: arguments, bind, second instance."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from sunreeview.web import register, server
from sunreeview.web.instance import InstanceLock


def test_register_adds_a_serve_subcommand() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    register(sub)
    args = parser.parse_args(["serve", "--port", "0", "--print-port"])
    assert args.command == "serve"
    assert args.port == 0
    assert args.print_port is True
    assert args.handler is server.run_from_args


def test_there_is_no_option_to_change_the_bind_address() -> None:
    parser = server.build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--host", "0.0.0.0"])
    assert exc.value.code == 2
    assert not any("host" in "".join(a.option_strings) for a in parser._actions)


def test_bind_uses_loopback_and_an_os_chosen_port() -> None:
    sock = server._bind(0)
    try:
        address, port = sock.getsockname()
        assert address == "127.0.0.1"
        assert port > 0
    finally:
        sock.close()


def test_a_busy_port_is_an_error_not_a_crash(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    busy = server._bind(0)
    try:
        busy.listen()
        code = server.serve(
            port=busy.getsockname()[1],
            data_dir=tmp_path,
            print_port=True,
            launch_file=None,
            no_window=True,
        )
    finally:
        busy.close()
    assert code == server.EXIT_ERROR
    assert "cannot listen" in capsys.readouterr().err
    assert InstanceLock(tmp_path).acquire()  # the lock was released again


def test_second_instance_points_to_the_first_and_exits(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    first = InstanceLock(tmp_path)
    assert first.acquire()
    first.write_info(5555)
    try:
        code = server.serve(
            port=0, data_dir=tmp_path, print_port=True, launch_file=None, no_window=True
        )
    finally:
        first.release()
    assert code == server.EXIT_ALREADY_RUNNING
    captured = capsys.readouterr()
    assert "already running" in captured.err
    assert "127.0.0.1:5555" in captured.err
    assert "PORT=" not in captured.out


def test_port_out_of_range_is_a_usage_error(capsys: pytest.CaptureFixture) -> None:
    assert server.main(["--port", "70000"]) == server.EXIT_ERROR


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("true", True), ("0", False), ("", False)],
)
def test_no_window_env(monkeypatch: pytest.MonkeyPatch, value: str, expected: bool) -> None:
    monkeypatch.setenv("NO_WINDOW", value)
    assert server.no_window_requested() is expected


# --- browser fallback without pywebview (review finding security-3) ----------------------


def test_redirect_page_is_private_and_only_redirects(tmp_path: Path) -> None:
    import os
    import stat
    import sys

    url = "http://127.0.0.1:5000/?launch=a%2Bb&x=1&y=<2>"
    page = server.write_redirect_page(tmp_path, url)
    assert page.parent == tmp_path
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(page).st_mode) == 0o600
    text = page.read_text(encoding="utf-8")
    assert 'http-equiv="refresh"' in text
    assert "&amp;x=1" in text and "&lt;2&gt;" in text  # escaped, not raw
    assert "<script" not in text


def test_the_browser_gets_a_file_url_never_the_launch_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    from unittest import mock
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    from sunreeview.web.app import create_app

    app = create_app(port=5000)
    policy = app.state.policy
    launch = policy.tokens.launch_value
    opened: list[str] = []
    contents: list[str] = []

    def fake_open(url: str) -> bool:
        opened.append(url)
        local = Path(url2pathname(urlparse(url).path))
        contents.append(local.read_text(encoding="utf-8"))
        # The "browser" follows the redirect: the launch value is spent and the page goes.
        policy.tokens.consume_launch(launch)
        return True

    monkeypatch.setattr(server.webbrowser, "open", fake_open)
    stop = threading.Event()
    thread = mock.Mock()
    thread.is_alive.return_value = True
    timer = threading.Timer(0.6, stop.set)
    timer.start()
    try:
        server._run_browser(policy, tmp_path, stop, thread)
    finally:
        timer.cancel()
    assert len(opened) == 1
    assert opened[0].startswith("file://")
    assert launch not in opened[0]
    assert "launch=" in contents[0]  # the page, not the command line, carries the value
    assert list(tmp_path.glob("launch-*.html")) == []  # deleted once the value was spent


def test_run_window_uses_the_redirect_page_when_pywebview_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import builtins
    import threading
    from unittest import mock

    real_import = builtins.__import__

    def no_webview(name, *args, **kwargs):
        if name == "webview":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    called: list[tuple] = []
    monkeypatch.setattr(builtins, "__import__", no_webview)
    monkeypatch.setattr(server, "_run_browser", lambda *a: called.append(a))
    server._run_window(mock.Mock(), tmp_path, threading.Event(), mock.Mock())
    assert len(called) == 1
