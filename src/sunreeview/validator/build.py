"""Pack the validator into one zipapp (``tools/validate.pyz``) with the standard library only.

The archive holds a fixed list of sunReeview modules (no other package) and is byte for byte
reproducible: fixed timestamps, sorted names. The runner then needs only ``python3``.
"""

from __future__ import annotations

import io
import os
import stat
import zipfile
from pathlib import Path

PACKAGE_FILES: tuple[str, ...] = (
    "__init__.py",
    "events.py",
    "ids.py",
    "relay/__init__.py",
    "relay/validate.py",
    "store/__init__.py",
    "store/contentrepo.py",
    "store/gitattributes.py",
    "store/profile.py",
    "validator/__init__.py",
    "validator/__main__.py",
    "validator/github_api.py",
    "validator/pr.py",
)
ENTRY = "from sunreeview.validator.__main__ import main\nimport sys\nsys.exit(main())\n"
SHEBANG = b"#!/usr/bin/env python3\n"
_DATE = (2026, 1, 1, 0, 0, 0)


def package_root() -> Path:
    return Path(__file__).resolve().parent.parent


def build_pyz(dest: Path, *, root: Path | None = None) -> Path:
    """Write the archive to ``dest`` (made executable) and return ``dest``."""
    src = root or package_root()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        _add(zf, "__main__.py", ENTRY.encode("utf-8"))
        for rel in sorted(PACKAGE_FILES):
            _add(zf, f"sunreeview/{rel}", (src / rel).read_bytes())
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(SHEBANG + buf.getvalue())
    os.chmod(dest, dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dest


def _add(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, _DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)
