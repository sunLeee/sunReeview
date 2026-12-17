"""Command line of the GitHub spike tooling (profile P: fork and pull request, no server).

Usage::

    uv run python -m scripts.spike_github <item> [--dry-run | --run] [options]

``<item>`` is one of s8, k2, k1, k3 (profile P), ``all`` (those four), ``status`` or
``setup-check``. The profile R items s1, s2, s7, s9, s10, s11, k6, k12 are *legacy*: they still
run by name, but ``all`` skips them. The default is a dry run that only prints the plan and
sends nothing. A real run needs the guards of ``core.require_safe_to_run``. ``setup-check``
reads (only with ``--run`` and only after the guards) and lists in Korean what is still missing.
``report`` (``python -m scripts.spike_github report [--evidence-dir DIR] [--write [REPORT]]``)
turns the evidence into a preview or into proposals in the report; it has its own options and
never touches the network (see ``report.py``; its exit codes are 0, 2 and 3 only).

Exit codes: 0 every run item suggests 확인 (or a dry run / status), 1 an item finished with another
verdict, 2 usage error (argparse), 3 a safety guard or a configuration check refused, 4 an item
raised an error.
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TextIO

from . import core

EXIT_OK = 0
EXIT_NOT_CONFIRMED = 1
EXIT_USAGE = 2
EXIT_REFUSED = 3
EXIT_ERROR = 4

_ALLOWED_SECRET_OPTIONS = ("--secret-env", "--secret-file")
_SECRET_OPTION_RE = re.compile(r"^--[^=]*(token|secret|password|passwd|jwt|private-key)", re.I)


def _item_choices() -> list[str]:
    return [*core.ITEM_MODULES, "all", "status", "setup-check"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.spike_github",
        description="Run the profile P GitHub spike items (docs/spike/github-automation.md).",
        allow_abbrev=False,
    )
    parser.add_argument("item", choices=_item_choices(), type=str.lower)
    parser.epilog = (
        "Also: 'report' (preview or write proposals from the evidence), see report.py. "
        "Legacy profile R items: " + ", ".join(i.lower() for i in core.LEGACY_ITEM_IDS) + "."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print the plan only (default)")
    mode.add_argument("--run", action="store_true", help="really run (needs every guard)")
    parser.add_argument("--api-base", default=None, help="127.0.0.1/localhost fake or the default")
    parser.add_argument("--web-base", default=None, help="base of the device flow endpoints")
    parser.add_argument("--git-base", default=None, help="base of the git HTTPS remote")
    parser.add_argument("--repo", default=None, help="OWNER/sunreeview-spike... temporary repo")
    parser.add_argument("--app-id", default=None, help="legacy (profile R)")
    parser.add_argument("--client-id", default=None, help="client id of the OAuth App")
    parser.add_argument("--installation-id", default=None, help="legacy (profile R)")
    parser.add_argument("--ops-login", default=None)
    parser.add_argument("--learner-login", default=None)
    parser.add_argument(
        "--app-key-file", default=None, help="legacy (profile R); default: $SPIKE_DIR/app-key.pem"
    )
    parser.add_argument(
        "--secret-env",
        action="append",
        default=[],
        metavar="NAME=ENVVAR",
        help="read the secret NAME (ops-token, learner-token) from the environment variable ENVVAR",
    )
    parser.add_argument(
        "--secret-file",
        action="append",
        default=[],
        metavar="NAME=PATH",
        help="read the secret NAME from a 0600 file",
    )
    parser.add_argument("--allow-rate-limit-probe", action="store_true", help="legacy k6 only")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP timeout in seconds")
    return parser


def _reject_secret_arguments(argv: Sequence[str]) -> str | None:
    """Return a message when the command line carries or asks for a secret value."""
    for arg in argv:
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            if name not in _ALLOWED_SECRET_OPTIONS and _SECRET_OPTION_RE.match(name):
                return f"option {name} is not accepted: secrets are never passed as arguments"
        if core.looks_like_secret(arg):
            return "an argument looks like a token or key: secrets are never passed as arguments"
    return None


def _item_parser(hooks: Sequence[core.ItemHooks]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="item options", add_help=False, allow_abbrev=False)
    seen: set[int] = set()
    for hook in hooks:
        if hook.add_arguments is not None and id(hook.module) not in seen:
            seen.add(id(hook.module))
            hook.add_arguments(parser)
    return parser


def _selected_items(item: str) -> list[str]:
    if item == "all":  # the legacy profile R items are never part of all
        return [i.lower() for i in core.ALL_ORDER]
    return [item]


def _print_status(cfg: core.SpikeConfig, out: TextIO) -> int:
    if cfg.spike_dir is None or not cfg.spike_dir.is_dir():
        print("SPIKE_DIR is not set or does not exist; no evidence to show.", file=out)
        return EXIT_REFUSED
    recorder = core.EvidenceRecorder(cfg.spike_dir)
    rows = [("item", "state", "suggested verdict", "steps ok/total", "finished")]
    for item in core.ITEM_IDS:
        record = recorder.read(item)
        if record is None:
            rows.append((item, "no evidence", core.UNCONFIRMED, "-", "-"))
            continue
        steps = record.get("steps") or []
        judged = [s for s in steps if isinstance(s, dict) and s.get("ok") is not None]
        passed = sum(1 for s in judged if s.get("ok") is True)
        rows.append(
            (
                item,
                "recorded",
                str(record.get("verdict_suggestion", core.UNCONFIRMED)),
                f"{passed}/{len(judged)}",
                str(record.get("finished", "-")),
            )
        )
    widths = [max(len(row[col]) for row in rows) for col in range(5)]
    for row in rows:
        print(
            " | ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)), file=out
        )
    print(
        "The suggested verdict is a hint. Write the result in docs/spike/github-contract-p.md "
        "by hand after reading the evidence. S1 and S12 of that report are done by hand.",
        file=out,
    )
    return EXIT_OK


def _dry_run(
    cfg: core.SpikeConfig, items: Sequence[str], hooks: Mapping[str, core.ItemHooks], out: TextIO
) -> int:
    print("[dry-run] No request is sent and nothing is written.", file=out)
    print(
        f"api={cfg.api_base} repo={cfg.repo or '(unset)'} spike_dir={cfg.spike_dir or '(unset)'}",
        file=out,
    )
    for item in items:
        print(f"\n== {item.upper()} ==", file=out)
        print(hooks[item].describe().rstrip(), file=out)
    problems = core.check_safety(cfg, probe="k6" in items)
    if problems:
        print("\nConditions that --run would still refuse:", file=out)
        for problem in problems:
            print(f"  - {problem}", file=out)
    else:
        print("\nAll guards pass. Use --run to execute.", file=out)
    return EXIT_OK


def _setup_check(
    cfg: core.SpikeConfig,
    env: Mapping[str, str],
    now: Callable[[], float],
    sleep: Callable[[float], None],
    out: TextIO,
    err: TextIO,
    *,
    run: bool,
) -> int:
    """List what is missing. Reads only, only after the guards; a dry run sends nothing."""
    module = importlib.import_module(f"{core.PACKAGE}.s_pr")
    if not run:
        print("[dry-run] No request is sent and nothing is written.", file=out)
        print(module.describe_setup_check(), file=out)
        problems = core.check_safety(cfg)
        if problems:
            print("\nConditions that --run would still refuse:", file=out)
            for problem in problems:
                print(f"  - {problem}", file=out)
        else:
            print("\nAll guards pass. Use --run to check.", file=out)
        return EXIT_OK
    try:
        core.require_safe_to_run(cfg)
    except core.SafetyError as exc:
        print("refused: the safety guard did not pass.", file=err)
        for violation in exc.violations:
            print(f"  - {core.redact_text(violation)}", file=err)
        return EXIT_REFUSED
    ctx = core.RunContext(
        cfg=cfg, environ=env, now=now, sleep=sleep, log=lambda m: print(m, file=err)
    )
    try:
        code, text = module.run_setup_check_text(cfg, ctx)
    except core.SpikeError as exc:
        print(f"error: {core.redact_text(str(exc))}", file=err)
        return EXIT_ERROR
    print(core.redact_text(text), file=out)
    return EXIT_OK if code == 0 else EXIT_NOT_CONFIRMED


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Entry point. ``environ``, ``now``, ``sleep`` and the streams are injectable for tests."""
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    args_list = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ if environ is None else environ)

    message = _reject_secret_arguments(args_list)
    if message:
        print(f"refused: {message}", file=err)
        return EXIT_REFUSED

    if args_list and args_list[0].lower() == "report":
        from . import report

        return report.main(args_list[1:], environ=env, now=now, stdout=out, stderr=err)

    parser = build_parser()
    args, rest = parser.parse_known_args(args_list)
    items = _selected_items(args.item)

    try:
        cfg = core.load_config(
            env,
            item=args.item,
            dry_run=not args.run,
            api_base=args.api_base,
            web_base=args.web_base,
            git_base=args.git_base,
            repo=args.repo,
            app_id=args.app_id,
            client_id=args.client_id,
            installation_id=args.installation_id,
            ops_login=args.ops_login,
            learner_login=args.learner_login,
            app_key_file=args.app_key_file,
            secret_env=args.secret_env,
            secret_file=args.secret_file,
            allow_rate_limit_probe=args.allow_rate_limit_probe,
            timeout=args.timeout,
        )
    except core.ConfigError as exc:
        print(f"refused: {core.redact_text(str(exc))}", file=err)
        return EXIT_REFUSED

    if args.item == "status":
        if rest:
            parser.error(f"unrecognized arguments: {' '.join(rest)}")
        return _print_status(cfg, out)

    if args.item == "setup-check":
        if rest:
            parser.error(f"unrecognized arguments: {' '.join(rest)}")
        return _setup_check(cfg, env, now, sleep, out, err, run=args.run)

    try:
        hooks = {item: core.load_item(item) for item in items}
    except core.SpikeError as exc:
        print(f"error: {core.redact_text(str(exc))}", file=err)
        return EXIT_ERROR
    options: dict[str, Any] = {}
    item_parser = _item_parser(list(hooks.values()))
    item_args, unknown = item_parser.parse_known_args(rest)
    if unknown:
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    options.update(vars(item_args))
    cfg = dataclasses.replace(cfg, options=options)

    if not args.run:
        return _dry_run(cfg, items, hooks, out)

    probe = "k6" in items
    try:
        core.require_safe_to_run(cfg, probe=probe)
    except core.SafetyError as exc:
        print("refused: the safety guard did not pass.", file=err)
        for violation in exc.violations:
            print(f"  - {core.redact_text(violation)}", file=err)
        return EXIT_REFUSED

    recorder = core.EvidenceRecorder(cfg.spike_dir, now=now)
    code = EXIT_OK
    for item in items:
        item_cfg = dataclasses.replace(cfg, item=item)
        ctx = core.RunContext(
            cfg=item_cfg, environ=env, now=now, sleep=sleep, log=lambda m: print(m, file=err)
        )
        started = now()
        try:
            result = hooks[item].run(item_cfg, ctx)
            status = EXIT_OK if result.verdict_suggestion == core.CONFIRMED else EXIT_NOT_CONFIRMED
        except Exception as exc:  # one failing item must not stop the others
            reason = f"{type(exc).__name__}: {core.redact_text(str(exc))}"
            result = core.EvidenceResult(
                item=item.upper(),
                verdict_suggestion=core.UNCONFIRMED,
                notes=f"The run stopped with {reason}",
            )
            result.add_step(
                "the run stopped with an error",
                method="LOCAL",
                url="error",
                observed={"error": reason},
                ok=None,
            )
            status = EXIT_ERROR
        try:
            path = recorder.write(result, started=started, finished=now())
        except core.SpikeError as exc:
            print(
                f"{item.upper()}: evidence was not written: {core.redact_text(str(exc))}", file=err
            )
            code = max(code, EXIT_ERROR)
            continue
        print(f"{item.upper()}: {result.verdict_suggestion} -> {path}", file=out)
        code = max(code, status)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
