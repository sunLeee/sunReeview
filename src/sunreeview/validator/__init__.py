"""The Actions validator of the public records repository (profile P, contract 11.5).

This package must import with the standard library only: it is packed into one zipapp that
runs on a runner without sunReeview. ``register`` adds the ``ops`` subcommand to the CLI.
"""

from __future__ import annotations

import argparse
import sys

__all__ = ["register"]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ops = subparsers.add_parser("ops", help="operator tools of the records repository")
    ops_sub = ops.add_subparsers(dest="ops_command", required=True)
    init = ops_sub.add_parser(
        "init-records-repo", help="create the skeleton of a public records repository"
    )
    init.add_argument("folder", help="new folder (must be empty or missing)")
    init.add_argument("--records-repo", default="OWNER/records", help="owner/name on GitHub")
    init.add_argument("--title", default="sunReeview course", help="course title")
    init.add_argument(
        "--enroll",
        choices=("open", "closed"),
        help="open: new learners join with the join code; closed: nobody new (default: open "
        "with a join code, otherwise pending approval)",
    )
    init.add_argument(
        "--join-code",
        help="join code. An argument stays in the shell history: prefer --join-code-stdin",
    )
    init.add_argument(
        "--join-code-stdin", action="store_true", help="read the join code from one line of stdin"
    )
    init.set_defaults(handler=_run_init)
    setter = ops_sub.add_parser(
        "set-join-code",
        help="set the join code of a records folder made earlier (asks for the code)",
    )
    setter.add_argument("folder", help="the local records folder")
    setter.add_argument("--enroll", choices=("open", "closed"), default="open")
    setter.set_defaults(handler=_run_set_join_code)


MIN_COMFORTABLE_CODE_LEN = 12


def _read_code(args: argparse.Namespace, *, need: bool) -> str | None:
    """The join code from the argument, stdin or a hidden prompt (twice). ``None`` if none."""
    if getattr(args, "join_code", None):
        return str(args.join_code).strip() or None
    if getattr(args, "join_code_stdin", False):
        return sys.stdin.readline().strip() or None
    if not need:
        return None
    import getpass

    first = getpass.getpass("가입 코드: ").strip()
    if getpass.getpass("가입 코드 다시 입력: ").strip() != first:
        raise ValueError("두 입력이 다릅니다.")
    return first or None


def _warn_if_short(code: str) -> None:
    if len(code) < MIN_COMFORTABLE_CODE_LEN:
        print(
            f"warning: the code has {len(code)} characters. Anyone can guess a short code "
            "offline from the public key. Use a long one."
        )


def _keep_code_copy(code: str) -> None:
    """Save the plain code on this computer so the teacher screen can show it again.

    The key was published already, so a failure here is a warning, and it never names the code.
    """
    from sunreeview.app.join_code_store import save_join_code
    from sunreeview.app.paths import resolve_data_dir

    try:
        save_join_code(resolve_data_dir(), code)
    except OSError as exc:
        print(
            "warning: the join code was not saved on this computer "
            f"({exc.strerror or type(exc).__name__}); the teacher screen cannot show it."
        )


def _run_init(args: argparse.Namespace) -> int:
    from pathlib import Path

    from sunreeview.validator.init_repo import RepoInitError, init_records_repo

    try:
        code = _read_code(args, need=args.enroll == "open")
        written = init_records_repo(
            Path(args.folder),
            records_repo=args.records_repo,
            title=args.title,
            join_code=code,
            enrollment=args.enroll,
        )
    except (RepoInitError, ValueError) as exc:
        print(f"error: {exc}")
        return 1
    if code:
        _warn_if_short(code)
        _keep_code_copy(code)
    for rel in written:
        print(rel)
    return 0


def _run_set_join_code(args: argparse.Namespace) -> int:
    from pathlib import Path

    from sunreeview.validator.init_repo import RepoInitError, set_join_code

    try:
        code = _read_code(args, need=True)
        if code is None:
            print("error: the join code is empty")
            return 1
        written = set_join_code(Path(args.folder), code, enrollment=args.enroll)
    except (RepoInitError, ValueError) as exc:
        print(f"error: {exc}")
        return 1
    _warn_if_short(code)
    _keep_code_copy(code)
    for rel in written:
        print(rel)
    print("commit and push these files yourself; nothing was sent.")
    return 0
