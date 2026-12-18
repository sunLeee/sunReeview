"""Scenarios for the installers: the release workflow and Inno Setup script by structure,
and a real disk image round trip on macOS.

The workflow and the Windows installer cannot run here, so the first test reads their text.
PyYAML is not an app dependency (run with ``uv run --with pyyaml``); that test skips without it.
"""

from __future__ import annotations

import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MAKE_DMG = REPO_ROOT / "packaging" / "make_dmg.py"
ISS = REPO_ROOT / "packaging" / "windows" / "sunReeview.iss"
WINDOWS_DIR = REPO_ROOT / "packaging" / "windows"
RELEASE = REPO_ROOT / ".github" / "workflows" / "release.yml"
PACKAGING = REPO_ROOT / ".github" / "workflows" / "packaging.yml"
GUID = r"\{\{[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}\}"


def test_release_workflow_and_iss_make_four_named_per_user_installers() -> None:
    """Four installer names, per-user install, fixed AppId, a verify step, no secrets."""
    yaml = pytest.importorskip("yaml")
    raw = RELEASE.read_text(encoding="utf-8")
    jobs = yaml.safe_load(raw)["jobs"]
    iss = ISS.read_text(encoding="utf-8")
    verify = (WINDOWS_DIR / "verify_installer.ps1").read_text(encoding="utf-8")

    # Names: two dmg (arm64 on macos-latest, x64 on the Intel runner), one Setup.exe.
    matrix = {e["os"]: e for e in jobs["bundle"]["strategy"]["matrix"]["include"]}
    assert matrix["macos-latest"]["dmg_arch"] == "arm64"
    assert matrix["macos-15-intel"]["dmg_arch"] == "x64"
    assert "sunReeview-${VERSION}-mac-${DMG_ARCH}.dmg" in raw
    assert "OutputBaseFilename=sunReeview-Setup-{#MyAppVersion}-win-x64" in iss
    assert "sunReeview-Setup-$env:VERSION-win-x64.exe" in raw

    # Installers are uploaded as installer-* and reach SHA256SUMS and the draft release.
    uploads = [s for s in jobs["bundle"]["steps"] if "installer-" in str(s.get("with", {}))]
    assert uploads and uploads[0]["with"]["name"] == "installer-${{ matrix.label }}"
    downloads = [s["with"].get("pattern") for s in jobs["checksums"]["steps"] if "with" in s]
    assert "installer-*" in downloads
    assert jobs["release"]["needs"] == "checksums"

    # Per-user install, no admin rights, a fixed AppId so an update installs over the old one.
    assert re.search(r"^PrivilegesRequired=lowest$", iss, re.MULTILINE)
    assert r"DefaultDirName={localappdata}\Programs\sunReeview" in iss
    assert re.search(rf"^AppId={GUID}$", iss, re.MULTILINE)
    assert "/DMyAppVersion" in iss and 'Name: "english"' in iss and "Korean.isl" in iss
    assert "sunReeview.ico" in iss and "{autoprograms}" in iss and "CloseApplications=yes" in iss

    # The Windows job installs silently, runs the installed cli and checks the uninstall.
    win_runs = " ".join(
        str(s.get("run", "")) for s in jobs["bundle"]["steps"] if "Windows" in str(s.get("if", ""))
    )
    assert "build_installer.ps1" in win_runs and "verify_installer.ps1" in win_runs
    for needle in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=", "unins000.exe"):
        assert needle in verify
    assert "sunreeview-cli.exe" in verify and "--version" in verify and "smoke_bundle" in verify

    # No repository secret anywhere in the installer path.
    texts = [raw, PACKAGING.read_text(encoding="utf-8"), iss, verify]
    texts.append((WINDOWS_DIR / "build_installer.ps1").read_text(encoding="utf-8"))
    assert not any("secrets." in text for text in texts)


@pytest.mark.skipif(sys.platform != "darwin", reason="hdiutil and codesign are macOS tools")
def test_make_dmg_holds_a_signed_app_and_an_applications_link(tmp_path: Path) -> None:
    """A disk image of a signed app mounts with the app and the link; an unsigned app is refused."""
    app = tmp_path / "sunReeview.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    script = app / "Contents" / "MacOS" / "sunReeview"
    script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    script.chmod(0o755)
    with (app / "Contents" / "Info.plist").open("wb") as handle:
        plistlib.dump({"CFBundleExecutable": "sunReeview", "CFBundleIdentifier": "t.t"}, handle)

    def make(out: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(MAKE_DMG), str(app), str(out)],
            capture_output=True,
            text=True,
            timeout=300,
        )

    unsigned = make(tmp_path / "unsigned.dmg")
    assert unsigned.returncode == 1 and "codesign" in unsigned.stderr

    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True, timeout=120)
    dmg = tmp_path / "sunReeview-0.0.0-mac-test.dmg"
    signed = make(dmg)
    assert signed.returncode == 0, signed.stderr

    mount = tmp_path / "mnt"
    mount.mkdir()
    subprocess.run(
        ["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", str(mount), str(dmg)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    try:
        names = sorted(p.name for p in mount.iterdir())
        assert names == ["Applications", "sunReeview.app"]
        assert (mount / "Applications").is_symlink()
    finally:
        subprocess.run(["hdiutil", "detach", str(mount)], check=True, capture_output=True)
