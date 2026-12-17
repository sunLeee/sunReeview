"""Scenario lane 'latex': the vendored KaTeX files are the ones the manifest names, and the
optional TeX image path is safe and skips cleanly when TeX is not installed.

L3 runs the real license gate. L4 runs the image path (with TeX if present, without it not).
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from sunreeview.render import latex

ROOT = Path(__file__).resolve().parents[2]
KATEX = ROOT / "src" / "sunreeview" / "web" / "static" / "vendor" / "katex"
CONTRACT_FILES = (
    "katex.min.js",
    "katex.min.css",
    "contrib/auto-render.min.js",
    "contrib/mhchem.min.js",
    "LICENSE",
)


def test_l3_katex_files_match_the_manifest_and_the_license_gate_passes() -> None:
    manifest = tomllib.loads((ROOT / "third_party" / "vendor.toml").read_text(encoding="utf-8"))
    entries = {e["path"]: e for e in manifest["vendor"]}
    on_disk = sorted(p for p in KATEX.rglob("*") if p.is_file())
    assert {p.relative_to(ROOT).as_posix() for p in on_disk} == set(entries)
    for path in on_disk:
        entry = entries[path.relative_to(ROOT).as_posix()]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], path.name
        assert entry["spdx"] == ("OFL-1.1" if path.suffix == ".woff2" else "MIT")
    for name in CONTRACT_FILES:
        assert (KATEX / name).is_file(), name
    assert len(list((KATEX / "fonts").glob("*.woff2"))) >= 15
    assert not list(KATEX.rglob("*.ttf")) and not list(KATEX.rglob("*.woff"))
    assert (ROOT / "src/sunreeview/web/static/mathrender.js").is_file()

    done = subprocess.run(  # noqa: S603
        [sys.executable, str(ROOT / "scripts" / "check_licenses.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-800:] + done.stderr[-400:]
    assert "RESULT: pass" in done.stdout


def test_l4_image_path_refuses_unsafe_tex_and_makes_a_png_when_tex_exists(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    for tex in ("\\write18{id}", "\\input{/etc/passwd}", "x^^5cwrite", "\\usepackage{tikz}"):
        assert latex.make_image(tex, media) is None
    assert not media.exists()  # nothing was run and nothing was written

    text = "a [$]x^2[/$] b"
    result = latex.render_images(text, media)
    if not latex.tools_available():
        assert result.text == text  # no TeX here: the text is left for KaTeX
        pytest.skip("latex and dvipng are not installed")
    assert shutil.which("latex") and shutil.which("dvipng")
    name = latex.image_name("$x^2$")
    assert f'<img class="latex" alt="$x^2$" src="{name}">' in result.text
    assert (media / name).read_bytes().startswith(b"\x89PNG")
    again = latex.render_images(text, media)  # cached: same result, no new file
    assert again.text == result.text and len(list(media.iterdir())) == 1
