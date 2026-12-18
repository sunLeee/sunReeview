# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for sunReeview. ONEDIR ONLY: onefile is not allowed (plan v2 R-pkg-9).

Run it through packaging/build.py (which also measures size and start time), or directly:

    pyinstaller --noconfirm --clean --distpath OUT/dist --workpath OUT/work packaging/sunreeview.spec

What it builds (always one onedir folder, ``dist/sunreeview``):
    sunreeview-cli     console executable on every platform: ``--version``, headless checks
    sunReeview         windowed executable (no console) on macOS and Windows: the one a user
                       double-clicks. Same code; on Windows stdout is None, so it logs to
                       <data folder>/logs/app.log
    sunReeview.app     macOS only, with SUNREEVIEW_BUILD_APP=1: the same folder wrapped as an
                       application bundle (Info.plist, icon, Dock). Built by ``build.py --app``.

Environment variables read here:
    SUNREEVIEW_BUILD_APP         "1" adds the macOS .app (ignored elsewhere)
    SUNREEVIEW_NOTICE            path of a generated NOTICE file to include (optional)
    SUNREEVIEW_PACKAGING_PROBE   "1" adds the sunreeview-probe executable (spike builds only)
    SUNREEVIEW_CODESIGN_IDENTITY macOS signing identity. Left unset: no signing (placeholder)

Signing and notarization are NOT done here. They are a release step that needs the owner's
approval (delegated decision 6). The identity variable above is the only hook.
"""
import os
import sys
import tomllib
from importlib.util import find_spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - SPECPATH is provided by PyInstaller
SRC = ROOT / "src"
NAME = "sunreeview"  # the onedir folder
CLI_NAME = "sunreeview-cli"
WINDOW_NAME = "sunReeview"
APP_BUNDLE_NAME = "sunReeview.app"
BUNDLE_IDENTIFIER = "app.sunreeview.desktop"  # neutral value; no person or account in it
MIN_MACOS_VERSION = "11.0"  # pywebview 6 and its pyobjc need macOS 11 or newer
ICON_DIR = ROOT / "packaging" / "icons"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
IS_MAC = sys.platform == "darwin"
IS_WINDOWS = sys.platform == "win32"

pathex = [str(SRC)] if SRC.is_dir() else []

datas = [(str(ROOT / "LICENSE"), ".")]
notice = os.environ.get("SUNREEVIEW_NOTICE")
if notice and Path(notice).is_file():
    datas.append((notice, "."))

# JSON schemas that sunreeview.events reads from Path(__file__).parent / "schema". PyInstaller
# only follows imports, so the data files are listed by hand (next to the frozen module).
for schema_file in sorted((SRC / "sunreeview" / "schema").glob("*.json")):
    datas.append((str(schema_file), "sunreeview/schema"))

# course_config.py reads course_defaults.json next to itself (the values a teacher may ship).
datas.append((str(SRC / "sunreeview" / "app" / "course_defaults.json"), "sunreeview/app"))

# The study screen is served from files next to the web modules (STATIC_DIR in
# web/study_api.py is Path(__file__).parent / "static"), so the whole folder goes into the
# bundle at the same relative place. Any new data folder of a package goes here too.
for static_file in sorted(p for p in (SRC / "sunreeview" / "web" / "static").rglob("*") if p.is_file()):
    rel = static_file.parent.relative_to(SRC)
    datas.append((str(static_file), rel.as_posix()))

# uvicorn picks its loop, protocol and lifespan classes by name at run time, so PyInstaller's
# static analysis does not see them. h11 is the HTTP implementation (no uvicorn[standard]).
# Every module of the app is listed (app, sched, render, ioport, stats, ...): the shell imports
# the local backend lazily and the readers pick modules by name.
hiddenimports = collect_submodules("uvicorn") + collect_submodules("sunreeview") + ["h11"]

# Window mode: pywebview picks its GUI backend by name at run time (pyobjc on macOS, pythonnet
# and WebView2 on Windows), so PyInstaller does not see it. Collect the package and, on a
# Mac, the pyobjc framework wrappers it uses. It is the "desktop" extra; a build without it
# still works and the app falls back to the system browser.
if find_spec("webview") is not None:
    # The Android and Qt/GTK backends are not used here and do not import on this system.
    unused_backends = tuple(f"webview.platforms.{n}" for n in ("android", "qt", "gtk", "cef"))
    hiddenimports += collect_submodules(
        "webview", filter=lambda name: not name.startswith(unused_backends)
    )
    datas += collect_data_files("webview")  # its JavaScript bridge files
    if IS_MAC:
        for framework in ("objc", "Foundation", "AppKit", "WebKit", "Quartz", "Security"):
            hiddenimports += collect_submodules(framework)
        hiddenimports += ["UniformTypeIdentifiers"] if find_spec("UniformTypeIdentifiers") else []
        # SIGINT and SIGTERM end the window app through PyObjC Mach signals (shell.py).
        hiddenimports += ["PyObjCTools.MachSignals"] if find_spec("PyObjCTools") else []
    if IS_WINDOWS:
        hiddenimports += collect_submodules("clr_loader") + ["clr"]
        datas += collect_data_files("pythonnet") + collect_data_files("clr_loader")

# Windows has no system time zone database: bundle the tzdata package where it is installed.
if find_spec("tzdata") is not None:
    datas += collect_data_files("tzdata")
    hiddenimports.append("tzdata")

# V18 .apkg support needs zstandard on Python 3.11 (plan S3). Bundle it when installed.
if find_spec("zstandard") is not None:
    hiddenimports.append("zstandard")

# The oracle packages must never reach a bundle (plan LC-12, 6.6).
excludes = ["anki", "aqt", "_rsbridge", "merge3", "tkinter"]
# Dev-group packages: a build from a full dev environment would pull them in (uvicorn.config
# imports yaml). They are not in NOTICE. build.py fails the build when one is in the bundle.
excludes += ["pytest", "_pytest", "hypothesis", "yaml", "_yaml"]

codesign_identity = os.environ.get("SUNREEVIEW_CODESIGN_IDENTITY") or None


def analysis(script, extra_hidden=()):
    return Analysis(
        [str(script)],
        pathex=pathex,
        binaries=[],
        datas=datas,
        hiddenimports=hiddenimports + list(extra_hidden),
        hookspath=[],
        runtime_hooks=[],
        excludes=excludes,
        noarchive=False,
    )


def executable(name, a, pyz, *, console=True, icon=None):
    # exclude_binaries=True is what makes this a onedir build (a COLLECT follows).
    return EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=name,
        debug=False,
        strip=False,
        upx=False,
        console=console,
        icon=icon,
        codesign_identity=codesign_identity,
        entitlements_file=None,
    )


main_a = analysis(ROOT / "packaging" / "entry.py")
main_pyz = PYZ(main_a.pure)
# The console executable is first on Linux and the CI check target everywhere. Both
# executables share the analysis, so the bundle holds the code once.
cli_exe = executable(CLI_NAME, main_a, main_pyz)
collect_args = []
if IS_MAC or IS_WINDOWS:
    window_icon = ICON_DIR / ("sunReeview.icns" if IS_MAC else "sunReeview.ico")
    window_exe = executable(
        WINDOW_NAME,
        main_a,
        main_pyz,
        console=False,
        icon=str(window_icon) if window_icon.is_file() else None,
    )
    # The first executable is the one the .app starts (CFBundleExecutable).
    collect_args += [window_exe]
collect_args += [cli_exe, main_a.binaries, main_a.datas]

if os.environ.get("SUNREEVIEW_PACKAGING_PROBE") == "1":
    probe_a = analysis(ROOT / "packaging" / "probe_entry.py")
    probe_exe = executable(NAME + "-probe", probe_a, PYZ(probe_a.pure))
    collect_args += [probe_exe, probe_a.binaries, probe_a.datas]

coll = COLLECT(*collect_args, strip=False, upx=False, name=NAME)

if IS_MAC and os.environ.get("SUNREEVIEW_BUILD_APP") == "1":
    app = BUNDLE(
        coll,
        name=APP_BUNDLE_NAME,
        icon=str(ICON_DIR / "sunReeview.icns"),
        bundle_identifier=BUNDLE_IDENTIFIER,
        version=VERSION,
        info_plist={
            "CFBundleName": WINDOW_NAME,
            "CFBundleDisplayName": WINDOW_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": MIN_MACOS_VERSION,
            "NSHighResolutionCapable": True,
            # PyInstaller's default is True, which hides the Dock icon and the window.
            "LSBackgroundOnly": False,
            "LSApplicationCategoryType": "public.app-category.education",
        },
    )
