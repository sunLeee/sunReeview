"""The ``.gitattributes`` of the records repository (contract 4.5, 9.7).

The records repository keeps its event files byte-exact. Two attributes do that:

* ``* -text`` turns every line-ending conversion off, so Windows ``autocrlf`` cannot
  change JSONL bytes or the offsets the sync state remembers (M4, U4).
* ``learners/**/*.jsonl merge=binary`` makes a two-sided edit of one event file a
  conflict instead of a silent merge.

``merge=union`` must never be used (9.7). This module holds the exact file content as a
constant and a checker that fails closed: a file that is not the contract content, or that
adds a rule which could change line endings or merging, is reported.

Only the standard library is used. Whether a server merge or dulwich honours these
attributes is unverified (K5); this module cannot answer that.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

GITATTRIBUTES_NAME = ".gitattributes"

RECORDS_GITATTRIBUTES = "* -text\nlearners/**/*.jsonl merge=binary\n"
"""The exact content of the records repository ``.gitattributes`` (contract 4.5)."""

REQUIRED_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("*", ("-text",)),
    ("learners/**/*.jsonl", ("merge=binary",)),
)

# Attribute names that change bytes or merge behaviour. Any extra rule that sets one of
# these could undo a required rule (the last matching rule wins), so it is a problem.
_DANGEROUS_ATTRS = frozenset(
    {"text", "eol", "crlf", "binary", "merge", "filter", "ident", "working-tree-encoding"}
)


class GitattributesError(ValueError):
    """Raised when a ``.gitattributes`` file does not match the contract."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("; ".join(problems))


def _attr_name(token: str) -> str:
    """Return the bare attribute name of ``-text``, ``!merge``, ``merge=binary``, ``text``."""
    if token[:1] in {"-", "!"}:
        token = token[1:]
    return token.split("=", 1)[0]


def check_gitattributes(content: str | bytes) -> list[str]:
    """Return the problems of a records-repository ``.gitattributes`` (empty means valid).

    Valid means: the two required rules are present with exactly the required attributes,
    the ``*`` rule comes before the ``learners`` rule, nothing sets ``merge=union``, and
    no other rule touches ``text``, ``eol``, ``crlf``, ``binary``, ``merge``, ``filter``,
    ``ident`` or ``working-tree-encoding``. The file must be UTF-8, LF only, no BOM.
    """
    problems: list[str] = []
    if isinstance(content, bytes):
        if content.startswith(b"\xef\xbb\xbf"):
            return ["file starts with a byte order mark"]
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return ["file is not valid UTF-8"]
    else:
        text = content
    if "\r" in text:
        problems.append("file contains CR; line endings must be LF")
    if text and not text.endswith("\n"):
        problems.append("file does not end with LF")

    seen: dict[str, int] = {}
    for line_no, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        tokens = line.split()
        pattern, attrs = tokens[0], tokens[1:]
        if pattern.startswith("[attr]"):
            problems.append(f"line {line_no}: macro attribute definitions are not allowed")
            continue
        if any(_attr_name(a) == "merge" and a.split("=", 1)[-1] == "union" for a in attrs):
            problems.append(f"line {line_no}: merge=union must not be used (contract 9.7)")
            continue
        required = dict(REQUIRED_RULES).get(pattern)
        if required is not None:
            if tuple(attrs) != required:
                problems.append(
                    f"line {line_no}: rule {pattern!r} must be exactly "
                    f"{pattern} {' '.join(required)}"
                )
            if pattern in seen:
                problems.append(f"line {line_no}: duplicate rule {pattern!r}")
            seen.setdefault(pattern, line_no)
            continue
        if any(_attr_name(a) in _DANGEROUS_ATTRS for a in attrs):
            problems.append(f"line {line_no}: rule {pattern!r} changes text, eol or merge handling")

    for pattern, _attrs in REQUIRED_RULES:
        if pattern not in seen:
            problems.append(f"missing required rule {pattern!r}")
    if len(seen) == len(REQUIRED_RULES) and seen["*"] > seen["learners/**/*.jsonl"]:
        problems.append("rule '*' must come before 'learners/**/*.jsonl'")
    return problems


def require_valid_gitattributes(content: str | bytes) -> None:
    """Raise ``GitattributesError`` when ``check_gitattributes`` finds a problem."""
    problems = check_gitattributes(content)
    if problems:
        raise GitattributesError(problems)


def check_gitattributes_file(root: str | os.PathLike[str]) -> list[str]:
    """Check ``<root>/.gitattributes``. A missing file or a symbolic link is a problem."""
    path = Path(root) / GITATTRIBUTES_NAME
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return [f"{GITATTRIBUTES_NAME} is missing"]
    if not stat.S_ISREG(info.st_mode):
        return [f"{GITATTRIBUTES_NAME} is not a regular file"]
    return check_gitattributes(path.read_bytes())
