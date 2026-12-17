"""A minimal protobuf wire reader: just enough for the few Anki messages the reader needs.

Only varint, 64-bit, length-delimited and 32-bit fields are read. Groups are rejected. Input
is untrusted: every length is checked against the buffer and nesting is limited by the caller
(it decides which sub-messages to open).
"""

from __future__ import annotations

from collections.abc import Iterator

from sunreeview.ioport.model import CorruptPackageError

_MAX_VARINT_BYTES = 10


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    for _ in range(_MAX_VARINT_BYTES):
        if pos >= len(buf):
            raise CorruptPackageError("protobuf: varint runs past the end")
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
    raise CorruptPackageError("protobuf: varint is too long")


def iter_fields(buf: bytes) -> Iterator[tuple[int, int, int | bytes]]:
    """Yield ``(field_number, wire_type, value)``.

    ``value`` is an int for wire types 0, 1 and 5, and bytes for wire type 2.
    """
    pos = 0
    end = len(buf)
    while pos < end:
        key, pos = _read_varint(buf, pos)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise CorruptPackageError("protobuf: field number 0")
        if wire == 0:
            value, pos = _read_varint(buf, pos)
            yield number, wire, value
        elif wire == 1 or wire == 5:
            size = 8 if wire == 1 else 4
            if pos + size > end:
                raise CorruptPackageError("protobuf: fixed field runs past the end")
            yield number, wire, int.from_bytes(buf[pos : pos + size], "little")
            pos += size
        elif wire == 2:
            size, pos = _read_varint(buf, pos)
            if pos + size > end:
                raise CorruptPackageError("protobuf: length runs past the end")
            yield number, wire, buf[pos : pos + size]
            pos += size
        else:
            raise CorruptPackageError(f"protobuf: unsupported wire type {wire}")


def text_of(value: int | bytes) -> str:
    """Decode a length-delimited value as UTF-8 text."""
    if not isinstance(value, bytes):
        raise CorruptPackageError("protobuf: expected a string field")
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CorruptPackageError("protobuf: string is not UTF-8") from exc


def bytes_of(value: int | bytes) -> bytes:
    if not isinstance(value, bytes):
        raise CorruptPackageError("protobuf: expected a bytes field")
    return value


def int_of(value: int | bytes) -> int:
    if not isinstance(value, int):
        raise CorruptPackageError("protobuf: expected a number field")
    return value
