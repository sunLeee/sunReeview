#!/usr/bin/env python3
"""Make the app icons from ``favicon.svg``: ``packaging/icons/sunReeview.icns`` and ``.ico``.

Run it by hand on a Mac when the favicon changes, then commit the two files. The build does
not run it (CI has no iconutil). Needs ``rsvg-convert`` (``brew install librsvg``) or falls
back to macOS QuickLook (``qlmanage``), plus ``sips`` and ``iconutil``.

The .ico holds PNG images (Windows Vista and later read them), written with the standard
library only. Output is binary, so there is no newline handling to get wrong.
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SVG = REPO_ROOT / "src" / "sunreeview" / "web" / "static" / "favicon.svg"
OUT_DIR = Path(__file__).resolve().parent / "icons"
BASE_NAME = "sunReeview"
MASTER_SIZE = 1024
# macOS app icons leave a margin around the rounded square (the Dock adds no frame itself).
MASTER_INNER = 832
ICONSET_SIZES = (16, 32, 128, 256, 512)  # each also as @2x
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def render_master(target: Path, work: Path) -> None:
    """Render the SVG to a 1024 px transparent PNG with a margin."""
    if shutil.which("rsvg-convert"):
        offset = (MASTER_SIZE - MASTER_INNER) // 2
        run(
            [
                "rsvg-convert",
                "--page-width",
                str(MASTER_SIZE),
                "--page-height",
                str(MASTER_SIZE),
                "--left",
                str(offset),
                "--top",
                str(offset),
                "-w",
                str(MASTER_INNER),
                "-h",
                str(MASTER_INNER),
                "-o",
                str(target),
                str(SVG),
            ]
        )
        return
    # QuickLook draws the SVG on a white page: pad and flatten is not possible without a
    # compositor, so this path gives an opaque master. Install librsvg for a clean icon.
    run(["qlmanage", "-t", "-s", str(MASTER_SIZE), "-o", str(work), str(SVG)])
    shutil.copyfile(work / (SVG.name + ".png"), target)


def resize(master: Path, size: int, target: Path) -> None:
    run(["sips", "-z", str(size), str(size), str(master), "--out", str(target)])


def make_icns(master: Path, work: Path, target: Path) -> None:
    iconset = work / f"{BASE_NAME}.iconset"
    iconset.mkdir()
    for size in ICONSET_SIZES:
        resize(master, size, iconset / f"icon_{size}x{size}.png")
        resize(master, size * 2, iconset / f"icon_{size}x{size}@2x.png")
    run(["iconutil", "-c", "icns", str(iconset), "-o", str(target)])


def make_ico(master: Path, work: Path, target: Path) -> None:
    """Write an .ico that stores one PNG per size (256 is written as 0 in the directory)."""
    images: list[tuple[int, bytes]] = []
    for size in ICO_SIZES:
        png = work / f"ico-{size}.png"
        resize(master, size, png)
        images.append((size, png.read_bytes()))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    for size, data in images:
        side = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    target.write_bytes(header + entries + b"".join(data for _, data in images))


def main() -> int:
    if sys.platform != "darwin":
        print("this script needs macOS (sips, iconutil)", file=sys.stderr)
        return 2
    OUT_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sunreeview-icons-") as tmp:
        work = Path(tmp)
        master = work / "master.png"
        render_master(master, work)
        make_icns(master, work, OUT_DIR / f"{BASE_NAME}.icns")
        make_ico(master, work, OUT_DIR / f"{BASE_NAME}.ico")
    print(f"wrote {OUT_DIR / (BASE_NAME + '.icns')} and {OUT_DIR / (BASE_NAME + '.ico')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
