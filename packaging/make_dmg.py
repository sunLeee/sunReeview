#!/usr/bin/env python3
"""Make a drag-to-install disk image from a built ``sunReeview.app`` (macOS only).

    uv run python packaging/make_dmg.py <path to sunReeview.app> <output .dmg>

The image holds ``sunReeview.app`` and a symbolic link named ``Applications``, so a user drags
the app onto the link. It is a compressed read-only image (UDZO) with the volume name
``sunReeview``. No background picture and no icon layout: that needs Finder scripting, which
does not work on a CI runner. The app is copied with ``ditto`` so its signature (ad hoc) and
permissions stay intact. The image itself is not signed or notarized.

After the image is made it is mounted read-only once to check it: the app and the
``Applications`` link are there and ``codesign --verify --deep --strict`` passes. A failed
check is an error, so a broken image never reaches a release.

Standard library only. Exit status: 0 success, 1 bad input, a failed tool or a failed check.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VOLUME_NAME = "sunReeview"
APP_BUNDLE_NAME = "sunReeview.app"
TOOL_TIMEOUT_SECONDS = 600


def make_dmg(app: Path, out: Path) -> Path:
    """Build ``out`` (a ``.dmg``) from ``app`` and return it. ``ValueError`` on bad input."""
    if sys.platform != "darwin":
        raise ValueError("a disk image can only be made on macOS (hdiutil)")
    if app.name != APP_BUNDLE_NAME or not (app / "Contents" / "Info.plist").is_file():
        raise ValueError(f"not a {APP_BUNDLE_NAME} bundle: {app}")
    if out.suffix != ".dmg":
        raise ValueError(f"the output name must end with .dmg: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)  # same input, same output: rerunning replaces the file

    staging = Path(tempfile.mkdtemp(prefix="sr-dmg-stage-"))
    try:
        subprocess.run(
            ["ditto", str(app), str(staging / APP_BUNDLE_NAME)],
            check=True,
            timeout=TOOL_TIMEOUT_SECONDS,
        )
        (staging / "Applications").symlink_to("/Applications")
        subprocess.run(
            [
                "hdiutil",
                "create",
                "-volname",
                VOLUME_NAME,
                "-srcfolder",
                str(staging),
                "-format",
                "UDZO",
                "-fs",
                "HFS+",
                "-ov",
                str(out),
            ],
            check=True,
            timeout=TOOL_TIMEOUT_SECONDS,
        )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return out


def verify_dmg(dmg: Path) -> None:
    """Mount ``dmg`` read-only and check its content. Raises ``ValueError`` when it is wrong."""
    mount_point = Path(tempfile.mkdtemp(prefix="sr-dmg-"))
    subprocess.run(
        ["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", str(mount_point), str(dmg)],
        check=True,
        capture_output=True,
        timeout=TOOL_TIMEOUT_SECONDS,
    )
    try:
        link = mount_point / "Applications"
        if not link.is_symlink() or os.readlink(link) != "/Applications":
            raise ValueError("the image has no Applications link to /Applications")
        # codesign exits non-zero and prints the reason when the copied app is damaged.
        checked = subprocess.run(
            ["codesign", "--verify", "--deep", "--strict", str(mount_point / APP_BUNDLE_NAME)],
            capture_output=True,
            text=True,
            timeout=TOOL_TIMEOUT_SECONDS,
        )
        if checked.returncode != 0:
            raise ValueError(f"codesign failed on the app in the image: {checked.stderr.strip()}")
    finally:
        subprocess.run(["hdiutil", "detach", str(mount_point)], check=True, capture_output=True)
        mount_point.rmdir()


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 1
    try:
        out = make_dmg(Path(argv[0]), Path(argv[1]))
        verify_dmg(out)
    except (ValueError, subprocess.SubprocessError, OSError) as error:
        print(f"make_dmg: {error}", file=sys.stderr)
        return 1
    print(f"{out} ({out.stat().st_size / 1_000_000:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
