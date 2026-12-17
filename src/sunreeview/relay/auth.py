"""Learner identity for the relay (contract 11.4, steps 1 and 2).

The relay turns a bearer token into the numeric GitHub id of the learner. How that is done
(``GET /user`` and a check that the token belongs to this app) lives in ``github_auth.py``.
The relay itself only knows this small interface, so tests plug in a fake.
"""

from __future__ import annotations

from typing import Protocol


class AuthError(Exception):
    """The token is missing, expired, forged or was not issued by this app (``E_AUTH``)."""


class Authenticator(Protocol):
    def authenticate(self, token: str) -> int:
        """Return the numeric GitHub id of the token owner. Raise ``AuthError`` if bad."""
        ...
