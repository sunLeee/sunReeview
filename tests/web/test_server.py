"""Server start-up pieces that need no real server: arguments, bind, second instance."""

from __future__ import annotations

from pathlib import Path

import pytest

from sunreeview.web import server
from sunreeview.web.instance import InstanceLock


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


def test_second_instance_asks_the_first_to_reopen_and_exits_ok(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    first = InstanceLock(tmp_path)
    assert first.acquire()
    first.write_info(5555)
    try:
        code = server.serve(
            port=0, data_dir=tmp_path, print_port=True, launch_file=None, no_window=True
        )
        asked = (tmp_path / "open-request").exists()  # release() would clear it
    finally:
        first.release()
    assert code == server.EXIT_OK
    captured = capsys.readouterr()
    assert "already running" in captured.err
    assert "5555" not in captured.err  # no address, so nobody opens a link without a token
    assert asked
    assert "PORT=" not in captured.out


# --- browser fallback without pywebview (review finding security-3) ----------------------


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
