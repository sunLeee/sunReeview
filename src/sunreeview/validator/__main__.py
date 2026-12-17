"""``python -m sunreeview.validator``: one sweep over the open pull requests.

    python -m sunreeview.validator --repo OWNER/NAME --api-base URL --token-env GITHUB_TOKEN --once

Exit codes: 0 when the sweep ran (rejections are results, not failures), 1 when a request
failed, 2 for a usage error. The token is read from the environment variable named by
``--token-env`` and is never printed.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence

from sunreeview.validator.github_api import GitHubAPI, GitHubError
from sunreeview.validator.pr import Validator


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m sunreeview.validator")
    p.add_argument("--repo", required=True, help="records repository, OWNER/NAME")
    p.add_argument("--api-base", default="https://api.github.com")
    p.add_argument("--token-env", default="GITHUB_TOKEN", help="name of the token variable")
    p.add_argument("--base", default="main", help="branch the pull requests aim at")
    p.add_argument("--once", action="store_true", help="run one sweep and exit")
    p.add_argument("--interval-s", type=int, default=300, help="pause between sweeps")
    return p


def main(
    argv: Sequence[str] | None = None,
    *,
    now_ms: Callable[[], int] | None = None,
    log: Callable[[str], None] = print,
) -> int:
    try:
        args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    token = os.environ.get(args.token_env, "")
    if not token:
        log(f"error: environment variable {args.token_env} is empty")
        return 2
    validator = Validator(
        GitHubAPI(args.api_base, token), args.repo, base=args.base, now_ms=now_ms, log=log
    )
    while True:
        try:
            outcomes = validator.run_once()
        except GitHubError as exc:
            log(f"error: {exc}")
            return 1
        if args.once:
            return 1 if any(o.status == "error" for o in outcomes) else 0
        time.sleep(max(args.interval_s, 60))


if __name__ == "__main__":
    sys.exit(main())
