#!/usr/bin/env python3
"""Generate the NOTICE file from NOTICE.template (plan v2 section 6.4, LC-03).

Inputs: the shipped dependencies of the current environment (same closure and license reader
as ``scripts/check_licenses.py``), ``third_party/vendor.toml`` and ``third_party/ported.toml``.
The output is deterministic (no timestamps, sorted sections).

A dependency whose license cannot be identified is written as "미확인" and the script exits
with status 1, as the plan requires. ``--check FILE`` compares the generated text with FILE.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_URL_FALLBACK = "(소스 링크는 릴리스 때 정합니다. 릴리스에 붙는 소스 아카이브를 봅니다)"
_LICENSE_FILE_RE = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE)[^/]*$", re.IGNORECASE)


def _load_check_licenses():
    path = Path(__file__).resolve().parent / "check_licenses.py"
    spec = importlib.util.spec_from_file_location("check_licenses", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("check_licenses", module)
    spec.loader.exec_module(module)
    return module


cl = _load_check_licenses()


def project_version(root: Path) -> str:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["version"]


def project_source_url(root: Path) -> str:
    """``[project.urls]`` Source (or Repository) if pyproject has one, else a stand-in."""
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    urls = {k.lower(): v for k, v in data["project"].get("urls", {}).items()}
    return urls.get("source") or urls.get("repository") or SOURCE_URL_FALLBACK


def render_ported(root: Path) -> tuple[str, str]:
    """Return the porting table text and the Anki commit."""
    path = root / "third_party" / "ported.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    commit = str(data.get("anki_commit", "unknown"))
    entries = data.get("ported", [])
    if not entries:
        return "아직 Anki에서 포팅한 파일이 없습니다.", commit
    lines = []
    for entry in sorted(entries, key=lambda e: e["module"]):
        files = ", ".join(entry.get("anki_files", []))
        lines.append(f"- {entry['module']}  <-  {files}  (commit {commit})")
    return "\n".join(lines), commit


def _license_files(name: str) -> list[tuple[str, str]]:
    """(relative path, text) of license-like files shipped in a distribution."""
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return []
    found: list[tuple[str, str]] = []
    for file in dist.files or []:
        posix = file.as_posix()
        if _LICENSE_FILE_RE.search(posix):
            try:
                text = Path(str(dist.locate_file(file))).read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError):
                continue
            found.append((posix, text))
    return sorted(found)


def render_dependencies(root: Path, platform: str | None, include_texts: bool) -> tuple[str, bool]:
    report = cl.shipped_closure(root / "pyproject.toml", platform)
    blocks: list[str] = []
    ok = not report.errors
    for pkg in report.packages:
        if pkg.ok:
            chosen = pkg.chosen[0] if len(pkg.chosen) == 1 else " AND ".join(pkg.chosen)
            head = f"{pkg.name} {pkg.version}\n  라이선스: {chosen}"
            if pkg.expression and pkg.expression != chosen:
                head += f"  (식: {pkg.expression})"
        else:
            ok = False
            head = f"{pkg.name} {pkg.version}\n  라이선스: 미확인 ({pkg.reason})"
        files = _license_files(pkg.name)
        if files:
            head += "\n  라이선스 파일: " + ", ".join(path for path, _ in files)
        blocks.append(head)
        if include_texts:
            for path, text in files:
                body = "\n".join("    " + line if line else "" for line in text.splitlines())
                blocks.append(f"  --- {path} ---\n{body}")
    if not blocks:
        blocks.append("싣는 서드파티 의존성이 없습니다.")
    for line in report.errors:
        blocks.append(f"미확인: {line}")
    return "\n\n".join(blocks), ok


def render_vendor(root: Path) -> tuple[str, bool]:
    entries = cl.load_vendor_manifest(root / "third_party" / "vendor.toml")
    problems = cl.check_vendor(root)
    if not entries:
        text = "vendor한 파일이 없습니다."
    else:
        lines = []
        for e in sorted(entries, key=lambda e: e["path"]):
            lines.append(
                f"- {e['name']} {e['version']} ({e['spdx']}): {e['path']}\n"
                f"  출처: {e['url']}\n  sha256: {e['sha256']}"
            )
        text = "\n".join(lines)
    return text, not problems


def generate(
    root: Path, platform: str | None = None, include_texts: bool = True
) -> tuple[str, bool]:
    template = (root / "NOTICE.template").read_text(encoding="utf-8")
    ported, commit = render_ported(root)
    deps, deps_ok = render_dependencies(root, platform, include_texts)
    vendor, vendor_ok = render_vendor(root)
    values = {
        "VERSION": project_version(root),
        "ANKI_COMMIT": commit,
        "PORTED": ported,
        "DEPENDENCIES": deps,
        "VENDOR": vendor,
        "SOURCE_URL": project_source_url(root),
    }
    text = template
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    leftover = re.findall(r"@@[A-Z_]+@@", text)
    if leftover:
        raise SystemExit(f"NOTICE.template has unknown placeholders: {sorted(set(leftover))}")
    return text.rstrip() + "\n", deps_ok and vendor_ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("-o", "--output", type=Path, help="write here instead of stdout")
    parser.add_argument("--check", type=Path, help="fail if this file differs from the output")
    parser.add_argument("--platform", choices=["win32", "linux", "darwin"])
    parser.add_argument("--no-texts", action="store_true", help="omit license file texts")
    args = parser.parse_args(argv)
    text, ok = generate(args.root.resolve(), args.platform, not args.no_texts)
    if args.check is not None:
        current = args.check.read_text(encoding="utf-8") if args.check.exists() else None
        if current != text:
            print(
                f"{args.check} is out of date; regenerate with scripts/gen_notice.py",
                file=sys.stderr,
            )
            return 1
    elif args.output is not None:
        args.output.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    if not ok:
        print("NOTICE has unidentified licenses or vendor problems", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
