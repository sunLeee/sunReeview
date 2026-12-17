#!/usr/bin/env python3
"""Check a Phase 1 spike report (exit checks 13 and 14 of plan v2, section 7.6).

Usage::

    uv run python scripts/check_spike_report.py docs/spike/github-contract.md
    uv run python scripts/check_spike_report.py docs/spike/window-macos.md

Exit code 0 means the report passes. Exit code 1 means it does not (an item is still
"미확인", an item or its result line is missing or malformed, or the file contains
something that looks like a secret). argparse itself exits with 2 on a usage error.

Report format
-------------
Each item is a markdown heading (level 2-6) that starts with the item id, for example
``### S7. GitHub App 사용자 토큰으로 GET /user``. The item runs until the next heading of the
same or a higher level. Inside an item, outside code fences, one line records the result::

    - 결과: 미확인

The allowed values are exactly ``확인``, ``불일치(대안 기록)`` and ``미확인``. Optional field
lines (``- 증거: ...`` and ``- 대안: ...``) may continue on the following lines. A report
that marks an item as 확인 or 불일치 without evidence only gets a warning, unless
``--strict`` is given.

Three report kinds exist. The kind is read from a marker comment such as
``<!-- spike-report: github-contract-p -->`` (or taken from the file name, or from ``--kind``).

* ``github-contract-p``: profile P items S1, S8, S12, K1, K2, K3 (fork and pull request).
* ``github-contract``: profile R items S1, S2, S7, S9, S10, S11, K6, K12 (exit check 14, legacy).
* ``window-macos``: window spike items W1-W5 (exit check 13). On success the script also
  prints which mode is the default: window mode if W1 (file picker) and W2 (download)
  are both 확인, browser mode otherwise.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

CONFIRMED = "확인"
MISMATCH = "불일치(대안 기록)"
UNCONFIRMED = "미확인"
ALLOWED_RESULTS = (CONFIRMED, MISMATCH, UNCONFIRMED)

# kind -> ordered required item ids (plan v2 7.6 exit checks 13 and 14, section 7.13).
REQUIRED_ITEMS: dict[str, tuple[str, ...]] = {
    "github-contract": ("S1", "S2", "S7", "S9", "S10", "S11", "K6", "K12"),
    "github-contract-p": ("S1", "S8", "S12", "K1", "K2", "K3"),
    "window-macos": ("W1", "W2", "W3", "W4", "W5"),
}

# Window spike items that decide the default mode (exit check 13).
WINDOW_MODE_ITEMS = ("W1", "W2")

MARKER_RE = re.compile(r"<!--\s*spike-report:\s*([a-z0-9-]+)\s*-->")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
ITEM_ID_RE = re.compile(r"^\[?(?P<id>[A-Z]\d+)(?![0-9A-Za-z])")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
# A field line such as "- 결과: 미확인" or "**증거**: ...". Bullets and bold are optional.
FIELD_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*)?(?P<name>결과|증거|대안)(?:\*\*)?\s*[:：]\s*(?P<value>.*)$"
)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->")

# Patterns that look like real secrets. Placeholders such as "ghu_<USER_TOKEN>" do not match.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GitHub 토큰(gh?_ 접두사)", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("GitHub fine-grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("개인 키 블록", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")),
)


@dataclass
class Item:
    """One parsed spike item."""

    item_id: str
    line: int  # 1-based line of the heading
    results: list[tuple[int, str]] = field(default_factory=list)  # (line, normalized value)
    evidence: str = ""
    alternative: str = ""


@dataclass
class Report:
    """Parse and check outcome."""

    kind: str
    items: dict[str, Item] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def normalize_result(raw: str) -> str:
    """Normalize a result value: drop comments, markup, spaces, and full-width brackets."""
    value = HTML_COMMENT_RE.sub("", raw)
    value = value.replace("**", "").replace("`", "")
    value = value.replace("（", "(").replace("）", ")")
    squeezed = re.sub(r"\s+", "", value)
    # Map the whitespace-free form back to the canonical spelling ("불일치(대안 기록)").
    for allowed in ALLOWED_RESULTS:
        if squeezed == re.sub(r"\s+", "", allowed):
            return allowed
    return squeezed


def is_placeholder(text: str) -> bool:
    """True if a field value carries no information (empty, '(...)', 'TODO', '-')."""
    stripped = HTML_COMMENT_RE.sub("", text).strip()
    if not stripped or stripped in {"-", "…", "...", "TODO", "todo"}:
        return True
    return bool(re.fullmatch(r"[(（][^()（）]*[)）]", stripped))


def detect_kind(text: str, path: Path, forced: str | None) -> str | None:
    """Return the report kind from --kind, the marker comment, or the file name."""
    if forced:
        return forced
    match = MARKER_RE.search(text)
    if match:
        return match.group(1)
    name = path.name.lower()
    if "github-contract-p" in name:
        return "github-contract-p"
    if "github" in name:
        return "github-contract"
    if "window" in name:
        return "window-macos"
    return None


def scan_secrets(lines: list[str]) -> list[str]:
    """Report lines that look like real secrets. The matched text is never echoed."""
    errors = []
    for number, line in enumerate(lines, start=1):
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                errors.append(
                    f"{number}행: 비밀값으로 보이는 문자열({label})이 있습니다. "
                    "파일에서 지우고 해당 값을 폐기하십시오."
                )
    return errors


def parse_items(lines: list[str]) -> list[Item]:
    """Split the document into items that start with an item-id heading."""
    items: list[Item] = []
    current: Item | None = None
    current_level = 0
    in_fence = False
    field_name: str | None = None
    buffers: dict[str, list[str]] = {}

    def flush() -> None:
        if current is not None:
            current.evidence = "\n".join(buffers.get("증거", []))
            current.alternative = "\n".join(buffers.get("대안", []))

    for number, line in enumerate(lines, start=1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            if current is not None and field_name in ("증거", "대안"):
                buffers[field_name].append(line)
            continue
        if in_fence:
            if current is not None and field_name in ("증거", "대안"):
                buffers[field_name].append(line)
            continue
        heading = HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            if current is not None and level <= current_level:
                flush()
                current = None
            id_match = ITEM_ID_RE.match(heading.group(2))
            if id_match and level >= 2:
                current = Item(item_id=id_match.group("id"), line=number)
                items.append(current)
                current_level = level
                field_name = None
                buffers = {"증거": [], "대안": []}
            continue
        if current is None:
            continue
        field_match = FIELD_RE.match(line)
        if field_match:
            name = field_match.group("name")
            value = field_match.group("value")
            field_name = name
            if name == "결과":
                current.results.append((number, normalize_result(value)))
            else:
                buffers[name].append(value)
            continue
        if field_name in ("증거", "대안") and line.strip():
            # A continuation line belongs to the field until a new field or heading starts.
            buffers[field_name].append(line)
        elif not line.strip():
            continue
        else:
            field_name = None
    flush()
    return items


def check_text(text: str, path: Path, kind: str | None = None, strict: bool = False) -> Report:
    """Check the report text. ``path`` is only used for kind detection and messages."""
    lines = text.splitlines()
    detected = detect_kind(text, path, kind)
    if detected is None or detected not in REQUIRED_ITEMS:
        report = Report(kind=detected or "?")
        known = ", ".join(sorted(REQUIRED_ITEMS))
        report.errors.append(
            f"보고서 종류를 알 수 없습니다({detected!r}). "
            "첫 줄 근처에 '<!-- spike-report: <종류> -->'를 쓰거나 --kind를 주십시오. "
            f"종류: {known}"
        )
        return report

    report = Report(kind=detected)
    report.errors.extend(scan_secrets(lines))
    required = REQUIRED_ITEMS[detected]

    for item in parse_items(lines):
        if item.item_id in report.items:
            first = report.items[item.item_id]
            report.errors.append(
                f"{item.item_id}: 항목 제목이 두 번 나옵니다({first.line}행, {item.line}행)."
            )
            continue
        report.items[item.item_id] = item

    for item_id in required:
        item = report.items.get(item_id)
        if item is None:
            report.errors.append(
                f"{item_id}: 항목이 없습니다. "
                f"'### {item_id}. ...' 제목과 '- 결과:' 줄이 필요합니다."
            )
            continue
        if not item.results:
            report.errors.append(
                f"{item_id}: 결과 칸이 없습니다({item.line}행 항목). "
                "'- 결과: 미확인' 줄을 두십시오."
            )
            continue
        if len(item.results) > 1:
            where = ", ".join(f"{n}행" for n, _ in item.results)
            report.errors.append(f"{item_id}: 결과 칸이 여러 개입니다({where}). 하나만 두십시오.")
            continue
        line_no, value = item.results[0]
        if value not in ALLOWED_RESULTS:
            report.errors.append(
                f"{item_id}: {line_no}행의 결과 값 {value!r}이(가) 올바르지 않습니다. "
                f"{', '.join(ALLOWED_RESULTS)} 중 하나여야 합니다."
            )
        elif value == UNCONFIRMED:
            report.errors.append(f"{item_id}: {line_no}행의 결과가 '미확인'입니다.")
        else:
            problems = []
            if is_placeholder(item.evidence):
                problems.append("증거 칸이 비어 있습니다")
            if value == MISMATCH and is_placeholder(item.alternative):
                problems.append("대안 칸이 비어 있습니다")
            for problem in problems:
                message = f"{item_id}: {problem}."
                (report.errors if strict else report.warnings).append(message)

    return report


def window_default_mode(report: Report) -> str:
    """Return 'window' if the file picker and the download both passed, else 'browser'."""
    for item_id in WINDOW_MODE_ITEMS:
        item = report.items.get(item_id)
        if item is None or not item.results or item.results[0][1] != CONFIRMED:
            return "browser"
    return "window"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the result fields of a spike report (exit checks 13 and 14)."
    )
    parser.add_argument(
        "report", type=Path, help="docs/spike/github-contract.md or window-macos.md"
    )
    parser.add_argument(
        "--kind",
        choices=sorted(REQUIRED_ITEMS),
        help="report kind; by default read from the marker comment or the file name",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail when a confirmed item has no evidence or a mismatch has no alternative",
    )
    args = parser.parse_args(argv)

    try:
        text = args.report.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"FAIL: {args.report}를 읽을 수 없습니다: {exc}", file=sys.stderr)
        return 1

    report = check_text(text, args.report, kind=args.kind, strict=args.strict)
    for message in report.warnings:
        print(f"경고: {message}", file=sys.stderr)
    if not report.ok:
        for message in report.errors:
            print(f"오류: {message}", file=sys.stderr)
        print(
            f"FAIL: {args.report} ({report.kind}) 오류 {len(report.errors)}건.",
            file=sys.stderr,
        )
        return 1

    required = REQUIRED_ITEMS[report.kind]
    print(f"OK: {args.report} ({report.kind}) 항목 {len(required)}개의 결과가 모두 기록됐습니다.")
    for item_id in required:
        print(f"  {item_id}: {report.items[item_id].results[0][1]}")
    if report.kind == "window-macos":
        mode = window_default_mode(report)
        label = "창 모드가 기본" if mode == "window" else "브라우저 모드가 기본"
        print(f"기본 모드: {mode} ({label})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
