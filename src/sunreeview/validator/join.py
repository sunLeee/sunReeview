"""The join code of the open enrollment (2026-12-18 decision, contract 5.1 and 11.2 V17).

The records repository and its pull requests are public, so the code never travels. The code
is stretched with scrypt into an Ed25519 seed. The public key is in ``course.json``
(``join_public_key``). A learner app signs ``sunreeview-join:v1:<numeric id>`` and puts the
signature in ``learners/<id>/join.json``. The signature fits one id only, so a copy of it in
another folder is worthless. The validator checks it with the public key alone.

Limit, stated plainly: anyone can try codes offline against the public key. scrypt only makes
each try cost more. A long code is the defence. Standard library only (the validator zipapp).
"""

from __future__ import annotations

import hashlib
import json
import re

from sunreeview.validator import ed25519

__all__ = [
    "JOIN_FILE",
    "join_file_bytes",
    "join_public_key",
    "parse_join_file",
    "sign_join",
    "verify_join",
]

JOIN_FILE = "join.json"
JOIN_FORMAT_VERSION = 1
JOIN_SALT = b"sunreeview-join-v1"
JOIN_MESSAGE_PREFIX = b"sunreeview-join:v1:"
JOIN_FILE_MAX_BYTES = 256
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
_PUBLIC_RE = re.compile(r"[0-9a-f]{64}")
_SIG_RE = re.compile(r"[0-9a-f]{128}")
_ID_RE = re.compile(r"[1-9][0-9]{0,15}")


def _seed(code: str) -> bytes:
    text = code.strip()
    if not text:
        raise ValueError("the join code is empty")
    return hashlib.scrypt(text.encode("utf-8"), salt=JOIN_SALT, **_SCRYPT)


def _message(github_id: int | str) -> bytes:
    text = str(github_id)
    if _ID_RE.fullmatch(text) is None:
        raise ValueError("the GitHub id must be a positive integer")
    return JOIN_MESSAGE_PREFIX + text.encode("ascii")


def join_public_key(code: str) -> str:
    """The hex public key that goes into ``course.json``."""
    return ed25519.public_from_seed(_seed(code)).hex()


def sign_join(code: str, github_id: int | str) -> str:
    """The hex signature of the learner id. The code is used here and not kept."""
    return ed25519.sign(_seed(code), _message(github_id)).hex()


def verify_join(public_key_hex: str, github_id: int | str, signature_hex: str) -> bool:
    """True when the signature fits the id and the public key. Bad input is False."""
    if (
        not isinstance(public_key_hex, str)
        or not isinstance(signature_hex, str)
        or _PUBLIC_RE.fullmatch(public_key_hex) is None
        or _SIG_RE.fullmatch(signature_hex) is None
    ):
        return False
    try:
        message = _message(github_id)
    except ValueError:
        return False
    return ed25519.verify(bytes.fromhex(public_key_hex), message, bytes.fromhex(signature_hex))


def join_file_bytes(signature_hex: str) -> bytes:
    """The bytes of ``join.json`` (LF only, one line)."""
    body = {"v": JOIN_FORMAT_VERSION, "sig": signature_hex}
    return (json.dumps(body, separators=(",", ":")) + "\n").encode("ascii")


def parse_join_file(raw: bytes) -> str | None:
    """The signature of a ``join.json``, or ``None`` when the file has another shape."""
    if len(raw) > JOIN_FILE_MAX_BYTES:
        return None
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(body, dict) or set(body) != {"v", "sig"}:
        return None
    sig = body["sig"]
    if body["v"] != JOIN_FORMAT_VERSION or isinstance(body["v"], bool):
        return None
    return sig if isinstance(sig, str) and _SIG_RE.fullmatch(sig) else None
