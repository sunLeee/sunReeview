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
    init.add_argument("--records-repo", required=True, help="owner/name of the GitHub repository")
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
    _print_next_steps(args.records_repo, args.enroll or ("open" if code else "pending"))
    return 0


def _print_next_steps(records_repo: str, enrollment: str) -> None:
    """What the teacher does after the folder exists (the README of the folder has more)."""
    joining = {
        "open": "학습자는 앱에서 가입 코드를 입력하면 자동으로 명단에 들어갑니다.",
        "closed": "새 학습자는 받지 않습니다. 명단에 있는 학습자만 기록을 올립니다.",
        "pending": "학습자는 roster.yml 에 숫자 id 로 직접 추가해야 합니다 "
        "(https://api.github.com/users/<로그인> 에서 id 를 봅니다).",
    }[enrollment]
    print(
        "\n다음 단계 (아무것도 보내지 않았습니다. 직접 합니다):\n"
        f"1. 이 폴더를 GitHub 공개 저장소 {records_repo} 로 올립니다 (commit 후 push).\n"
        "2. 그 저장소의 Settings, Actions, General 에서 Actions 를 켜고 "
        'Workflow permissions 를 "Read and write" 로 둡니다.\n'
        "3. main 의 force-push 와 삭제를 막는 ruleset 을 둡니다.\n"
        f"4. {joining}\n"
        f"5. 학습자에게 앱과 저장소 주소 {records_repo} 를 알려 줍니다."
    )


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
