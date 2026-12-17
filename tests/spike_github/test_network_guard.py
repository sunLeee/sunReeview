"""The standing guard of conftest.py: no test may reach a host outside the loopback address."""

from __future__ import annotations

import socket
import urllib.request

from scripts.spike_github import core


def blocked():
    """``pytest.raises`` for the guard's exception (a BaseException the code under test cannot
    swallow); the class lives in conftest.py, so it is matched by name."""

    class _Matcher:
        def __enter__(self):
            return self

        def __exit__(self, kind, value, tb):
            if kind is None:
                raise AssertionError("the guard did not refuse the connection")
            return kind.__name__ == "NetworkBlocked"

    return _Matcher()


def test_name_lookup_of_a_remote_host_is_refused():
    with blocked():
        socket.getaddrinfo("api.github.com", 443)
    assert socket.getaddrinfo("127.0.0.1", 80)


def test_connecting_to_a_remote_address_is_refused():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with blocked():
            sock.connect(("203.0.113.1", 443))
        with blocked():
            sock.connect_ex(("198.51.100.7", 443))
    finally:
        sock.close()


def test_a_client_built_for_the_real_base_cannot_send_a_request():
    client = core.HttpClient(core.DEFAULT_API_BASE, timeout=2.0)
    with blocked():
        client.request("GET", "/rate_limit")


def test_urllib_to_the_real_host_is_refused():
    with blocked():
        urllib.request.urlopen("https://api.github.com/", timeout=2)  # noqa: S310
