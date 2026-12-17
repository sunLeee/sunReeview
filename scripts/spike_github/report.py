"""Move the spike evidence JSON files into the report ``docs/spike/github-contract-p.md``.

Usage::

    uv run python -m scripts.spike_github report --evidence-dir "$SPIKE_DIR/evidence"
    uv run python -m scripts.spike_github report --evidence-dir "$SPIKE_DIR/evidence" \\
        --write docs/spike/github-contract-p.md

The items are the profile P items of the tool (S8, K1, K2, K3; ``core.ITEM_IDS``). S1 and S12 of
that report are done by hand and are never touched. ``--legacy`` selects the profile R items and
the report ``docs/spike/github-contract.md`` instead.

(``python -m scripts.spike_github.report`` takes the same options.)

Without ``--write`` the tool only prints a preview: per item a result candidate and one
paragraph that summarises the evidence, then a two-column proposal for the table of section
"3. 종합". With ``--write`` it fills the report, but never decides for the owner:

* the ``- 결과:`` line is never touched;
* the candidate goes to a new line ``- 결과(제안): ...`` right after the ``- 결과:`` line (the
  checker ``scripts/check_spike_report.py`` does not read this name, and its position keeps it out
  of the 증거 field);
* the summary goes to the ``- 증거:`` field, only if that field is still a placeholder or holds
  an earlier summary of this tool (it starts with ``SUMMARY_MARKER``). A field the owner wrote
  is skipped;
* the original is copied to ``<SPIKE_DIR>/<name>.<time>.bak`` before the first byte is written;
* nothing is written when an evidence file or a summary looks like it holds a secret, or when the
  new text would make ``check_spike_report`` report an error that the old text did not have.

The tool only reads files and never touches the network.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import importlib
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, TextIO

from . import core

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_REFUSED = 3

SUMMARY_MARKER = "[spike 도구 제안]"
PROPOSAL_LABEL = "결과(제안)"
DEFAULT_REPORT = core.PROJECT_ROOT / "docs" / "spike" / "github-contract-p.md"
LEGACY_REPORT = core.PROJECT_ROOT / "docs" / "spike" / "github-contract.md"
WITHHELD = "(비밀값 형태가 있어 출력하지 않습니다)"

MAX_LISTED_STEPS = 4
MAX_UNJUDGED_NAMES = 5
MAX_VALUE_CHARS = 140
MAX_NOTES_CHARS = 300

# Same shapes as scripts/check_spike_report.py plus the shapes of core.assert_no_secrets.
_SECRET_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("token", re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_.\-]{8,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{2,}")),
)

_PROPOSAL_RE = re.compile(r"^\s*(?:[-*+]\s+)?결과\(제안\)\s*[:：]")
_HEADING_LEVEL_RE = re.compile(r"^(#{1,6})\s")


class ReportError(core.SpikeError):
    """The report cannot be updated. The message never holds a secret value."""


# --------------------------------------------------------------------------------------------
# Evidence -> candidate and summary
# --------------------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class ItemReport:
    """What the tool proposes for one item.

    ``state`` is ``ok`` (a readable record), ``missing`` (no file) or ``invalid`` (unreadable or
    inconsistent file). Only ``ok`` items are ever written to the report. ``leaks`` lists the
    secret shapes found in the evidence file or in the summary; the summary is then withheld.
    """

    item: str
    state: str
    candidate: str
    summary: str
    leaks: tuple[str, ...] = ()

    @property
    def writable(self) -> bool:
        return self.state == "ok" and not self.leaks


def find_secret_shapes(text: str) -> list[str]:
    """Return the labels of the secret shapes in ``text`` (never the matched text)."""
    labels = [label for label, pattern in _SECRET_SHAPES if pattern.search(text)]
    try:
        core.assert_no_secrets(text)
    except core.EvidenceLeakError:
        if not labels:
            labels.append("registered secret")
    return labels


def _one_line(text: str, limit: int) -> str:
    squeezed = re.sub(r"\s+", " ", text).strip()
    return squeezed if len(squeezed) <= limit else squeezed[: limit - 1].rstrip() + "…"


def _compact(value: Any) -> str:
    if value is None:
        return "-"
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        text = str(value)
    return _one_line(text, MAX_VALUE_CHARS)


def _step_dicts(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    steps = record.get("steps")
    if not isinstance(steps, list):
        return []
    return [s for s in steps if isinstance(s, dict)]


def _step_status(step: Mapping[str, Any]) -> int | None:
    request = step.get("request")
    status = request.get("status") if isinstance(request, dict) else None
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def _step_label(step: Mapping[str, Any]) -> str:
    name = _one_line(str(step.get("name", "?")), 80)
    status = _step_status(step)
    return f"{name}(HTTP {status})" if status is not None else name


def candidate_from_record(record: Mapping[str, Any]) -> tuple[str, str]:
    """Return ``(candidate, reason)``. The reason is empty when the record's own suggestion holds.

    The candidate is the suggestion of the item module. A suggestion of 확인 is lowered when
    the steps do not back it: a failed step gives 불일치(대안 기록), no judged step gives 미확인.
    """
    suggestion = record.get("verdict_suggestion")
    if suggestion not in core.VERDICTS:
        return core.UNCONFIRMED, "기록된 제안 값이 올바르지 않아 미확인으로 둡니다."
    if suggestion != core.CONFIRMED:
        return str(suggestion), ""
    judged = [s.get("ok") for s in _step_dicts(record) if s.get("ok") is not None]
    if not judged:
        return core.UNCONFIRMED, "기록은 확인이지만 판정한 단계가 없어 미확인으로 낮췄습니다."
    if not all(ok is True for ok in judged):
        return core.MISMATCH, "기록은 확인이지만 실패한 단계가 있어 불일치로 낮췄습니다."
    return core.CONFIRMED, ""


def summarize(item: str, record: Mapping[str, Any], candidate: str, reason: str) -> str:
    """Build the one-line summary paragraph that goes to the 증거 field."""
    steps = _step_dicts(record)
    judged = [s for s in steps if s.get("ok") is not None]
    passed = [s for s in judged if s.get("ok") is True]
    failed = [s for s in judged if s.get("ok") is not True]
    unjudged = [s for s in steps if s.get("ok") is None]

    when = str(record.get("started") or "")
    until = str(record.get("finished") or "")
    span = f"{when}~{until}" if when and until else (when or until or "시각 기록 없음")
    parts = [
        f"{SUMMARY_MARKER} {item} 증거 JSON({span})에서 만든 요약입니다.",
        f"단계 {len(steps)}개 중 판정 {len(judged)}개(성공 {len(passed)}개, "
        f"실패 {len(failed)}개), 기록만 한 단계 {len(unjudged)}개입니다.",
        f"도구가 제안하는 결과는 {candidate}입니다.",
    ]
    if reason:
        parts.append(reason)
    for step in failed[:MAX_LISTED_STEPS]:
        parts.append(
            f"실패: {_step_label(step)}, 관찰 {_compact(step.get('observed'))}, "
            f"기대 {_compact(step.get('expected'))}."
        )
    if len(failed) > MAX_LISTED_STEPS:
        parts.append(f"실패한 단계가 {len(failed) - MAX_LISTED_STEPS}개 더 있습니다.")
    if unjudged:
        names = ", ".join(_step_label(s) for s in unjudged[:MAX_UNJUDGED_NAMES])
        more = len(unjudged) - MAX_UNJUDGED_NAMES
        parts.append(f"기록만 한 단계: {names}{f' 외 {more}개' if more > 0 else ''}.")
    notes = record.get("notes")
    if isinstance(notes, str) and notes.strip():
        text = _one_line(notes, MAX_NOTES_CHARS)
        parts.append(f"비고: {text}" + ("" if text[-1] in ".!?…" else "."))
    parts.append("소유자가 증거 JSON 원본을 읽고 결과를 정합니다.")
    return " ".join(parts)


def build_item_report(item: str, evidence_dir: Path) -> ItemReport:
    """Read ``<evidence_dir>/<item>.json`` and build the proposal. Never raises for bad files."""
    item = item.upper()
    path = evidence_dir / f"{item.lower()}.json"
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ItemReport(item, "missing", core.UNCONFIRMED, "증거 JSON이 없습니다.")
    except (OSError, UnicodeDecodeError):
        return ItemReport(item, "invalid", core.UNCONFIRMED, "증거 JSON을 읽을 수 없습니다.")

    leaks = tuple(find_secret_shapes(raw))
    if leaks:
        return ItemReport(item, "ok", core.UNCONFIRMED, WITHHELD, leaks)
    try:
        record = json.loads(raw)
    except ValueError:
        return ItemReport(item, "invalid", core.UNCONFIRMED, "증거 JSON 형식이 올바르지 않습니다.")
    if not isinstance(record, dict) or str(record.get("item", "")).upper() != item:
        return ItemReport(
            item, "invalid", core.UNCONFIRMED, "증거 JSON의 item 필드가 항목과 맞지 않습니다."
        )

    candidate, reason = candidate_from_record(record)
    summary = core.redact_text(summarize(item, record, candidate, reason))
    summary_leaks = tuple(find_secret_shapes(summary))
    if summary_leaks:
        return ItemReport(item, "ok", candidate, WITHHELD, summary_leaks)
    return ItemReport(item, "ok", candidate, summary)


def build_reports(evidence_dir: Path, items: Sequence[str] = core.ITEM_IDS) -> list[ItemReport]:
    """One :class:`ItemReport` per item, in the order given (default ``core.ITEM_IDS``)."""
    return [build_item_report(item, evidence_dir) for item in items]


def render_preview(reports: Sequence[ItemReport]) -> str:
    """Per item candidate and summary, then the two-column proposal for section 3."""
    lines = ["== 항목별 제안 (제안일 뿐이며 결과는 소유자가 정합니다) =="]
    for report in reports:
        lines.append("")
        lines.append(f"### {report.item}")
        lines.append(f"- {PROPOSAL_LABEL}: {report.candidate}")
        if report.state == "ok":
            lines.append(f"- 증거: {report.summary}")
        else:
            lines.append(f"- 증거: ({report.summary} 보고서에 쓰지 않습니다.)")
        if report.leaks:
            lines.append(f"- 경고: 비밀값 형태({', '.join(report.leaks)})가 있습니다.")
    lines.append("")
    lines.append(render_overview_table(reports))
    return "\n".join(lines)


def render_overview_table(reports: Sequence[ItemReport]) -> str:
    """The columns of section '3. 종합' that the evidence can fill. Output only, never written."""
    lines = [
        "== 3. 종합 표 제안 (항목, 결과 후보만. 나머지 열은 소유자가 채웁니다) ==",
        "",
        "| 항목 | 결과(제안) |",
        "|---|---|",
    ]
    lines.extend(f"| {r.item} | {r.candidate} |" for r in reports)
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------
# Report text editing
# --------------------------------------------------------------------------------------------


def _load_checker() -> ModuleType:
    """Load scripts/check_spike_report.py (it has no package of its own to import from)."""
    for name in ("scripts.check_spike_report",):
        with contextlib.suppress(ImportError):
            return importlib.import_module(name)
    path = core.PROJECT_ROOT / "scripts" / "check_spike_report.py"
    spec = importlib.util.spec_from_file_location("_spike_check_spike_report", path)
    if spec is None or spec.loader is None:
        raise ReportError("scripts/check_spike_report.py cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(spec.name, None)
        raise ReportError(f"scripts/check_spike_report.py cannot be loaded: {exc}") from exc
    return module


@dataclasses.dataclass
class _Block:
    """Line range of one item in the report (``start`` is the heading, ``end`` is exclusive)."""

    item: str
    start: int
    end: int


def _find_blocks(lines: Sequence[str], checker: ModuleType) -> tuple[dict[str, _Block], set[str]]:
    """Locate the item blocks the way the checker does. Returns (blocks, duplicated ids)."""
    blocks: dict[str, _Block] = {}
    duplicated: set[str] = set()
    current: _Block | None = None
    current_level = 0
    in_fence = False
    for number, line in enumerate(lines):
        if checker.FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading = checker.HEADING_RE.match(line)
        if not heading:
            continue
        level = len(heading.group(1))
        if current is not None and level <= current_level:
            current.end = number
            current = None
        id_match = checker.ITEM_ID_RE.match(heading.group(2))
        if id_match and level >= 2:
            item = id_match.group("id")
            block = _Block(item, number, len(lines))
            if item in blocks:
                duplicated.add(item)
            else:
                blocks[item] = block
            current, current_level = block, level
    return blocks, duplicated


@dataclasses.dataclass
class _Fields:
    """Positions (line indexes) of the field lines of one item outside code fences."""

    result: int | None = None
    alternative: int | None = None
    evidence: int | None = None
    proposal: int | None = None
    evidence_cell: str = ""  # the value of the 증거 field including continuation lines


def _scan_fields(lines: Sequence[str], block: _Block, checker: ModuleType) -> _Fields:
    fields = _Fields()
    in_fence = False
    for number in range(block.start + 1, block.end):
        line = lines[number]
        if checker.FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if _PROPOSAL_RE.match(line):
            if fields.proposal is None:
                fields.proposal = number
            continue
        field = checker.FIELD_RE.match(line)
        if not field:
            continue
        name = field.group("name")
        if name == "결과" and fields.result is None:
            fields.result = number
        elif name == "대안" and fields.alternative is None:
            fields.alternative = number
        elif name == "증거" and fields.evidence is None:
            fields.evidence = number
    if fields.evidence is not None:
        fields.evidence_cell = _evidence_cell(lines, fields.evidence, block.end, checker)
    return fields


def _evidence_cell(lines: Sequence[str], start: int, end: int, checker: ModuleType) -> str:
    """The 증거 value plus its continuation lines, read like the checker does (until the next
    field, heading or code fence; blank lines are skipped)."""
    first = checker.FIELD_RE.match(lines[start])
    collected = [first.group("value")] if first else []
    for number in range(start + 1, end):
        line = lines[number]
        if (
            checker.FIELD_RE.match(line)
            or _PROPOSAL_RE.match(line)
            or checker.FENCE_RE.match(line)
            or _HEADING_LEVEL_RE.match(line)
        ):
            break
        if line.strip():
            collected.append(line)
    return "\n".join(collected)


def _evidence_state(fields: _Fields, checker: ModuleType, lines: Sequence[str]) -> str:
    """``placeholder`` (free to fill), ``ours`` (an earlier summary of this tool) or ``owner``."""
    if fields.evidence is None:
        return "placeholder"
    first = checker.FIELD_RE.match(lines[fields.evidence])
    first_value = first.group("value").strip() if first else ""
    if first_value.startswith(SUMMARY_MARKER):
        return "ours"
    return "placeholder" if checker.is_placeholder(fields.evidence_cell) else "owner"


@dataclasses.dataclass(frozen=True)
class Change:
    """The outcome for one item of an apply run."""

    item: str
    action: str  # "written" or "skipped"
    reason: str = ""


@dataclasses.dataclass(frozen=True)
class ApplyResult:
    text: str
    changes: tuple[Change, ...]

    @property
    def written(self) -> list[str]:
        return [c.item for c in self.changes if c.action == "written"]


def apply_reports(text: str, reports: Sequence[ItemReport]) -> ApplyResult:
    """Return ``text`` with the evidence summaries and result proposals filled in.

    The ``- 결과:`` lines and every field the owner wrote stay as they are. Items without a
    readable evidence record, with a duplicated heading, or without a ``- 결과:`` line are skipped.
    """
    checker = _load_checker()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(newline)
    blocks, duplicated = _find_blocks(lines, checker)

    changes: dict[str, Change] = {}
    plans: list[tuple[int, ItemReport, _Fields]] = []
    for report in reports:
        block = blocks.get(report.item)
        if report.leaks:
            raise ReportError(
                f"{report.item}: 비밀값 형태({', '.join(report.leaks)})가 있어 쓰지 않습니다."
            )
        if report.state != "ok":
            changes[report.item] = Change(report.item, "skipped", "읽을 수 있는 증거가 없습니다")
        elif report.item in duplicated:
            changes[report.item] = Change(report.item, "skipped", "항목 제목이 두 번 나옵니다")
        elif block is None:
            changes[report.item] = Change(report.item, "skipped", "보고서에 항목이 없습니다")
        else:
            fields = _scan_fields(lines, block, checker)
            state = _evidence_state(fields, checker, lines)
            if fields.result is None:
                changes[report.item] = Change(report.item, "skipped", "'- 결과:' 줄이 없습니다")
            elif state == "owner":
                changes[report.item] = Change(report.item, "skipped", "소유자가 쓴 증거 칸입니다")
            else:
                plans.append((block.start, report, fields))

    # Apply from the bottom so that earlier line numbers stay valid.
    for _start, report, fields in sorted(plans, key=lambda p: p[0], reverse=True):
        assert fields.result is not None
        evidence_line = f"- 증거: {report.summary}"
        proposal_line = f"- {PROPOSAL_LABEL}: {report.candidate}"
        indent = re.match(r"\s*", lines[fields.result]).group(0)  # type: ignore[union-attr]
        evidence_line, proposal_line = indent + evidence_line, indent + proposal_line

        inserts: list[tuple[int, str]] = []  # insert before this index
        if fields.evidence is not None:
            lines[fields.evidence] = evidence_line
        else:
            last = max(
                i for i in (fields.result, fields.alternative, fields.proposal) if i is not None
            )
            inserts.append((last + 1, evidence_line))
        if fields.proposal is not None:
            lines[fields.proposal] = proposal_line
        else:
            inserts.append((fields.result + 1, proposal_line))
        # Stable sort: at the same index the proposal (added last) ends up before the evidence.
        for index, new_line in sorted(inserts, key=lambda pair: pair[0], reverse=True):
            lines.insert(index, new_line)
        changes[report.item] = Change(report.item, "written")

    ordered = tuple(changes[r.item] for r in reports if r.item in changes)
    return ApplyResult(newline.join(lines), ordered)


def _normalized_errors(messages: Sequence[str]) -> Counter[str]:
    """Error messages with line numbers removed, so that moved lines do not look like new errors."""
    return Counter(re.sub(r"\d+행", "N행", message) for message in messages)


def conflicts_with_checker(old_text: str, new_text: str, path: Path) -> list[str]:
    """Return errors of ``check_spike_report`` that the new text has and the old text did not."""
    checker = _load_checker()
    old = _normalized_errors(checker.check_text(old_text, path).errors)
    new = checker.check_text(new_text, path)
    extra = _normalized_errors(new.errors) - old
    return sorted(extra)


# --------------------------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------------------------


def backup_dir_problems(directory: Path, repo_root: Path) -> list[str]:
    """Conditions that make ``directory`` unfit for the backup (same rules as SPIKE_DIR)."""
    if core.IS_WINDOWS:
        return [core.WINDOWS_UNVERIFIABLE]
    if not directory.is_absolute():
        return ["the backup directory (SPIKE_DIR) must be an absolute path"]
    try:
        resolved = directory.resolve(strict=True)
    except OSError:
        return ["the backup directory (SPIKE_DIR) does not exist"]
    if not resolved.is_dir():
        return ["the backup directory (SPIKE_DIR) is not a directory"]
    problems = []
    root = repo_root.resolve()
    if resolved == root or root in resolved.parents:
        problems.append("the backup directory (SPIKE_DIR) is inside the repository")
    elif resolved in root.parents:
        problems.append("the backup directory (SPIKE_DIR) contains the repository")
    info = resolved.stat()
    mode = stat.S_IMODE(info.st_mode)
    if mode != 0o700:
        problems.append(f"the backup directory (SPIKE_DIR) mode is {mode:04o}, it must be 0700")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        problems.append("the backup directory (SPIKE_DIR) is not owned by the current user")
    return problems


def make_backup(report_path: Path, directory: Path, now: float) -> Path:
    """Copy ``report_path`` to ``directory`` as ``<name>.<UTC time>.bak`` (0600, never replaced)."""
    stamp = core.iso_utc(now).replace("-", "").replace(":", "")
    data = report_path.read_bytes()
    for counter in range(100):
        suffix = "" if counter == 0 else f".{counter}"
        target = directory / f"{report_path.name}.{stamp}{suffix}.bak"
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        return target
    raise ReportError("no free backup file name")


def write_text_atomic(path: Path, text: str) -> None:
    """Replace ``path`` with ``text`` through a temporary file next to it. Keeps the mode."""
    mode = stat.S_IMODE(path.stat().st_mode)
    handle, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


# --------------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.spike_github report",
        description=(
            "Preview (default) or write the evidence summaries and result proposals into "
            "docs/spike/github-contract-p.md. The '- 결과:' lines are never changed."
        ),
        allow_abbrev=False,
    )
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=None,
        help="directory with s8.json ... k3.json (default: $SPIKE_DIR/evidence)",
    )
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="the profile R items and docs/spike/github-contract.md (the relay design)",
    )
    parser.add_argument(
        "--write",
        nargs="?",
        const=DEFAULT_REPORT,
        default=None,
        type=Path,
        metavar="REPORT",
        help=f"fill this report (default file: {DEFAULT_REPORT.relative_to(core.PROJECT_ROOT)})",
    )
    return parser


def _refuse(err: TextIO, message: str) -> int:
    print(f"refused: {core.redact_text(message)}", file=err)
    return EXIT_REFUSED


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    now: Callable[[], float] = time.time,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    repo_root: Path = core.PROJECT_ROOT,
) -> int:
    """Entry point. ``environ``, ``now``, the streams and ``repo_root`` are injectable."""
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    env = os.environ if environ is None else environ
    args = build_parser().parse_args(list(sys.argv[1:] if argv is None else argv))

    spike_dir_text = env.get(core.SPIKE_DIR_ENV)
    evidence_dir = args.evidence_dir
    if evidence_dir is None:
        if not spike_dir_text:
            return _refuse(err, "give --evidence-dir or set SPIKE_DIR")
        evidence_dir = Path(spike_dir_text) / "evidence"
    if not evidence_dir.is_dir():
        return _refuse(err, f"the evidence directory does not exist: {evidence_dir}")

    reports = build_reports(evidence_dir, core.LEGACY_ITEM_IDS if args.legacy else core.ITEM_IDS)
    leaking = [r for r in reports if r.leaks]
    print(render_preview(reports), file=out)
    if leaking:
        names = ", ".join(r.item for r in leaking)
        print(
            f"warning: secret-like text was found in the evidence of {names}. "
            "Nothing will be written. Remove the value and revoke it.",
            file=err,
        )
    if args.write is None:
        print("\n(preview only: use --write REPORT to fill the report)", file=out)
        return EXIT_REFUSED if leaking else EXIT_OK
    if leaking:
        return _refuse(err, "nothing was written because of the secret-like text above")

    report_path: Path = args.write
    if args.legacy and report_path == DEFAULT_REPORT:
        report_path = LEGACY_REPORT
    try:
        old_text = report_path.read_bytes().decode("utf-8")  # keep CRLF as it is
    except (OSError, UnicodeDecodeError) as exc:
        return _refuse(err, f"cannot read the report {report_path}: {exc}")

    backup_root = Path(spike_dir_text) if spike_dir_text else evidence_dir.resolve().parent
    problems = backup_dir_problems(backup_root, repo_root)
    if problems:
        return _refuse(err, "no backup is possible, so nothing was written: " + "; ".join(problems))

    try:
        applied = apply_reports(old_text, reports)
        extra = conflicts_with_checker(old_text, applied.text, report_path)
    except ReportError as exc:
        return _refuse(err, str(exc))
    if extra:
        detail = "; ".join(extra)
        return _refuse(err, f"the new text would add errors to check_spike_report: {detail}")

    print("", file=out)
    for change in applied.changes:
        label = "written" if change.action == "written" else f"skipped ({change.reason})"
        print(f"{change.item}: {label}", file=out)
    if not applied.written or applied.text == old_text:
        print("Nothing to write; the report is unchanged.", file=out)
        return EXIT_OK

    try:
        backup = make_backup(report_path, backup_root, now())
        write_text_atomic(report_path, applied.text)
    except (OSError, ReportError) as exc:
        return _refuse(err, f"writing failed: {exc}")
    print(f"backup: {backup}", file=out)
    print(f"report: {report_path} (the '- 결과:' lines were not changed)", file=out)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
