"""``sunreeview ops init-records-repo``: the skeleton of a public records repository.

The folder follows contract 4.1 (records repository): ``.gitattributes``, ``course.json``,
``roster.yml``, ``learners/`` (created by the first pull request), plus the validator files
of profile P (11.5): the workflow and ``tools/validate.pyz``. The result is checked with
``RecordsRepo`` before the function returns.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path

from sunreeview.store import contentrepo as cr
from sunreeview.store.fsutil import O_BINARY
from sunreeview.store.gitattributes import RECORDS_GITATTRIBUTES
from sunreeview.validator.build import build_pyz, read_lf_bytes
from sunreeview.validator.join import join_public_key

TEMPLATES = Path(__file__).resolve().parent / "templates"
_B32 = "abcdefghijklmnopqrstuvwxyz234567"
# The literal owner of the documented default and of the docs examples (OWNER/NAME).
PLACEHOLDER_OWNER = "OWNER"


class RepoInitError(ValueError):
    """The folder cannot be created or the result does not match the contract."""


def _fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def _write_new(path: Path, data: bytes) -> None:
    """Write bytes as they are (LF stays LF; ``O_BINARY`` stops text mode on Windows)."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def init_records_repo(
    folder: Path,
    *,
    records_repo: str,
    title: str = "sunReeview course",
    join_code: str | None = None,
    enrollment: str | None = None,
) -> list[str]:
    """Create the skeleton in ``folder``. Returns the relative paths written.

    ``join_code`` sets the public key of the open enrollment (it is not stored). ``enrollment``
    is ``open``, ``closed`` or ``pending``; the default is ``open`` with a code, else ``pending``.
    """
    mode = enrollment or ("open" if join_code else "pending")
    if mode not in cr.ENROLLMENT_MODES:
        raise RepoInitError(f"enrollment must be one of {list(cr.ENROLLMENT_MODES)}")
    if mode == "open" and not join_code:
        raise RepoInitError("enrollment open needs a join code")
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise RepoInitError(f"{folder} exists and is not an empty folder")
    if cr.RECORDS_REPO_RE.fullmatch(records_repo) is None or ".." in records_repo:
        raise RepoInitError(f"records repo {records_repo!r} is not OWNER/NAME")
    if records_repo.split("/", 1)[0] == PLACEHOLDER_OWNER:
        # Learner clients would point at a repository that does not exist (404 much later).
        raise RepoInitError(
            "--records-repo needs the real GitHub repository (owner/name), "
            f"not the placeholder {records_repo!r}"
        )
    if not title.strip() or any(ord(c) < 32 for c in title):
        raise RepoInitError("title must be a non-empty single line")
    course_id = "".join(secrets.choice(_B32) for _ in range(12))
    values = {
        "course_id": course_id,
        "title": json.dumps(title)[1:-1],
        "records_repo": records_repo,
        "enrollment_mode": mode,
        "join_public_key": json.dumps(join_public_key(join_code) if join_code else None),
    }
    md_values = {**values, "title": title}

    files: dict[str, bytes] = {
        ".gitattributes": RECORDS_GITATTRIBUTES.encode("utf-8"),
        "course.json": _fill((TEMPLATES / "course.json").read_text("utf-8"), values).encode(),
        "roster.yml": read_lf_bytes(TEMPLATES / "roster.yml"),
        "README.md": _fill((TEMPLATES / "README.md").read_text("utf-8"), md_values).encode(),
        ".github/workflows/validate-records.yml": read_lf_bytes(TEMPLATES / "validate-records.yml"),
    }
    folder.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_new(target, data)
    build_pyz(folder / "tools" / "validate.pyz")
    problems = check_skeleton(folder)
    if problems:
        raise RepoInitError("; ".join(problems))
    return sorted([*files, "tools/validate.pyz"])


def check_skeleton(folder: Path) -> list[str]:
    """Problems of the skeleton against contract 4.1 and 11.5 (empty means fine)."""
    repo = cr.RecordsRepo(folder)
    problems = list(repo.check_gitattributes())
    try:
        course = repo.course()
        repo.roster()
    except (cr.RepoFormatError, OSError) as exc:
        return [*problems, f"course.json or roster.yml: {exc}"]
    if course.transport != "pr":
        problems.append("course.json transport must be pr")
    for rel in (".github/workflows/validate-records.yml", "tools/validate.pyz", "README.md"):
        if not (folder / rel).is_file():
            problems.append(f"missing {rel}")
    return problems


_MODE_LINE_RE = re.compile(r'^([ \t]*)"enrollment_mode":[ \t]*"[a-z]+"(,?)[ \t]*$', re.MULTILINE)
_KEY_LINE_RE = re.compile(
    r'^([ \t]*)"join_public_key":[ \t]*(?:null|"[0-9a-f]*")(,?)[ \t]*$', re.MULTILINE
)


def set_join_code(folder: Path, code: str, *, enrollment: str = "open") -> list[str]:
    """Change ``join_public_key`` and ``enrollment_mode`` of ``course.json`` in ``folder``.

    Every other byte of ``course.json`` stays. ``tools/validate.pyz`` is rebuilt when the
    folder has one, because an older archive does not know the open enrollment. Only the local
    folder changes; the operator commits and pushes. Returns the relative paths written.
    """
    if enrollment not in cr.ENROLLMENT_MODES:
        raise RepoInitError(f"enrollment must be one of {list(cr.ENROLLMENT_MODES)}")
    path = folder / "course.json"
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RepoInitError(f"cannot read {path}: {exc}") from exc
    key_json = json.dumps(join_public_key(code))
    mode_match = _MODE_LINE_RE.search(text)
    if mode_match is None:
        raise RepoInitError("course.json has no enrollment_mode line to change")
    text = _MODE_LINE_RE.sub(
        lambda m: f'{m.group(1)}"enrollment_mode": "{enrollment}"{m.group(2)}', text, count=1
    )
    if _KEY_LINE_RE.search(text):
        text = _KEY_LINE_RE.sub(
            lambda m: f'{m.group(1)}"join_public_key": {key_json}{m.group(2)}', text, count=1
        )
    else:  # a course.json made before the open enrollment: add the line after enrollment_mode
        text = _MODE_LINE_RE.sub(
            lambda m: (
                f'{m.group(0)}\n{m.group(1)}"join_public_key": {key_json}{m.group(2)}'
                if m.group(2)
                else f'{m.group(0)},\n{m.group(1)}"join_public_key": {key_json}'
            ),
            text,
            count=1,
        )
    try:
        cr.Course.loads(text)
    except cr.RepoFormatError as exc:
        raise RepoInitError(f"the new course.json would be invalid: {exc.detail}") from exc
    _write_new(path, text.encode("utf-8"))
    written = ["course.json"]
    pyz = folder / "tools" / "validate.pyz"
    if pyz.is_file():
        build_pyz(pyz)
        written.append("tools/validate.pyz")
    return written
