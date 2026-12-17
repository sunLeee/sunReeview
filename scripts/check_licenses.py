#!/usr/bin/env python3
"""License gate (plan v2 section 6.3 LC-08/LC-09, section 6.5; Phase 1 exit check 7).

Two checks, both must pass:

1. Dependency licenses. Walk the shipped dependency closure (``[project] dependencies`` and
   every optional extra, but not dependency groups such as dev, build and oracle) through the
   metadata of the packages installed in the current environment. Read each license from
   ``License-Expression``, then ``License``, then the trove classifiers. A package passes when
   its expression is satisfied by the allow list; ``A OR B`` needs one side, ``A AND B`` needs
   both. A license that cannot be identified fails (it is never guessed).
2. Vendored files. Every file under ``third_party/`` (other than the manifest itself) and every
   ``vendor/`` directory under ``src/`` must be listed in ``third_party/vendor.toml`` with name,
   version, SPDX id, source URL and sha256, and the hash must match.

Run it in an environment made for the shipped set, for example
``uv run --no-dev --extra desktop python scripts/check_licenses.py`` (the project's own ``uv run``
also works; extra packages that are installed but not shipped are simply not visited).

The allow list is the one in plan section 6.5 and is a proposal; additions need the answer to
the legal question that motivates them (decision 11), not a quiet edit here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# SPDX ids permitted for shipped dependencies and vendored files (plan 6.5). GPL-family and
# MPL licenses are deliberately absent: they need a compatibility note from decision 11 first.
ALLOWED_SPDX: frozenset[str] = frozenset(
    {
        "MIT",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "Apache-2.0",
        "PSF-2.0",
        "Unlicense",
        # Added 2026-12-17 for cffi (a Windows-only pywebview dependency). MIT-0 is MIT without
        # the attribution condition. The owner chose to proceed without a legal review.
        "MIT-0",
        # Added 2026-12-17 for the KaTeX math fonts (vendored woff2 files). OFL-1.1 lets a font
        # be bundled and redistributed with software if the notice stays and the font is not
        # sold alone. The owner chose to proceed without a legal review, as for MIT-0.
        "OFL-1.1",
    }
)

# Packages whose metadata carries no license field. Each entry is checked by hand against the
# upstream LICENSE file and is used only when the metadata gives nothing.
# Keys are canonical names (see _canonical). Values are (SPDX id, evidence).
MANUAL_LICENSES: dict[str, tuple[str, str]] = {
    "clr-loader": (
        "MIT",
        "upstream LICENSE (github.com/pythonnet/clr-loader) read 2026-12-17; "
        "PyPI metadata 0.3.1 has license_files only",
    ),
}

# Free-form license strings seen in package metadata, mapped to SPDX ids. Keys are compared
# after lower-casing and collapsing whitespace.
_ALIASES: dict[str, str] = {
    "mit": "MIT",
    "mit license": "MIT",
    "expat": "MIT",
    "bsd-2-clause": "BSD-2-Clause",
    "bsd 2-clause": "BSD-2-Clause",
    "bsd 2-clause license": "BSD-2-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "bsd 3-clause license": "BSD-3-Clause",
    "new bsd": "BSD-3-Clause",
    "bsd": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "isc": "ISC",
    "isc license": "ISC",
    "apache-2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "psf-2.0": "PSF-2.0",
    "psf": "PSF-2.0",
    "python software foundation license": "PSF-2.0",
    "mit-0": "MIT-0",
    "ofl-1.1": "OFL-1.1",
    "sil open font license 1.1": "OFL-1.1",
    "unlicense": "Unlicense",
    "the unlicense": "Unlicense",
    "the unlicense (unlicense)": "Unlicense",
    "mpl-2.0": "MPL-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "gpl-2.0-or-later": "GPL-2.0-or-later",
    "gpl-3.0-or-later": "GPL-3.0-or-later",
    "lgpl-3.0-or-later": "LGPL-3.0-or-later",
    "agpl-3.0-or-later": "AGPL-3.0-or-later",
}

_CLASSIFIER_PREFIX = "License :: "
# A bare "BSD License" classifier does not say which BSD; accepted as in plan 6.5 (Jinja2 row)
# only when no better field exists, and reported as inferred.
_INFERRED_NOTE = "inferred from classifier"

_TOKEN_RE = re.compile(r"\(|\)|[^\s()]+")


def normalize_license(text: str) -> str | None:
    """Map one license name to an SPDX id, or None when it is not recognised."""
    key = " ".join(text.split()).lower()
    if key in _ALIASES:
        return _ALIASES[key]
    # Already an SPDX-shaped id (for example "LGPL-2.1-only"): keep it so the report is exact.
    if re.fullmatch(r"[A-Za-z0-9.+-]+", text.strip()) and "-" in text:
        return text.strip()
    return None


class ExpressionError(ValueError):
    """The license expression could not be parsed."""


def evaluate_expression(
    expr: str, allowed: frozenset[str] = ALLOWED_SPDX
) -> tuple[bool, list[str]]:
    """Evaluate an SPDX-like expression against the allow list.

    Returns ``(ok, chosen)``: ``chosen`` lists the ids that carried the decision (for ``A OR B``
    the allowed side, for ``A AND B`` both sides). Unknown names count as not allowed.
    ``X WITH exception`` is judged on ``X`` alone, which is conservative for permissive ids.
    """
    tokens = _TOKEN_RE.findall(expr)
    if not tokens:
        raise ExpressionError("empty license expression")
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> str:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def parse_or() -> tuple[bool, list[str]]:
        ok, chosen = parse_and()
        while (peek() or "").upper() == "OR":
            take()
            ok2, chosen2 = parse_and()
            if ok and ok2:
                continue  # keep the first allowed side (plan: choose and record one)
            if ok2:
                ok, chosen = ok2, chosen2
            elif not ok:
                chosen = chosen + chosen2
        return ok, chosen

    def parse_and() -> tuple[bool, list[str]]:
        ok, chosen = parse_atom()
        while (peek() or "").upper() == "AND":
            take()
            ok2, chosen2 = parse_atom()
            ok = ok and ok2
            chosen = chosen + chosen2
        return ok, chosen

    def parse_atom() -> tuple[bool, list[str]]:
        tok = peek()
        if tok is None:
            raise ExpressionError(f"unexpected end of expression: {expr!r}")
        if tok == "(":
            take()
            result = parse_or()
            if peek() != ")":
                raise ExpressionError(f"missing ')' in {expr!r}")
            take()
            return result
        if tok in (")",) or tok.upper() in ("AND", "OR", "WITH"):
            raise ExpressionError(f"unexpected {tok!r} in {expr!r}")
        take()
        if (peek() or "").upper() == "WITH":
            take()
            if peek() is None:
                raise ExpressionError(f"missing exception after WITH in {expr!r}")
            take()
        spdx = normalize_license(tok) or tok
        return spdx in allowed, [spdx]

    result = parse_or()
    if pos != len(tokens):
        raise ExpressionError(f"trailing text in {expr!r}")
    return result


@dataclass
class LicenseInfo:
    expression: str | None
    source: str  # which metadata field gave it


def read_license(dist: metadata.Distribution) -> LicenseInfo:
    """Read a package license from ``License-Expression``, ``License``, then classifiers."""
    meta = dist.metadata
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return LicenseInfo(expr, "License-Expression")
    lic = (meta.get("License") or "").strip()
    if lic and lic.upper() != "UNKNOWN":
        # Old packages may hold the whole license text; the first line is the name then.
        first = lic.splitlines()[0].strip()
        if "\n" not in lic or normalize_license(first):
            candidate = first if "\n" in lic else lic
            if normalize_license(candidate):
                return LicenseInfo(normalize_license(candidate), "License")
        if "\n" not in lic:
            return LicenseInfo(lic, "License")
        return LicenseInfo(first, "License (first line)")
    found: list[str] = []
    for classifier in meta.get_all("Classifier") or []:
        if classifier.startswith(_CLASSIFIER_PREFIX):
            name = classifier.rsplit("::", 1)[-1].strip()
            if name and name not in ("OSI Approved",):
                found.append(normalize_license(name) or name)
    if found:
        unique = list(dict.fromkeys(found))
        # Several classifiers usually mean "this OR that"; one means the license itself.
        return LicenseInfo(" OR ".join(unique), f"Classifier ({_INFERRED_NOTE})")
    return LicenseInfo(None, "none")


@dataclass
class PackageResult:
    name: str
    version: str
    expression: str | None
    source: str
    ok: bool
    chosen: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class DependencyReport:
    packages: list[PackageResult] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def shipped_closure(
    pyproject: Path,
    platform: str | None = None,
) -> DependencyReport:
    """Collect and judge the shipped dependency closure for ``pyproject``.

    ``platform`` (``win32``, ``linux``, ``darwin``) evaluates environment markers as if on that
    platform. Packages that are then not installed here are warnings, not errors, because
    their metadata cannot be read on this machine.
    """
    try:
        from packaging.markers import default_environment
        from packaging.requirements import Requirement
    except ImportError as exc:  # pragma: no cover - packaging ships with pytest and pip
        raise SystemExit(f"the 'packaging' module is required: {exc}") from exc

    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    project = data.get("project", {})
    base = list(project.get("dependencies", []))
    extras_table: dict[str, list[str]] = project.get("optional-dependencies", {})

    env = dict(default_environment())
    if platform:
        env["sys_platform"] = platform
        env["platform_system"] = {"win32": "Windows", "linux": "Linux", "darwin": "Darwin"}.get(
            platform, env["platform_system"]
        )
    simulated = platform is not None and platform != sys.platform

    report = DependencyReport()
    seen: dict[str, PackageResult] = {}
    queue: list[tuple[str, frozenset[str], bool, str]] = []  # (requirement, extras, optional, from)

    for text in base:
        queue.append((text, frozenset(), False, "[project].dependencies"))
    for extra, reqs in sorted(extras_table.items()):
        for text in reqs:
            queue.append((text, frozenset(), True, f"extra '{extra}'"))

    while queue:
        text, parent_extras, optional, origin = queue.pop(0)
        req = Requirement(text)
        if req.marker is not None and not any(
            req.marker.evaluate({**env, "extra": e}) for e in (parent_extras or {""})
        ):
            report.skipped.append(f"{req.name} (marker: {req.marker}) from {origin}")
            continue
        key = _canonical(req.name)
        if key in seen:
            continue
        try:
            dist = metadata.distribution(req.name)
        except metadata.PackageNotFoundError:
            message = f"{req.name} is not installed here (needed by {origin})"
            if optional or simulated:
                report.warnings.append(message + "; its license was not checked")
            else:
                report.errors.append(message + "; run uv sync")
            continue
        info = read_license(dist)
        manual = MANUAL_LICENSES.get(_canonical(dist.metadata["Name"] or req.name))
        if info.expression is None and manual is not None:
            info = LicenseInfo(manual[0], f"manual: {manual[1]}")
        result = _judge(dist.metadata["Name"] or req.name, dist.version, info)
        seen[key] = result
        report.packages.append(result)
        for sub in dist.requires or []:
            queue.append((sub, frozenset(req.extras), optional, f"{result.name} {result.version}"))
    report.packages.sort(key=lambda p: p.name.lower())
    return report


def _judge(name: str, version: str, info: LicenseInfo) -> PackageResult:
    if info.expression is None:
        return PackageResult(name, version, None, info.source, False, reason="license not found")
    try:
        ok, chosen = evaluate_expression(info.expression)
    except ExpressionError as exc:
        return PackageResult(name, version, info.expression, info.source, False, reason=str(exc))
    reason = "" if ok else "not in the allow list: " + ", ".join(chosen)
    return PackageResult(name, version, info.expression, info.source, ok, chosen, reason)


# ---------------------------------------------------------------------------- vendor manifest

VENDOR_FIELDS = ("name", "version", "spdx", "url", "sha256", "path")
# Files in third_party/ that are bookkeeping, not vendored code.
_THIRD_PARTY_META = frozenset({"vendor.toml", "ported.toml", "README.md", ".gitkeep"})


def load_vendor_manifest(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    entries = data.get("vendor", [])
    if not isinstance(entries, list):
        raise ValueError("vendor.toml: 'vendor' must be an array of tables")
    return entries


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def vendor_candidates(root: Path) -> list[Path]:
    """Files that count as vendored code and therefore must be listed in the manifest."""
    found: list[Path] = []
    third = root / "third_party"
    if third.is_dir():
        for p in third.rglob("*"):
            if p.is_file() and p.name not in _THIRD_PARTY_META and "__pycache__" not in p.parts:
                found.append(p)
    src = root / "src"
    if src.is_dir():
        for vendor_dir in src.rglob("vendor"):
            if vendor_dir.is_dir():
                found.extend(
                    p for p in vendor_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                )
    return sorted(set(found))


def check_vendor(root: Path) -> list[str]:
    """Return vendor problems (empty list means pass)."""
    problems: list[str] = []
    manifest = root / "third_party" / "vendor.toml"
    try:
        entries = load_vendor_manifest(manifest)
    except (ValueError, tomllib.TOMLDecodeError) as exc:
        return [f"{manifest}: {exc}"]

    listed: set[str] = set()
    for i, entry in enumerate(entries):
        label = entry.get("path", f"entry #{i + 1}")
        missing = [f for f in VENDOR_FIELDS if not str(entry.get(f, "")).strip()]
        if missing:
            problems.append(f"vendor.toml: {label}: missing field(s) {', '.join(missing)}")
            continue
        rel = Path(entry["path"])
        if rel.is_absolute() or ".." in rel.parts:
            problems.append(f"vendor.toml: {label}: path must be relative inside the repo")
            continue
        if rel.parts[:1] in (("anki",), ("aqt",)) or {"anki", "aqt"} & set(rel.parts):
            problems.append(f"vendor.toml: {label}: anki/aqt code must not be vendored (6.6)")
        listed.add(rel.as_posix())
        target = root / rel
        if not target.is_file():
            problems.append(f"vendor.toml: {label}: file does not exist")
        elif sha256_of(target) != entry["sha256"].lower():
            problems.append(f"vendor.toml: {label}: sha256 does not match the file")
        try:
            ok, chosen = evaluate_expression(entry["spdx"])
        except ExpressionError as exc:
            problems.append(f"vendor.toml: {label}: bad spdx ({exc})")
        else:
            if not ok:
                problems.append(f"vendor.toml: {label}: spdx not allowed: {', '.join(chosen)}")

    for path in vendor_candidates(root):
        rel = path.relative_to(root).as_posix()
        if rel not in listed:
            problems.append(f"vendored file not listed in vendor.toml: {rel}")
    return problems


# ------------------------------------------------------------------------------------ CLI


def run(root: Path, platform: str | None, strict: bool) -> tuple[int, dict]:
    report = shipped_closure(root / "pyproject.toml", platform)
    vendor_problems = check_vendor(root)
    dep_failures = [p for p in report.packages if not p.ok]
    failed = bool(dep_failures or report.errors or vendor_problems)
    if strict and report.warnings:
        failed = True
    summary = {
        "ok": not failed,
        "packages": [p.__dict__ for p in report.packages],
        "skipped": report.skipped,
        "warnings": report.warnings,
        "errors": report.errors,
        "vendor_problems": vendor_problems,
    }
    return (1 if failed else 0), summary


def print_report(summary: dict) -> None:
    print("Shipped dependency licenses")
    for p in summary["packages"]:
        mark = "ok  " if p["ok"] else "FAIL"
        expr = p["expression"] or "(none)"
        extra = f"  <- {p['reason']}" if p["reason"] else ""
        print(f"  {mark} {p['name']} {p['version']}: {expr} [{p['source']}]{extra}")
    for line in summary["skipped"]:
        if "extra ==" not in line:  # optional extras of dependencies are not shipped
            print(f"  skip {line}")
    for line in summary["warnings"]:
        print(f"  WARN {line}")
    for line in summary["errors"]:
        print(f"  FAIL {line}")
    print("Vendored files")
    if summary["vendor_problems"]:
        for line in summary["vendor_problems"]:
            print(f"  FAIL {line}")
    else:
        print("  ok   all vendored files are listed in third_party/vendor.toml")
    print("RESULT:", "pass" if summary["ok"] else "FAIL")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="repository root")
    parser.add_argument(
        "--platform",
        choices=["win32", "linux", "darwin"],
        help="evaluate dependency markers as on this platform (uninstalled ones only warn)",
    )
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    code, summary = run(args.root.resolve(), args.platform, args.strict)
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print_report(summary)
    return code


if __name__ == "__main__":
    sys.exit(main())
