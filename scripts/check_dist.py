#!/usr/bin/env python3
"""Distribution gate (Phase 1 exit check 6, plan v2 sections 6.6 and 6.3 LC-02/LC-12).

Runs ``uv build`` into a fresh temporary directory (under /tmp), opens the sdist and the wheel,
and fails when either contains a file under ``tests/oracle`` or ``tests/golden``. The oracle
tests and their golden output come from the AGPL ``anki`` wheel and must not be shipped. It
also reports, as extra failures, any ``anki``/``aqt`` package files, a missing LICENSE, the
oracle-derived fixture ``tests/fixtures/v18``, the golden tools, and tool cache folders such
as ``.hypothesis``.

``--dist-dir DIR`` skips the build and inspects the archives already in DIR.
The temporary build directory is removed afterwards unless ``--keep`` is given.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Directory path-component sequences that must not occur in any archive member.
FORBIDDEN_SEQUENCES: tuple[tuple[str, ...], ...] = (
    ("tests", "oracle"),
    ("tests", "golden"),
    ("tests", "golden_tests"),
    ("tests", "fixtures", "v18"),  # output of the AGPL oracle, legal note still open
    ("scripts", "regen_golden.py"),
)
# Tool cache folders that a working tree can hold and an archive must not.
FORBIDDEN_FOLDERS = frozenset({".hypothesis", ".mypy_cache", ".pytest_cache", ".ruff_cache"})
# Top-level package directories of the oracle wheel (plan 6.6, LC-12).
FORBIDDEN_PACKAGES = frozenset({"anki", "aqt", "_rsbridge"})
BUILD_TIMEOUT_SECONDS = 600


def _contains(parts: tuple[str, ...], seq: tuple[str, ...]) -> bool:
    n = len(seq)
    return any(parts[i : i + n] == seq for i in range(len(parts) - n + 1))


def member_problems(name: str, member: str, is_file: bool) -> list[str]:
    """Problems for one archive member path. Directories do not count as files."""
    if not is_file:
        return []
    parts = tuple(p for p in member.replace("\\", "/").split("/") if p)
    problems: list[str] = []
    for seq in FORBIDDEN_SEQUENCES:
        if _contains(parts, seq):
            problems.append(f"{name}: forbidden file {member}")
    if FORBIDDEN_FOLDERS & set(parts):
        problems.append(f"{name}: forbidden file {member} (tool cache folder)")
    # anki/aqt as a top-level import package (wheel root) or directly under src/ in an sdist.
    roots = {parts[0]} if parts else set()
    if len(parts) > 1 and parts[1] == "src":
        roots.add(parts[2] if len(parts) > 2 else "")
    if len(parts) > 2 and parts[1] in ("src", "third_party"):
        roots.add(parts[2])
    if roots & FORBIDDEN_PACKAGES:
        problems.append(f"{name}: oracle package file {member}")
    return problems


def list_members(archive: Path) -> list[tuple[str, bool]]:
    """(path, is_file) for every member of a .tar.gz or .whl/.zip archive."""
    if archive.name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive) as tar:
            return [(m.name, m.isfile()) for m in tar.getmembers()]
    if archive.suffix in (".whl", ".zip"):
        with zipfile.ZipFile(archive) as zf:
            return [(i.filename, not i.is_dir()) for i in zf.infolist()]
    raise ValueError(f"unsupported archive type: {archive.name}")


def check_archive(archive: Path) -> tuple[list[str], int]:
    """Return (problems, file_count) for one archive."""
    members = list_members(archive)
    problems: list[str] = []
    for member, is_file in members:
        problems.extend(member_problems(archive.name, member, is_file))
    files = [m for m, is_file in members if is_file]
    if not any(Path(f).name == "LICENSE" for f in files):
        problems.append(f"{archive.name}: LICENSE is missing (plan 6.3 LC-02)")
    return problems, len(files)


def check_dir(dist_dir: Path) -> tuple[list[str], list[str]]:
    """Check every sdist and wheel in ``dist_dir``. Returns (problems, info lines)."""
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    wheels = sorted(dist_dir.glob("*.whl"))
    problems: list[str] = []
    info: list[str] = []
    if not sdists:
        problems.append(f"no sdist (*.tar.gz) in {dist_dir}")
    if not wheels:
        problems.append(f"no wheel (*.whl) in {dist_dir}")
    for archive in [*sdists, *wheels]:
        found, count = check_archive(archive)
        problems.extend(found)
        forbidden = sum(1 for p in found if "forbidden file" in p)
        info.append(f"{archive.name}: {count} files, forbidden files: {forbidden}")
    return problems, info


NETWORK_MARKERS = (
    "network was disabled",
    "failed to fetch",
    "dns error",
    "error sending request",
    "connection refused",
    "connection reset",
    "timed out",
    "no route to host",
    "name or service not known",
)


def looks_like_network_failure(text: str) -> bool:
    """True when ``uv build`` output says it could not reach a package index."""
    lowered = text.lower()
    return any(marker in lowered for marker in NETWORK_MARKERS)


def build(out_dir: Path, root: Path) -> None:
    """Run ``uv build`` for ``root`` into ``out_dir`` (sdist and wheel).

    The build backend is fetched into an isolated environment, so the first run needs the
    network. On failure the ``SystemExit`` message holds the tail of the output; use
    ``looks_like_network_failure`` on it to tell a missing network from a real build error.
    """
    cmd = ["uv", "build", "--out-dir", str(out_dir), str(root)]
    try:
        done = subprocess.run(
            cmd,
            check=False,
            timeout=BUILD_TIMEOUT_SECONDS,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        raise SystemExit(f"uv build failed: {exc}") from exc
    print(done.stdout, end="")
    if done.returncode != 0:
        raise SystemExit(f"uv build failed (exit {done.returncode}): {done.stdout[-2000:]}")


def _fresh_tmp_dir() -> Path:
    base = Path("/tmp") if Path("/tmp").is_dir() else None
    return Path(tempfile.mkdtemp(prefix="sunreeview-dist-", dir=base))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="project to build")
    parser.add_argument("--dist-dir", type=Path, help="inspect existing archives, do not build")
    parser.add_argument("--keep", action="store_true", help="keep the temporary build directory")
    args = parser.parse_args(argv)

    tmp: Path | None = None
    try:
        if args.dist_dir is not None:
            dist_dir = args.dist_dir
        else:
            tmp = dist_dir = _fresh_tmp_dir()
            build(dist_dir, args.root.resolve())
        problems, info = check_dir(dist_dir)
    finally:
        if tmp is not None and not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)
            tmp_note = None
        else:
            tmp_note = tmp
    for line in info:
        print(line)
    if tmp_note:
        print(f"kept build directory: {tmp_note}")
    for line in problems:
        print(f"FAIL {line}")
    print("RESULT:", "pass" if not problems else "FAIL")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
