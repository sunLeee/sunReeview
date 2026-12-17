"""Tests for scripts/gen_notice.py and NOTICE.template."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _tree(tmp_path: Path, deps: list[str], vendor: str = "vendor = []\n") -> Path:
    root = tmp_path / "repo"
    (root / "third_party").mkdir(parents=True)
    quoted = ", ".join(f'"{d}"' for d in deps)
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "demo"\nversion = "9.9.9"\ndependencies = [{quoted}]\n',
        encoding="utf-8",
    )
    (root / "third_party" / "vendor.toml").write_text(vendor, encoding="utf-8")
    (root / "third_party" / "ported.toml").write_text(
        'anki_commit = "abc1234"\nported = []\n', encoding="utf-8"
    )
    (root / "NOTICE.template").write_text(
        (REPO_ROOT / "NOTICE.template").read_text(encoding="utf-8"), encoding="utf-8"
    )
    return root


def test_template_placeholders_are_all_known(gen_notice) -> None:
    template = (REPO_ROOT / "NOTICE.template").read_text(encoding="utf-8")
    names = set(re.findall(r"@@([A-Z_]+)@@", template))
    assert names == {"VERSION", "ANKI_COMMIT", "PORTED", "DEPENDENCIES", "VENDOR", "SOURCE_URL"}


def test_real_notice_generates_with_no_placeholders_left(gen_notice) -> None:
    text, ok = gen_notice.generate(REPO_ROOT, include_texts=False)
    assert ok
    assert "@@" not in text
    assert "starlette" in text.lower()
    assert "Anki Software, LLC and contributors" in text
    assert "commit d0d3522" in text
    assert text.endswith("\n") and "\r" not in text


def test_generation_is_deterministic(gen_notice) -> None:
    first, _ = gen_notice.generate(REPO_ROOT)
    second, _ = gen_notice.generate(REPO_ROOT)
    assert first == second


def test_empty_project_notice(gen_notice, tmp_path: Path) -> None:
    text, ok = gen_notice.generate(_tree(tmp_path, []))
    assert ok
    assert "sunReeview 9.9.9" in text
    assert "commit abc1234" in text
    assert "싣는 서드파티 의존성이 없습니다." in text
    assert "vendor한 파일이 없습니다." in text
    assert "아직 Anki에서 포팅한 파일이 없습니다." in text


def test_vendor_entries_are_listed(gen_notice, tmp_path: Path) -> None:
    root = _tree(tmp_path, [])
    data = b"data"
    (root / "third_party" / "lib.js").write_bytes(data)
    import hashlib

    digest = hashlib.sha256(data).hexdigest()
    (root / "third_party" / "vendor.toml").write_text(
        f'[[vendor]]\nname = "lib"\nversion = "2.0"\nspdx = "MIT"\n'
        f'url = "https://example.invalid/lib"\nsha256 = "{digest}"\n'
        f'path = "third_party/lib.js"\n',
        encoding="utf-8",
    )
    text, ok = gen_notice.generate(root)
    assert ok
    assert "lib 2.0 (MIT): third_party/lib.js" in text
    assert digest in text


def test_unidentified_license_marks_unconfirmed_and_fails(
    gen_notice, tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    info = site / "fakegpl-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: fakegpl\nVersion: 1.0\nLicense-Expression: GPL-2.0-only\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(site))
    text, ok = gen_notice.generate(_tree(tmp_path, ["fakegpl"]))
    assert not ok
    assert "미확인" in text


def test_check_mode(gen_notice, tmp_path: Path) -> None:
    root = _tree(tmp_path, [])
    out = tmp_path / "NOTICE"
    assert gen_notice.main(["--root", str(root), "-o", str(out)]) == 0
    assert gen_notice.main(["--root", str(root), "--check", str(out)]) == 0
    out.write_text("stale\n", encoding="utf-8")
    assert gen_notice.main(["--root", str(root), "--check", str(out)]) == 1


def test_license_texts_are_included_when_asked(gen_notice) -> None:
    with_texts, _ = gen_notice.generate(REPO_ROOT, include_texts=True)
    without, _ = gen_notice.generate(REPO_ROOT, include_texts=False)
    assert len(with_texts) > len(without)
