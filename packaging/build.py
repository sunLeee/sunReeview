#!/usr/bin/env python3
"""Build the sunReeview onedir bundle with PyInstaller and measure it (plan v2 section 7.6).

Steps:
1. Environment. By default a fresh Python 3.11 venv is created in the output directory
   (``uv venv --python 3.11`` then ``uv sync --frozen --no-dev --no-editable --group build
   --extra desktop`` into it). ``--use-current-env`` skips this and uses the running
   interpreter (it must not have the dev group, or its packages are analysed into the bundle;
   the scan then fails).
2. NOTICE is generated with scripts/gen_notice.py and bundled together with LICENSE.
3. ``pyinstaller packaging/sunreeview.spec`` builds an onedir bundle (onefile does not exist).
4. The bundle is measured (size, file count), scanned for what must not be in it (anki, aqt,
   merge3, a git binary, dev-group packages such as pytest or yaml), started with
   ``NO_WINDOW=1`` three times to time ``/health``. The optional probe executable reports
   sqlite3, the schema files, tzdata and zstandard inside the frozen bundle, and the verdict
   fails when one of them does not work (tzdata and zstandard only when installed or required).

Everything lands in ``--out-dir`` (a new directory under /tmp by default) together with
``result.json``. No window is ever opened. Signing and notarization are not done here.

Exit status: 0 success, 1 build or smoke failure, 4 bundle larger than the limit.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import queue
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC = REPO_ROOT / "packaging" / "sunreeview.spec"
APP_NAME = "sunreeview"
# Guess, not a measurement: an initial value with no evidence (plan 1.14, exit check 11).
MAX_BUNDLE_MB = 250
HEALTH_DEADLINE_SECONDS = 60.0
FORBIDDEN_NAMES = ("anki", "aqt", "_rsbridge", "merge3", "git", "git.exe")
# Dev-group packages that a build from a full dev environment can drag in (uvicorn.config
# imports yaml, for one). They are not in NOTICE, so they must not be in a bundle.
DEV_ONLY_NAMES = ("_pytest", "pytest", "hypothesis", "yaml", "_yaml")
OPTIONAL_PROBED = ("tzdata", "zstandard")
EXIT_FAIL = 1
EXIT_TOO_BIG = 4


class BuildError(RuntimeError):
    pass


def run(
    cmd: list[str], *, timeout: int, env: dict[str, str] | None = None, cwd: Path | None = None
) -> float:
    """Run a command with a time limit. Returns the elapsed seconds."""
    print("+", " ".join(cmd), flush=True)
    start = time.perf_counter()
    try:
        subprocess.run(cmd, check=True, timeout=timeout, env=env, cwd=cwd)
    except subprocess.TimeoutExpired as exc:
        raise BuildError(f"timed out after {timeout}s: {cmd[0]}") from exc
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise BuildError(f"command failed: {' '.join(cmd)} ({exc})") from exc
    return time.perf_counter() - start


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def make_environment(
    venv: Path, python_version: str, extra_packages: list[str], timeout: int
) -> Path:
    """Create the build venv and install the project, the build group and the desktop extra."""
    run(["uv", "venv", "--python", python_version, str(venv)], timeout=timeout)
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)}
    run(
        [
            "uv",
            "sync",
            "--frozen",
            "--no-dev",
            "--no-editable",
            "--group",
            "build",
            "--extra",
            "desktop",
            "--python",
            python_version,
            "--project",
            str(REPO_ROOT),
        ],
        timeout=timeout,
        env=env,
    )
    python = venv_python(venv)
    if extra_packages:
        run(["uv", "pip", "install", "--python", str(python), *extra_packages], timeout=timeout)
    return python


def dir_size(path: Path) -> tuple[int, int]:
    """(bytes, file count) of a directory tree; symlinks are counted as links, not followed."""
    total = count = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                continue
            count += 1
    return total, count


def scan_bundle(bundle: Path) -> dict[str, list[str]]:
    """Find paths whose file or directory name is one that must not be bundled (LC-12)."""
    hits: list[str] = []
    dev_hits: list[str] = []
    for root, dirs, files in os.walk(bundle):
        for name in [*dirs, *files]:
            base = name.lower()
            stem = base.split(".", 1)[0] if base.endswith((".so", ".pyd", ".pyc", ".py")) else base
            relative = Path(os.path.relpath(os.path.join(root, name), bundle)).as_posix()
            if base in FORBIDDEN_NAMES or stem in FORBIDDEN_NAMES:
                hits.append(relative)
            elif base in DEV_ONLY_NAMES or stem in DEV_ONLY_NAMES:
                dev_hits.append(relative)
    present = {
        name: (bundle / name).exists() or (bundle / "_internal" / name).exists()
        for name in ("LICENSE", "NOTICE")
    }
    return {
        "forbidden": sorted(hits),
        "dev_only": sorted(dev_hits),
        "present": [k for k, v in present.items() if v],
        "missing": [k for k, v in present.items() if not v],
    }


def find_executable(bundle: Path, name: str) -> Path:
    exe = bundle / (name + (".exe" if sys.platform == "win32" else ""))
    if not exe.is_file():
        raise BuildError(f"executable not found: {exe}")
    return exe


def _read_lines(stream, lines: queue.Queue) -> None:
    for line in iter(stream.readline, ""):
        lines.put(line.rstrip("\n"))
    lines.put(None)


def start_once(
    exe: Path, data_dir: Path, deadline: float = HEALTH_DEADLINE_SECONDS
) -> dict[str, object]:
    """Start the frozen app headless, wait for ``PORT=<n>`` and ``/health`` 200, then stop it."""
    env = {**os.environ, "NO_WINDOW": "1", "SUNREEVIEW_DATA_DIR": str(data_dir)}
    started = time.perf_counter()
    proc = subprocess.Popen(
        [str(exe)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=_read_lines, args=(proc.stdout, lines), daemon=True).start()
    result: dict[str, object] = {"ok": False}
    try:
        port = None
        first_line = None
        while time.perf_counter() - started < deadline:
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                if proc.poll() is not None:
                    result["error"] = f"process exited early with {proc.returncode}"
                    return result
                continue
            if line is None:
                result["error"] = "process closed stdout before printing PORT"
                return result
            if first_line is None:
                first_line = line
            if line.startswith("PORT="):
                port = int(line.split("=", 1)[1])
                result["port_line_seconds"] = round(time.perf_counter() - started, 3)
                break
        if port is None:
            result["error"] = f"no PORT= line within {deadline}s (first line: {first_line!r})"
            return result
        result["first_line_is_port"] = first_line is not None and first_line.startswith("PORT=")
        url = f"http://127.0.0.1:{port}/health"
        while time.perf_counter() - started < deadline:
            try:
                with urllib.request.urlopen(url, timeout=2) as resp:
                    if resp.status == 200:
                        result["health_seconds"] = round(time.perf_counter() - started, 3)
                        result["ok"] = True
                        return result
            except (urllib.error.URLError, OSError):
                time.sleep(0.05)
        result["error"] = f"/health did not answer 200 within {deadline}s"
        return result
    finally:
        stop_process(proc)


def stop_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        proc.terminate()
    else:
        proc.send_signal(signal.SIGTERM)  # the server shuts down cleanly on SIGTERM
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def run_probe(exe: Path) -> dict[str, object]:
    try:
        out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60, check=False)
    except subprocess.TimeoutExpired:
        return {"error": "probe timed out"}
    for line in reversed(out.stdout.splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    return {"error": f"no JSON from probe (exit {out.returncode}): {out.stderr[-200:]}"}


def installed_optional(python: Path) -> dict[str, bool]:
    """Which of the probed optional packages the build interpreter has installed."""
    code = (
        "import importlib.util as u, json; "
        f"print(json.dumps({{n: u.find_spec(n) is not None for n in {list(OPTIONAL_PROBED)!r}}}))"
    )
    out = subprocess.run(
        [str(python), "-c", code], capture_output=True, text=True, timeout=30, check=False
    )
    try:
        return {k: bool(v) for k, v in json.loads(out.stdout).items()}
    except (json.JSONDecodeError, AttributeError):
        return {}


def pyinstaller_version(python: Path) -> str:
    out = subprocess.run(
        [str(python), "-m", "PyInstaller", "--version"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return out.stdout.strip() or "unknown"


def build(args: argparse.Namespace) -> dict[str, object]:
    # Absolute: the build runs PyInstaller with cwd=out_dir, so relative paths would break.
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, object] = {
        "platform": f"{platform.system()} {platform.machine()}",
        "max_bundle_mb_guess": MAX_BUNDLE_MB,
    }
    if args.use_current_env:
        python = Path(sys.executable)
    else:
        t = time.perf_counter()
        python = make_environment(out_dir / "venv", args.python_version, args.install, args.timeout)
        result["env_setup_seconds"] = round(time.perf_counter() - t, 1)
    probe_version = subprocess.run(
        [str(python), "-c", "import sys;print(sys.version.split()[0])"],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    result["python"] = probe_version.stdout.strip()
    result["pyinstaller"] = pyinstaller_version(python)
    result["installed"] = installed_optional(python)

    env = {**os.environ}
    notice = out_dir / "NOTICE"
    try:
        run(
            [str(python), str(REPO_ROOT / "scripts" / "gen_notice.py"), "-o", str(notice)],
            timeout=120,
        )
        env["SUNREEVIEW_NOTICE"] = str(notice)
        result["notice"] = "generated"
    except BuildError as exc:
        result["notice"] = f"not generated: {exc}"
    if args.probe:
        env["SUNREEVIEW_PACKAGING_PROBE"] = "1"

    dist, work = out_dir / "dist", out_dir / "work"
    seconds = run(
        [
            str(python),
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(dist),
            "--workpath",
            str(work),
            str(SPEC),
        ],
        timeout=args.timeout,
        env=env,
        cwd=out_dir,
    )
    result["build_seconds"] = round(seconds, 1)

    bundle = dist / APP_NAME
    size, count = dir_size(bundle)
    result["bundle_bytes"] = size
    result["bundle_mb"] = round(size / 1_000_000, 1)
    result["bundle_files"] = count
    result["scan"] = scan_bundle(bundle)

    exe = find_executable(bundle, APP_NAME)
    runs = []
    for _ in range(args.runs):
        data_dir = Path(tempfile.mkdtemp(prefix="sunreeview-data-", dir=out_dir))
        runs.append(start_once(exe, data_dir))
    result["start_runs"] = runs
    times = [r["health_seconds"] for r in runs if r.get("ok")]
    result["start_health_seconds_first"] = times[0] if times else None
    result["start_health_seconds_median"] = round(statistics.median(times), 3) if times else None

    if args.probe:
        result["probe"] = run_probe(find_executable(bundle, APP_NAME + "-probe"))
    return result


def problems(
    result: dict[str, object],
    *,
    allow_oversize: bool = False,
    require: tuple[str, ...] = (),
) -> list[str]:
    """What is wrong with a build result (empty list: it passes).

    The probe inside the bundle must find sqlite3 and the schema files. A package from
    ``OPTIONAL_PROBED`` must work in the bundle when it was installed in the build
    environment or is named in ``require``; "not in the bundle" then counts as a failure.
    """
    found: list[str] = []
    runs = result.get("start_runs", [])
    if not runs or not all(r.get("ok") for r in runs):  # type: ignore[union-attr]
        found.append("the bundle did not start and answer /health 200 in every run")
    scan = result["scan"]
    if scan["forbidden"]:  # type: ignore[index]
        found.append(f"forbidden files in the bundle: {scan['forbidden']}")  # type: ignore[index]
    if scan.get("dev_only"):  # type: ignore[union-attr]
        found.append(f"dev-only packages in the bundle: {scan['dev_only']}")  # type: ignore[index]
    if scan["missing"]:  # type: ignore[index]
        found.append(f"missing from the bundle: {scan['missing']}")  # type: ignore[index]
    probe = result.get("probe")
    if probe is None:
        if require:
            found.append(f"{', '.join(require)} required but there is no probe result")
    elif not isinstance(probe, dict) or "error" in probe:
        found.append(f"the probe failed: {probe}")
    else:
        for name in ("sqlite", "schema"):
            if (probe.get(name) or {}).get("ok") is not True:
                found.append(f"probe {name} is not ok: {probe.get(name)}")
        installed = result.get("installed") or {}
        for name in OPTIONAL_PROBED:
            needed = name in require or bool(installed.get(name))  # type: ignore[union-attr]
            if needed and (probe.get(name) or {}).get("ok") is not True:
                found.append(f"probe {name} is not ok in the bundle: {probe.get(name)}")
    if not found and float(result["bundle_mb"]) > MAX_BUNDLE_MB and not allow_oversize:  # type: ignore[arg-type]
        return [f"bundle larger than {MAX_BUNDLE_MB} MB"]
    return found


def verdict(result: dict[str, object], allow_oversize: bool, require: tuple[str, ...] = ()) -> int:
    found = problems(result, allow_oversize=allow_oversize, require=require)
    if not found:
        return 0
    if found == [f"bundle larger than {MAX_BUNDLE_MB} MB"]:
        return EXIT_TOO_BIG
    return EXIT_FAIL


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out-dir", type=Path, help="build output (default: new dir under /tmp)")
    parser.add_argument("--python-version", default="3.11", help="Python for the build venv")
    parser.add_argument(
        "--use-current-env",
        action="store_true",
        help="use this interpreter (it must have PyInstaller installed)",
    )
    parser.add_argument(
        "--install",
        action="append",
        default=[],
        metavar="PKG",
        help="extra package for the build venv, for example tzdata (repeatable)",
    )
    parser.add_argument("--probe", action="store_true", help="add the sunreeview-probe executable")
    parser.add_argument("--runs", type=int, default=3, help="headless start measurements")
    parser.add_argument("--timeout", type=int, default=600, help="seconds per build command")
    parser.add_argument(
        "--allow-oversize",
        action="store_true",
        help=f"do not fail when the bundle is larger than {MAX_BUNDLE_MB} MB",
    )
    parser.add_argument(
        "--require-tzdata",
        action="store_true",
        help="fail unless zoneinfo works from the tzdata package inside the bundle (needs --probe)",
    )
    parser.add_argument(
        "--require-zstandard",
        action="store_true",
        help="fail unless zstandard works inside the bundle (needs --probe)",
    )
    parser.add_argument("--keep", action="store_true", help="keep the output directory")
    args = parser.parse_args(argv)

    created = args.out_dir is None
    if created:
        args.out_dir = Path(
            tempfile.mkdtemp(
                prefix="sunreeview-pkg-", dir="/tmp" if os.path.isdir("/tmp") else None
            )
        )
    try:
        try:
            result = build(args)
        except BuildError as exc:
            print(f"BUILD FAILED: {exc}", file=sys.stderr)
            return EXIT_FAIL
        require = tuple(
            name
            for name, wanted in (
                ("tzdata", args.require_tzdata),
                ("zstandard", args.require_zstandard),
            )
            if wanted
        )
        result["problems"] = problems(result, allow_oversize=args.allow_oversize, require=require)
        code = verdict(result, args.allow_oversize, require)
        result["exit_code"] = code
        text = json.dumps(result, indent=2, ensure_ascii=False)
        (args.out_dir / "result.json").write_text(text, encoding="utf-8")
        print(text)
        if created and args.keep:
            print(f"kept: {args.out_dir}")
        return code
    finally:
        if created and not args.keep:
            shutil.rmtree(args.out_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
