"""Ed25519 (RFC 8032, section 5.1) in pure Python with the standard library only.

This is the reference implementation of RFC 8032 section 6, tidied. The validator zipapp runs
on a runner with no packages, and the learner app signs with the same module, so there is one
copy of the arithmetic (SSOT). It is slow (milliseconds per operation) and it is not
constant-time. It is meant for one signature per learner, not for secrets that must resist
timing attacks. The cross-check against the ``cryptography`` library is in the lane notes.

``verify`` never raises: any malformed input is simply ``False``.
"""

from __future__ import annotations

import hashlib
import hmac

__all__ = ["public_from_seed", "sign", "verify"]

_P = 2**255 - 19
_Q = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)

Point = tuple[int, int, int, int]


def _inv(x: int) -> int:
    return pow(x, _P - 2, _P)


def _add(a: Point, b: Point) -> Point:
    t1 = (a[1] - a[0]) * (b[1] - b[0]) % _P
    t2 = (a[1] + a[0]) * (b[1] + b[0]) % _P
    t3 = 2 * a[3] * b[3] * _D % _P
    t4 = 2 * a[2] * b[2] % _P
    e, f, g, h = t2 - t1, t4 - t3, t4 + t3, t2 + t1
    return (e * f, g * h, f * g, e * h)


def _mul(scalar: int, point: Point) -> Point:
    result: Point = (0, 1, 1, 0)
    while scalar > 0:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _recover_x(y: int, sign_bit: int) -> int | None:
    if y >= _P:
        return None
    x2 = (y * y - 1) * _inv(_D * y * y + 1)
    if x2 == 0:
        return None if sign_bit else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign_bit:
        x = _P - x
    return x


_GY = 4 * _inv(5) % _P
_GX = _recover_x(_GY, 0) or 0
_BASE: Point = (_GX, _GY, 1, _GX * _GY % _P)


def _compress(point: Point) -> bytes:
    zinv = _inv(point[2])
    x, y = point[0] * zinv % _P, point[1] * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(raw: bytes) -> Point | None:
    if len(raw) != 32:
        return None
    y = int.from_bytes(raw, "little")
    sign_bit = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign_bit)
    return None if x is None else (x, y, 1, x * y % _P)


def _hash_mod_q(raw: bytes) -> int:
    return int.from_bytes(hashlib.sha512(raw).digest(), "little") % _Q


def _expand(seed: bytes) -> tuple[int, bytes]:
    if len(seed) != 32:
        raise ValueError("an Ed25519 seed has 32 bytes")
    digest = hashlib.sha512(seed).digest()
    scalar = int.from_bytes(digest[:32], "little")
    scalar &= (1 << 254) - 8
    scalar |= 1 << 254
    return scalar, digest[32:]


def public_from_seed(seed: bytes) -> bytes:
    """The 32-byte public key of a 32-byte seed."""
    scalar, _ = _expand(seed)
    return _compress(_mul(scalar, _BASE))


def sign(seed: bytes, message: bytes) -> bytes:
    """The deterministic 64-byte signature of ``message``."""
    scalar, prefix = _expand(seed)
    public = _compress(_mul(scalar, _BASE))
    r = _hash_mod_q(prefix + message)
    r_enc = _compress(_mul(r, _BASE))
    k = _hash_mod_q(r_enc + public + message)
    s = (r + k * scalar) % _Q
    return r_enc + int.to_bytes(s, 32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    """True when ``signature`` is valid for ``message``. Bad input is False, never an error."""
    if (
        not isinstance(public, bytes | bytearray)
        or not isinstance(signature, bytes | bytearray)
        or len(public) != 32
        or len(signature) != 64
    ):
        return False
    public, signature = bytes(public), bytes(signature)
    a_point = _decompress(public)
    r_point = _decompress(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a_point is None or r_point is None or s >= _Q:
        return False
    k = _hash_mod_q(signature[:32] + public + message)
    left = _compress(_mul(s, _BASE))
    right = _compress(_add(r_point, _mul(k, a_point)))
    return hmac.compare_digest(left, right)
