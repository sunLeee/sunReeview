"""Shared fixtures for the spike_github tests.

``scripts`` has no ``__init__.py`` (namespace package), so the repository root is put on
``sys.path`` here. Secrets registered by one test never leak into the next.
"""

from __future__ import annotations

import ipaddress
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _forget_secrets():
    from scripts.spike_github import core

    core.clear_secrets()
    yield
    core.clear_secrets()


@pytest.fixture
def fake_github():
    """A started fake GitHub (127.0.0.1) with the standard world seeded (``fake.world``).

    The clock is a ``ManualClock`` (``fake_github.clock``), the random numbers are seeded, and
    the server is stopped after the test. Network access is limited to 127.0.0.1.
    """
    from scripts.spike_github.fake_github import FakeGitHub

    with FakeGitHub(seed=1) as fake:
        fake.seed_standard_world()
        yield fake


_LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1", ""}


class NetworkBlocked(BaseException):  # noqa: N818 - not an Exception so no handler swallows it
    """A test tried to reach a host outside the loopback address."""


def _is_loopback(host: object) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    name = str(host).strip("[]").lower()
    if name in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def _loopback_only(monkeypatch):
    """Refuse any name lookup or connection to a host other than the loopback address.

    A test or code path that builds a client for the real base URL fails here instead of
    reaching api.github.com (no test may talk to the real GitHub).
    """
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def check_address(sock: socket.socket, address: object) -> None:
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            host = address[0] if isinstance(address, tuple) else address
            if not _is_loopback(host):
                raise NetworkBlocked(f"test tried to connect to non-loopback host {host!r}")

    def guarded_connect(self, address):
        check_address(self, address)
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        check_address(self, address)
        return real_connect_ex(self, address)

    def guarded_getaddrinfo(host, *args, **kwargs):
        if not _is_loopback(host):
            raise NetworkBlocked(f"test tried to resolve non-loopback host {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    yield
