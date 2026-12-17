"""``sunreeview ops init-records-repo``: the skeleton of a public records repository.

The folder follows contract 4.1 (records repository): ``.gitattributes``, ``course.json``,
``roster.yml``, ``learners/`` (created by the first pull request), plus the validator files
of profile P (11.5): the workflow and ``tools/validate.pyz``. The result is checked with
``RecordsRepo`` before the function returns.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path

from sunreeview.store import contentrepo as cr
from sunreeview.store.gitattributes import RECORDS_GITATTRIBUTES
from sunreeview.validator.build import build_pyz, read_lf_bytes

TEMPLATES = Path(__file__).resolve().parent / "templates"
_B32 = "abcdefghijklmnopqrstuvwxyz234567"


class RepoInitError(ValueError):
    """The folder cannot be created or the result does not match the contract."""


def _fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def init_records_repo(
    folder: Path, *, records_repo: str = "OWNER/records", title: str = "sunReeview course"
) -> list[str]:
    """Create the skeleton in ``folder``. Returns the relative paths written."""
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise RepoInitError(f"{folder} exists and is not an empty folder")
    if cr.RECORDS_REPO_RE.fullmatch(records_repo) is None or ".." in records_repo:
        raise RepoInitError(f"records repo {records_repo!r} is not OWNER/NAME")
    if not title.strip() or any(ord(c) < 32 for c in title):
        raise RepoInitError("title must be a non-empty single line")
    course_id = "".join(secrets.choice(_B32) for _ in range(12))
    values = {
        "course_id": course_id,
        "title": json.dumps(title)[1:-1],
        "records_repo": records_repo,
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
        target.write_bytes(data)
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
