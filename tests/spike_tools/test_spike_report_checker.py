"""Tests for scripts/check_spike_report.py (exit checks 13 and 14)."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_spike_report.py"
GITHUB_DOC = ROOT / "docs" / "spike" / "github-contract.md"
WINDOW_DOC = ROOT / "docs" / "spike" / "window-macos.md"

GITHUB_IDS = ("S1", "S2", "S7", "S9", "S10", "S11", "K6", "K12")
WINDOW_IDS = ("W1", "W2", "W3", "W4", "W5")


def _load():
    spec = importlib.util.spec_from_file_location("check_spike_report_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load()


def make_doc(
    kind: str, results: dict[str, str], *, evidence: str = "측정함", extra: str = ""
) -> str:
    """Build a minimal report. ``results`` maps item id to the raw value of its result line."""
    lines = [f"<!-- spike-report: {kind} -->", "# 보고서", ""]
    for item_id, value in results.items():
        lines += [
            f"### {item_id}. 항목 {item_id}",
            "",
            "```bash",
            "# 코드 안의 주석은 제목이 아닙니다",
            "- 결과: 미확인",
            "```",
            f"- 결과: {value}",
            "- 대안: 다른 방법을 씁니다",
            f"- 증거: {evidence}",
            "",
        ]
    return "\n".join(lines) + "\n" + extra


def all_results(ids: tuple[str, ...], value: str) -> dict[str, str]:
    return dict.fromkeys(ids, value)


def check(text: str, name: str = "github-contract.md", **kwargs):
    return checker.check_text(text, Path(name), **kwargs)


def run_cli(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(path), *args],
        capture_output=True,
        text=True,
        timeout=60,
    )


# --- passing documents -------------------------------------------------------------------


def test_all_confirmed_passes():
    report = check(make_doc("github-contract", all_results(GITHUB_IDS, "확인")))
    assert report.ok, report.errors
    assert report.warnings == []


def test_mismatch_with_alternative_passes():
    results = all_results(GITHUB_IDS, "확인")
    results["S10"] = "불일치(대안 기록)"
    results["K12"] = "불일치(대안 기록)"
    assert check(make_doc("github-contract", results)).ok


@pytest.mark.parametrize(
    "value",
    ["**확인**", "확인 <!-- 2026-12-20 -->", "`확인`", "불일치（대안 기록）", "불일치 (대안 기록)"],
)
def test_value_markup_and_spacing_are_tolerated(value):
    results = all_results(GITHUB_IDS, "확인")
    results["S1"] = value
    assert check(make_doc("github-contract", results)).ok


def test_items_outside_the_required_set_are_ignored():
    results = all_results(GITHUB_IDS, "확인")
    results["S8"] = "미확인"  # profile P item: not required
    results["K5"] = "미확인"
    assert check(make_doc("github-contract", results)).ok


def test_s1_heading_does_not_swallow_s10_and_s11():
    results = all_results(GITHUB_IDS, "확인")
    results["S10"] = "미확인"
    report = check(make_doc("github-contract", results))
    assert [e.split(":")[0] for e in report.errors] == ["S10"]


def test_markers_inside_code_fences_are_ignored():
    # make_doc puts a "- 결과: 미확인" line and a '#' comment inside a fence in every item.
    assert check(make_doc("github-contract", all_results(GITHUB_IDS, "확인"))).ok


# --- failing documents -------------------------------------------------------------------


def test_remaining_unconfirmed_items_are_named():
    results = all_results(GITHUB_IDS, "확인")
    results["S7"] = "미확인"
    results["K6"] = "미확인"
    report = check(make_doc("github-contract", results))
    assert not report.ok
    assert [e.split(":")[0] for e in report.errors] == ["S7", "K6"]
    assert all("미확인" in e for e in report.errors)


def test_fresh_templates_have_every_item_unconfirmed():
    github = check(GITHUB_DOC.read_text(encoding="utf-8"), GITHUB_DOC.name)
    assert [e.split(":")[0] for e in github.errors] == list(GITHUB_IDS)
    window = check(WINDOW_DOC.read_text(encoding="utf-8"), WINDOW_DOC.name)
    assert [e.split(":")[0] for e in window.errors] == list(WINDOW_IDS)


def test_missing_item_is_reported():
    results = all_results(GITHUB_IDS, "확인")
    del results["S9"]
    report = check(make_doc("github-contract", results))
    assert any(e.startswith("S9:") and "항목이 없습니다" in e for e in report.errors)


def test_missing_result_line_is_reported():
    text = make_doc("github-contract", all_results(GITHUB_IDS, "확인"))
    text = text.replace(
        "- 결과: 확인\n- 대안: 다른 방법을 씁니다\n- 증거: 측정함\n\n### S2.", "### S2.", 1
    )
    report = check(text)
    assert any(e.startswith("S1:") and "결과 칸이 없습니다" in e for e in report.errors)


def test_two_result_lines_are_reported():
    text = make_doc("github-contract", all_results(GITHUB_IDS, "확인"))
    text = text.replace("- 증거: 측정함", "- 결과: 확인\n- 증거: 측정함", 1)
    report = check(text)
    assert any(e.startswith("S1:") and "여러 개" in e for e in report.errors)


@pytest.mark.parametrize("value", ["불일치", "통과", "ok", "", "확인됨", "미확인/확인"])
def test_unknown_values_are_reported(value):
    results = all_results(GITHUB_IDS, "확인")
    results["K12"] = value
    report = check(make_doc("github-contract", results))
    assert len(report.errors) == 1
    assert report.errors[0].startswith("K12:")
    assert "올바르지 않습니다" in report.errors[0]


def test_duplicate_item_heading_is_reported():
    text = make_doc("github-contract", all_results(GITHUB_IDS, "확인"))
    text += "\n### S1. 다시\n\n- 결과: 확인\n- 증거: x\n"
    report = check(text)
    assert any(e.startswith("S1:") and "두 번" in e for e in report.errors)


def test_broken_documents_fail():
    for text in [
        "",
        "아무 내용이나 있는 문서\n",
        "<!-- spike-report: github-contract -->\n# 제목만\n",
    ]:
        report = check(text)
        assert not report.ok
        assert len(report.errors) == len(GITHUB_IDS)


def test_unknown_kind_fails():
    report = check("아무 내용\n", "notes.md")
    assert not report.ok
    assert "종류" in report.errors[0]


def test_kind_falls_back_to_file_name_and_kind_option():
    body = make_doc("github-contract", all_results(GITHUB_IDS, "확인"))
    no_marker = "\n".join(body.splitlines()[1:]) + "\n"
    assert check(no_marker, "github-contract.md").ok
    assert not check(no_marker, "notes.md").ok
    assert check(no_marker, "notes.md", kind="github-contract").ok


def test_missing_evidence_is_a_warning_unless_strict():
    results = all_results(GITHUB_IDS, "확인")
    text = make_doc("github-contract", results, evidence="(아직 없음)")
    lax = check(text)
    assert lax.ok
    assert len(lax.warnings) == len(GITHUB_IDS)
    strict = check(text, strict=True)
    assert not strict.ok
    assert any("증거" in e for e in strict.errors)


def test_mismatch_without_alternative_fails_in_strict_mode():
    results = all_results(GITHUB_IDS, "확인")
    results["S2"] = "불일치(대안 기록)"
    text = make_doc("github-contract", results).replace(
        "- 대안: 다른 방법을 씁니다", "- 대안: (불일치일 때만 적습니다)"
    )
    assert check(text).ok
    strict = check(text, strict=True)
    assert any(e.startswith("S2:") and "대안" in e for e in strict.errors)


def test_multi_line_evidence_counts():
    text = make_doc("github-contract", all_results(GITHUB_IDS, "확인"), evidence="")
    text = text.replace("- 증거: \n", "- 증거:\n  - 상태 200\n", 1)
    report = check(text, strict=True)
    assert not any(e.startswith("S1:") for e in report.errors)


# --- secret scan ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "secret",
    [
        "ghu_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4",
        "ghs_" + "x" * 30,
        "github_pat_" + "Ab1_" * 8,
        "-----BEGIN RSA " + "PRIVATE KEY-----",
        "eyJhbGciOiJSUzI1NiJ9" + ".eyJpc3MiOiIxMjMifQ" + ".c2lnbmF0dXJl",
    ],
)
def test_secret_like_text_fails_without_echoing_it(secret):
    text = make_doc("github-contract", all_results(GITHUB_IDS, "확인"), extra=f"토큰 {secret}\n")
    report = check(text)
    assert not report.ok
    assert any("비밀값" in e for e in report.errors)
    assert all(secret not in e for e in report.errors)


def test_placeholders_are_not_secrets():
    extra = "ghu_<USER_TOKEN> ghs_… gh?_ 접두사 `gh[pousr]_[A-Za-z0-9]{20,}` $SPIKE_TOKEN\n"
    assert check(make_doc("github-contract", all_results(GITHUB_IDS, "확인"), extra=extra)).ok


# --- window report -------------------------------------------------------------------------


def window(results: dict[str, str]) -> str:
    return make_doc("window-macos", results)


def test_window_default_mode_follows_picker_and_download():
    ok = all_results(WINDOW_IDS, "확인")
    report = check(window(ok), "window-macos.md")
    assert report.ok
    assert checker.window_default_mode(report) == "window"

    for failing in ("W1", "W2"):
        results = dict(ok, **{failing: "불일치(대안 기록)"})
        report = check(window(results), "window-macos.md")
        assert report.ok
        assert checker.window_default_mode(report) == "browser"

    results = dict(ok, W3="불일치(대안 기록)")
    report = check(window(results), "window-macos.md")
    assert checker.window_default_mode(report) == "window"


def test_window_report_requires_all_five_items():
    results = all_results(WINDOW_IDS, "확인")
    results["W5"] = "미확인"
    report = check(window(results), "window-macos.md")
    assert [e.split(":")[0] for e in report.errors] == ["W5"]


# --- command line ------------------------------------------------------------------------


def test_cli_exit_codes(tmp_path):
    good = tmp_path / "github-contract.md"
    good.write_text(make_doc("github-contract", all_results(GITHUB_IDS, "확인")), encoding="utf-8")
    proc = run_cli(good)
    assert proc.returncode == 0, proc.stderr
    assert "OK" in proc.stdout

    results = all_results(GITHUB_IDS, "확인")
    results["S11"] = "미확인"
    bad = tmp_path / "bad-github.md"
    bad.write_text(make_doc("github-contract", results), encoding="utf-8")
    proc = run_cli(bad)
    assert proc.returncode == 1
    assert "S11" in proc.stderr and "FAIL" in proc.stderr


def test_cli_missing_and_binary_files_fail(tmp_path):
    assert run_cli(tmp_path / "nope.md").returncode == 1
    binary = tmp_path / "github-contract.md"
    binary.write_bytes(b"\xff\xfe\x00\x01" * 10)
    proc = run_cli(binary)
    assert proc.returncode == 1


def test_cli_prints_window_mode(tmp_path):
    path = tmp_path / "window-macos.md"
    results = all_results(WINDOW_IDS, "확인")
    results["W2"] = "불일치(대안 기록)"
    path.write_text(window(results), encoding="utf-8")
    proc = run_cli(path)
    assert proc.returncode == 0, proc.stderr
    assert "기본 모드: browser" in proc.stdout


# --- the shipped templates ---------------------------------------------------------------


def _confirm_all(text: str) -> str:
    return re.sub(r"(?m)^- 결과: 미확인$", "- 결과: 확인", text)


@pytest.mark.parametrize("doc", [GITHUB_DOC, WINDOW_DOC], ids=["github", "window"])
def test_shipped_templates_start_unconfirmed_and_pass_when_filled(doc, tmp_path):
    text = doc.read_text(encoding="utf-8")
    fresh = run_cli(doc)
    assert fresh.returncode == 1

    filled = tmp_path / doc.name
    filled.write_text(_confirm_all(text), encoding="utf-8")
    proc = run_cli(filled)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("doc", [GITHUB_DOC, WINDOW_DOC], ids=["github", "window"])
def test_shipped_templates_have_no_secret_like_text(doc):
    lines = doc.read_text(encoding="utf-8").splitlines()
    assert checker.scan_secrets(lines) == []


def test_github_template_documents_each_item():
    text = GITHUB_DOC.read_text(encoding="utf-8")
    for item_id in GITHUB_IDS:
        match = re.search(rf"(?m)^### {item_id}\. .+$", text)
        assert match, item_id
        section = text[match.end() :].split("\n### ", 1)[0]
        for needle in ("확인할 것", "기대 결과", "**방법**", "- 결과: 미확인", "- 증거:"):
            assert needle in section, (item_id, needle)
        assert "curl" in section or "gh " in section or "git " in section, item_id
