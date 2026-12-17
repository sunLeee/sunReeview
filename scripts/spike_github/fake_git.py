"""Git smart HTTP for the fake GitHub: a real bare repository per fake repository.

The fake keeps its repositories in memory (blobs, trees, commits, refs; real git object ids).
:class:`GitMirror` copies that state into a bare repository on disk before a git client talks to
it, lets ``git http-backend`` answer the request, and reads the objects and refs a push added
back into memory. So ``git clone``, ``fetch``, ``ls-remote`` and ``push`` work against the fake
and the REST routes (``GET /repos/.../git/ref/heads/x``, tarballs, merges) see what a push wrote.

Standard library and the ``git`` command only. Nothing here talks to the network.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import zlib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, NamedTuple

__all__ = ["BackendReply", "GitMirror"]

_HERMETIC_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class BackendReply(NamedTuple):
    status: int
    headers: dict[str, str]
    body: bytes


def _git(args: list[str], *, cwd: Path | None = None, input: bytes | None = None) -> bytes:
    env = {"PATH": os.environ.get("PATH", ""), **_HERMETIC_ENV}
    done = subprocess.run(
        ["git", *args], cwd=cwd, input=input, env=env, capture_output=True, check=False
    )
    if done.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace')[:300]}")
    return done.stdout


def _identity(text: str) -> tuple[dict[str, str], int]:
    """Parse ``Name <email> 1700000000 +0000`` into a dict (name, email) and the stamp."""
    head, _, tail = text.rpartition(">")
    name, _, email = head.partition(" <")
    stamp = int((tail.split() or ["0"])[0])
    return {"name": name, "email": email}, stamp


class GitMirror:
    """The bare repositories of one fake server, below ``root``."""

    def __init__(self, root: Path, iso: Callable[[float], str]) -> None:
        self.root = root
        self._iso = iso
        # repository key -> object ids that exist in its bare repository
        self._known: dict[str, set[str]] = {}

    def path_of(self, repo: Any) -> Path:
        return self.root / repo.owner / f"{repo.name}.git"

    # ------------------------------------------------------------------ memory -> disk

    def _ensure(self, repo: Any) -> Path:
        bare = self.path_of(repo)
        if not bare.exists():
            bare.parent.mkdir(parents=True, exist_ok=True)
            _git(["init", "--bare", "-q", str(bare)])
            self._known[repo.key] = set()
        return bare

    @staticmethod
    def _write_loose(bare: Path, sha: str, kind: str, data: bytes) -> None:
        target = bare / "objects" / sha[:2] / sha[2:]
        if target.exists():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        packed = zlib.compress(f"{kind} {len(data)}".encode() + b"\0" + data, 1)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(packed)
        os.replace(tmp, target)

    def export(self, repo: Any, tree_bytes: Callable[[list[tuple[str, str, str, str]]], bytes]):
        """Write every object and ref of ``repo`` that the bare repository does not have."""
        bare = self._ensure(repo)
        known = self._known.setdefault(repo.key, set())
        for sha, data in repo.blobs.items():
            if sha not in known:
                self._write_loose(bare, sha, "blob", data)
                known.add(sha)
        for sha, entries in repo.tree_entries.items():
            if sha not in known:
                self._write_loose(bare, sha, "tree", tree_bytes(entries))
                known.add(sha)
        for sha, commit in repo.commits.items():
            if sha not in known:
                self._write_loose(bare, sha, "commit", commit.raw)
                known.add(sha)
        refs_dir = bare / "refs"
        shutil.rmtree(refs_dir, ignore_errors=True)
        (bare / "packed-refs").unlink(missing_ok=True)
        for name, sha in repo.refs.items():
            if not name.startswith("refs/") or ".." in name:
                continue
            target = bare / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(sha + "\n", encoding="ascii")
        (bare / "refs" / "heads").mkdir(parents=True, exist_ok=True)
        (bare / "refs" / "tags").mkdir(parents=True, exist_ok=True)
        (bare / "HEAD").write_text(f"ref: refs/heads/{repo.default_branch}\n", encoding="ascii")

    # ------------------------------------------------------------------ the CGI

    def backend(
        self,
        repo: Any,
        *,
        method: str,
        rest: str,
        query: str,
        headers: Mapping[str, str],
        body: bytes,
    ) -> BackendReply:
        """Run ``git http-backend`` for ``/<owner>/<name>.git<rest>``."""
        env = {
            "PATH": os.environ.get("PATH", ""),
            **_HERMETIC_ENV,
            "GIT_PROJECT_ROOT": str(self.root),
            "GIT_HTTP_EXPORT_ALL": "1",
            "REQUEST_METHOD": method,
            "PATH_INFO": f"/{repo.owner}/{repo.name}.git{rest}",
            "QUERY_STRING": query,
            "CONTENT_TYPE": headers.get("content-type", ""),
            "CONTENT_LENGTH": str(len(body)),
            "REMOTE_USER": "x-access-token",
            "REMOTE_ADDR": "127.0.0.1",
        }
        for name, variable in (
            ("content-encoding", "HTTP_CONTENT_ENCODING"),
            ("git-protocol", "GIT_PROTOCOL"),
        ):
            if headers.get(name):
                env[variable] = headers[name]
        done = subprocess.run(
            ["git", "http-backend"], input=body, env=env, capture_output=True, check=False
        )
        raw = done.stdout
        split, gap = raw.find(b"\r\n\r\n"), 4
        if split < 0:
            split, gap = raw.find(b"\n\n"), 2
        if split < 0:
            return BackendReply(500, {}, b"git http-backend gave no answer")
        status, out = 200, {}
        for line in raw[:split].decode("latin-1").splitlines():
            name, _, value = line.partition(":")
            if name.strip().lower() == "status":
                status = int(value.split()[0])
            elif name.strip():
                out[name.strip()] = value.strip()
        return BackendReply(status, out, raw[split + gap :])

    # ------------------------------------------------------------------ disk -> memory

    def import_changes(self, repo: Any, commit_cls: Any) -> int:
        """Read what a push added (objects and refs) into ``repo``. Returns new object count."""
        bare = self._ensure(repo)
        known = self._known.setdefault(repo.key, set())
        listing = _git(["rev-list", "--objects", "--all"], cwd=bare).decode().splitlines()
        wanted = [line.split()[0] for line in listing if line and line.split()[0] not in known]
        added = 0
        if wanted:
            added = self._read_objects(bare, repo, wanted, commit_cls)
            known.update(wanted)
        refs: dict[str, str] = {}
        for line in (
            _git(["for-each-ref", "--format=%(objectname) %(refname)"], cwd=bare)
            .decode()
            .splitlines()
        ):
            sha, _, name = line.partition(" ")
            refs[name] = sha
        repo.refs.clear()
        repo.refs.update(refs)
        return added

    def _read_objects(self, bare: Path, repo: Any, shas: list[str], commit_cls: Any) -> int:
        stream = _git(["cat-file", "--batch"], cwd=bare, input=("\n".join(shas) + "\n").encode())
        pos, trees, commits = 0, {}, {}
        while pos < len(stream):
            end = stream.index(b"\n", pos)
            sha, kind, size_text = stream[pos:end].decode().split()
            size = int(size_text)
            data = stream[end + 1 : end + 1 + size]
            pos = end + 1 + size + 1
            if kind == "blob":
                repo.blobs[sha] = data
            elif kind == "tree":
                trees[sha] = data
            elif kind == "commit":
                commits[sha] = data
        for sha, data in trees.items():
            repo.tree_entries[sha] = self._parse_tree(data)
        for sha in trees:
            self._flatten(repo, sha)
        for sha, data in commits.items():
            repo.commits[sha] = self._parse_commit(sha, data, commit_cls)
        return len(shas)

    @staticmethod
    def _parse_tree(data: bytes) -> list[tuple[str, str, str, str]]:
        entries, pos = [], 0
        while pos < len(data):
            space = data.index(b" ", pos)
            nul = data.index(b"\0", space)
            mode = data[pos:space].decode()
            name = data[space + 1 : nul].decode("utf-8", "replace")
            sha = data[nul + 1 : nul + 21].hex()
            kind = "tree" if mode == "40000" else ("commit" if mode == "160000" else "blob")
            entries.append((mode.zfill(6), kind, name, sha))
            pos = nul + 21
        return sorted(entries, key=lambda e: e[2])

    def _flatten(self, repo: Any, sha: str) -> dict[str, tuple[str, str]]:
        if sha in repo.trees:
            return repo.trees[sha]
        flat: dict[str, tuple[str, str]] = {}
        for mode, kind, name, child in repo.tree_entries.get(sha, []):
            if kind == "tree":
                for path, entry in self._flatten(repo, child).items():
                    flat[f"{name}/{path}"] = entry
            elif kind == "blob":
                flat[name] = (mode, child)
        repo.trees[sha] = flat
        return flat

    def _parse_commit(self, sha: str, data: bytes, commit_cls: Any) -> Any:
        head, _, message = data.decode("utf-8", "replace").partition("\n\n")
        tree, parents = "", []
        author = committer = {"name": "", "email": ""}
        a_stamp = c_stamp = 0
        for line in head.splitlines():
            key, _, value = line.partition(" ")
            if key == "tree":
                tree = value
            elif key == "parent":
                parents.append(value)
            elif key == "author":
                author, a_stamp = _identity(value)
            elif key == "committer":
                committer, c_stamp = _identity(value)
        author = {**author, "date": self._iso(a_stamp)}
        committer = {**committer, "date": self._iso(c_stamp)}
        return commit_cls(sha, tree, parents, message, author, committer, c_stamp, raw=data)
