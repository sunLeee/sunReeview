#!/bin/sh
# Local gate that stands in for the GitHub Actions workflows (ci.yml, packaging.yml,
# release.yml), which cannot run. It runs on this machine only: no push, no .github access.
#
#   scripts/verify_local.sh            lint + tests + project gates (check_serve, licenses,
#                                      NOTICE, dist)
#   scripts/verify_local.sh --quick    lint + tests only (what ci.yml runs)
#   scripts/verify_local.sh --bundle   everything above, then build sunReeview.app
#                                      (packaging/build.py --app), smoke it
#                                      (scripts/smoke_bundle.py) and build the dmg
#                                      (packaging/make_dmg.py, macOS only)
#
# Not covered: Windows tests and installer, the Intel build, and the oracle tests (they need
# the AGPL anki wheel and a real Anki; see oracle.yml). Docs: docs/release/how-to-release.md.
# Exit status: 0 when every step passed, 1 when any step failed, 2 on bad usage.

set -eu

mode=full
if [ "$#" -gt 1 ]; then
    echo "usage: $0 [--quick | --bundle]" >&2
    exit 2
fi
if [ "$#" -eq 1 ]; then
    case "$1" in
        --quick) mode=quick ;;
        --bundle) mode=bundle ;;
        -h | --help)
            sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "usage: $0 [--quick | --bundle]" >&2
            exit 2
            ;;
    esac
fi

repo_root=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo_root"

if ! command -v uv >/dev/null 2>&1; then
    echo "uv is not installed; see https://docs.astral.sh/uv/" >&2
    exit 2
fi

# CI pins Python 3.11 (UV_PYTHON in ci.yml).
UV_PYTHON=${UV_PYTHON:-3.11}
export UV_PYTHON

work_dir=$(mktemp -d "${TMPDIR:-/tmp}/sunreeview-verify.XXXXXX")
trap 'rm -rf "$work_dir"' EXIT
trap 'exit 130' INT TERM

passed=0
failed=0
skipped=0
summary=""

record() {
    # record <PASS|FAIL|SKIP> <name>
    summary="${summary}  $1  $2
"
}

# run_step <name> <command...>: output goes to a log, shown only when the step fails.
run_step() {
    name=$1
    shift
    log="$work_dir/step.log"
    started=$(date +%s)
    if "$@" >"$log" 2>&1; then
        echo "PASS  $name ($(($(date +%s) - started))s)"
        passed=$((passed + 1))
        record PASS "$name"
        return 0
    fi
    echo "FAIL  $name ($(($(date +%s) - started))s)"
    tail -n 40 "$log" | sed 's/^/      | /'
    failed=$((failed + 1))
    record FAIL "$name"
    return 1
}

skip_step() {
    echo "SKIP  $1 ($2)"
    skipped=$((skipped + 1))
    record SKIP "$1 ($2)"
}

echo "sunReeview local gate (mode: $mode, python: $UV_PYTHON)"

# Same targets as ci.yml: this ruff also formats Python code blocks in Markdown, and
# docs/design holds snippets that are not meant to be formatted.
lint_paths="src tests scripts packaging"

if [ "$mode" = bundle ]; then
    sync_flags="--group build --extra desktop"
else
    sync_flags=""
fi
# shellcheck disable=SC2086 # sync_flags is a fixed list of words
run_step "uv sync --locked" uv sync --locked $sync_flags || true

# shellcheck disable=SC2086 # lint_paths is a fixed list of words
run_step "ruff check" uv run --no-sync ruff check $lint_paths || true
# shellcheck disable=SC2086
run_step "ruff format --check" uv run --no-sync ruff format --check $lint_paths || true
# Report only, never counted as a failure: the baseline still has errors (ci.yml does the same
# with continue-on-error).
echo "INFO  pyright (report only): $(uv run --no-sync pyright 2>&1 | tail -n 1)"
# pytest also covers tests/portability, tests/packaging, test_writer_lock and test_crlf, which
# packaging.yml runs again as separate steps. Oracle tests are deselected by pyproject.toml.
run_step "pytest -q (oracle tests deselected)" uv run --no-sync pytest -q || true

if [ "$mode" != quick ]; then
    run_step "check_serve (server security over HTTP)" \
        uv run --no-sync python scripts/check_serve.py || true
    run_step "check_licenses" uv run --no-sync python scripts/check_licenses.py || true
    run_step "gen_notice (NOTICE generates)" \
        uv run --no-sync python scripts/gen_notice.py -o "$work_dir/NOTICE.generated" || true
    # Builds the sdist and wheel under /tmp and inspects them (needs uv build to work).
    run_step "check_dist (no oracle files in sdist/wheel)" \
        uv run --no-sync python scripts/check_dist.py || true
fi

if [ "$mode" = bundle ]; then
    if [ "$(uname -s)" != Darwin ]; then
        skip_step "bundle build, smoke and dmg" "--app and the dmg need macOS"
    else
        out_dir="$work_dir/build-output"
        # Flags as in packaging.yml: the probe checks tzdata and zstandard inside the bundle.
        if run_step "build sunReeview.app (packaging/build.py --app)" \
            uv run --no-sync python packaging/build.py --app --probe --keep \
            --install tzdata --install zstandard \
            --require-tzdata --require-zstandard --out-dir "$out_dir"; then
            run_step "smoke_bundle (first run, import, study, restart)" \
                uv run --no-sync python scripts/smoke_bundle.py \
                "$out_dir/dist/sunreeview/sunreeview-cli" || true
            run_step "make_dmg (builds, mounts and checks the image)" \
                uv run --no-sync python packaging/make_dmg.py \
                "$out_dir/dist/sunReeview.app" "$out_dir/sunReeview-check.dmg" || true
        else
            skip_step "smoke_bundle" "bundle build failed"
            skip_step "make_dmg" "bundle build failed"
        fi
    fi
fi

echo
echo "Summary ($mode)"
printf '%s' "$summary"
echo "passed: $passed, failed: $failed, skipped: $skipped"
if [ "$failed" -gt 0 ]; then
    echo "RESULT: FAIL"
    exit 1
fi
echo "RESULT: PASS"
