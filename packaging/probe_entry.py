"""Probe executable that runs inside a frozen bundle and reports what works there.

It is included in spike builds only (``SUNREEVIEW_PACKAGING_PROBE=1``, set by build.py
``--probe``) and never in a release. It prints one JSON object and exits 0 whatever it finds;
the build script decides what the numbers mean. It never opens a window or a network socket.

Checks: stdlib sqlite3 deterministic functions (U7), the JSON schema files that
``sunreeview.events`` reads at run time, zoneinfo from the tzdata package alone (H15), and
the optional ``zstandard`` package (S3).
"""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta


def check_sqlite() -> dict[str, object]:
    con = sqlite3.connect(":memory:")
    con.create_function("fold", 1, str.casefold, deterministic=True)
    con.execute("CREATE TABLE t (x TEXT)")
    con.execute("CREATE INDEX t_fold ON t (fold(x))")
    con.execute("INSERT INTO t VALUES ('AbC')")
    return {
        "ok": con.execute("SELECT x FROM t WHERE fold(x)='abc'").fetchone() == ("AbC",),
        "sqlite": sqlite3.sqlite_version,
    }


def check_schema() -> dict[str, object]:
    """The seven schema files must be next to ``sunreeview.events`` inside the bundle."""
    from sunreeview import events

    missing = [n for n in events.SCHEMA_FILES if not (events.SCHEMA_DIR / n).is_file()]
    return {"ok": not missing, "files": len(events.SCHEMA_FILES) - len(missing), "missing": missing}


def check_tzdata() -> dict[str, object]:
    import zoneinfo

    zoneinfo.reset_tzpath(to=[])  # no system database: only the tzdata package can answer
    try:
        seoul = zoneinfo.ZoneInfo("Asia/Seoul")
    except zoneinfo.ZoneInfoNotFoundError:
        return {"ok": False, "reason": "tzdata not found in the bundle"}
    ok = seoul.utcoffset(datetime(2026, 12, 17)) == timedelta(hours=9)
    try:
        import tzdata

        version = tzdata.IANA_VERSION
    except ImportError:
        version = None
    return {"ok": ok, "tzdata_iana_version": version}


def check_zstandard() -> dict[str, object]:
    try:
        import zstandard
    except ImportError:
        return {"ok": None, "reason": "zstandard is not part of this bundle"}
    data = b"sunreeview" * 100
    packed = zstandard.ZstdCompressor().compress(data)
    return {
        "ok": zstandard.ZstdDecompressor().decompress(packed) == data,
        "version": zstandard.__version__,
    }


def main() -> int:
    report: dict[str, object] = {
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
    }
    for name, check in (
        ("sqlite", check_sqlite),
        ("schema", check_schema),
        ("tzdata", check_tzdata),
        ("zstandard", check_zstandard),
    ):
        try:
            report[name] = check()
        except Exception as exc:  # report, do not crash: the caller reads the JSON
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(report), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
