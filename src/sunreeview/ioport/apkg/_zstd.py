"""Lazy zstd access. Python 3.14 has ``compression.zstd``; older versions need ``zstandard``."""

from __future__ import annotations

from typing import BinaryIO

from sunreeview.ioport.model import MissingDependencyError


class ZstdMissingError(MissingDependencyError):
    """No zstd decoder is installed.

    ``code`` stays ``E_DEPENDENCY`` (the shared contract). ``reason`` is the finer code the
    study UI can show.
    """

    reason = "E_ZSTD_MISSING"


def open_zstd(raw: BinaryIO) -> BinaryIO:
    """Wrap a readable binary stream in a streaming zstd decoder (reads across frames).

    Reads are bounded: ``read(n)`` never returns more than ``n`` bytes, so a bomb can be
    stopped by the caller.
    """
    try:
        from compression import zstd  # Python 3.14+

        return zstd.ZstdFile(raw)  # type: ignore[return-value]
    except ImportError:
        pass
    try:
        import zstandard
    except ImportError as exc:
        raise ZstdMissingError(
            "reading a V18 package needs zstd: use Python 3.14 or install 'zstandard'"
        ) from exc
    return zstandard.ZstdDecompressor().stream_reader(raw, read_across_frames=True)  # type: ignore[return-value]


def zstd_available() -> bool:
    try:
        import compression.zstd  # noqa: F401
    except ImportError:
        pass
    else:
        return True
    try:
        import zstandard  # noqa: F401
    except ImportError:
        return False
    return True
