#!/usr/bin/env python3
"""Make the app icons: ``packaging/icons/sunReeview.icns`` and ``.ico``.

Run it by hand on a Mac when an icon source changes, then commit the two files. The build does
not run it (CI has no iconutil). Needs ``rsvg-convert`` (``brew install librsvg``), plus
``iconutil``.

Two sources, because one drawing does not serve every size:

* ``APP_ICON_SVG`` (``packaging/icons/app-icon.svg``): the 1024 px macOS master. An 824 px
  squircle body with a 100 px margin, a baked drop shadow and a highlight. It feeds every
  iconset slice larger than 32 px.
* ``SMALL_ICON_SVG`` (``favicon.svg``): the full-bleed 32 unit mark with no margin or shadow.
  It feeds iconset slices up to 32 px (with a 1 px margin at 16, 2 px at 32, so the corners
  still read as an app icon) and every .ico size, since Windows draws the icon edge to edge.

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
OUT_DIR = Path(__file__).resolve().parent / "icons"
APP_ICON_SVG = OUT_DIR / "app-icon.svg"
SMALL_ICON_SVG = REPO_ROOT / "src" / "sunreeview" / "web" / "static" / "favicon.svg"
BASE_NAME = "sunReeview"
SMALL_SLICE_MAX = 32
# Margin in pixels around the full-bleed mark, keyed by slice size (none above 32 px).
SMALL_SLICE_MARGIN = {16: 1, 32: 2}
ICONSET_SIZES = (16, 32, 128, 256, 512)  # each also as @2x
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def render(svg: Path, size: int, target: Path, margin: int = 0) -> None:
    """Render ``svg`` to a ``size`` px transparent PNG, inset by ``margin`` px on each side."""
    inner = size - 2 * margin
    cmd = ["rsvg-convert", "-w", str(inner), "-h", str(inner)]
    if margin:
        cmd += ["--page-width", str(size), "--page-height", str(size)]
        cmd += ["--left", str(margin), "--top", str(margin)]
    run([*cmd, "-o", str(target), str(svg)])


def render_slice(size: int, target: Path) -> None:
    """One iconset slice: the mark for small sizes, the master for the rest."""
    if size <= SMALL_SLICE_MAX:
        render(SMALL_ICON_SVG, size, target, SMALL_SLICE_MARGIN[size])
    else:
        render(APP_ICON_SVG, size, target)


def make_icns(work: Path, target: Path) -> None:
    iconset = work / f"{BASE_NAME}.iconset"
    iconset.mkdir()
    for size in ICONSET_SIZES:
        render_slice(size, iconset / f"icon_{size}x{size}.png")
        render_slice(size * 2, iconset / f"icon_{size}x{size}@2x.png")
    run(["iconutil", "-c", "icns", str(iconset), "-o", str(target)])


def make_ico(work: Path, target: Path) -> None:
    """Write an .ico that stores one PNG per size (256 is written as 0 in the directory)."""
    images: list[tuple[int, bytes]] = []
    for size in ICO_SIZES:
        png = work / f"ico-{size}.png"
        render(SMALL_ICON_SVG, size, png)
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
        print("this script needs macOS (iconutil)", file=sys.stderr)
        return 2
    if shutil.which("rsvg-convert") is None:
        print("install librsvg: brew install librsvg", file=sys.stderr)
        return 2
    OUT_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sunreeview-icons-") as tmp:
        work = Path(tmp)
        make_icns(work, OUT_DIR / f"{BASE_NAME}.icns")
        make_ico(work, OUT_DIR / f"{BASE_NAME}.ico")
    print(f"wrote {OUT_DIR / (BASE_NAME + '.icns')} and {OUT_DIR / (BASE_NAME + '.ico')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
