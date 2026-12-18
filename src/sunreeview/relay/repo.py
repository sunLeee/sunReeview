"""The relay's server clone of the records repository, driven with plain ``git`` commands.

Contract 11.4 and 9.5: the relay commits learner data on ``learner/<id>`` branches of its own
clone, merges them into ``main`` with ``--no-ff`` and pushes all changed refs with one
``git push``. It does not use the GitHub REST API for learner commits.

Rules kept here:

* ``remote`` is a URL or a local (bare) path. Credentials never enter the URL or
  ``.git/config``. ``GitCredentials.git_env()`` is asked before every fetch, push and clone
  and goes only into the environment of that one child process.
* Error messages are scrubbed of the credential values.
* The clone's working tree is clean between operations. All operations run one at a time
  (the caller holds the ``SerialGate``).
* ``main`` of the clone is rebuilt from ``origin/main`` at the start of each flush, so an
  unpushed merge never outlives a failed flush. The learner branches keep the data.

ASSUMPTION(S6): the server clone, ``git merge --no-ff`` and one ``git push --atomic`` of
several refs work against a GitHub private repository the way they do against a local bare
repository. GitHub's rate limits for pushes (S11) are not modelled.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sunreeview.relay.credentials import GitCredentials, NoCredentials
from sunreeview.store.fsutil import CREATE_NO_WINDOW, replace_file

BRANCH_RE = re.compile(r"learner/([1-9][0-9]{0,15})")
RELAY_NAME = "sunreeview-relay"
RELAY_EMAIL = "relay@localhost"


class GitError(RuntimeError):
    """A git command failed. The message has no credential values."""


@dataclass(frozen=True, slots=True)
class LearnerView:
    """Read-only view of ``learners/<id>/`` at one ref."""

    repo: RecordsClone
    learner_id: int
    ref: str

    def _path(self, rel: str) -> str:
        return f"learners/{self.learner_id}/{rel}"

    def read(self, rel: str) -> bytes | None:
        return self.repo.read_blob(self.ref, self._path(rel))

    def entries(self) -> dict[str, tuple[int, str]]:
        """Relative path to ``(size, blob id)`` of every file in the learner folder."""
        prefix = f"learners/{self.learner_id}/"
        out = self.repo.git("ls-tree", "-r", "-l", "-z", self.ref, "--", prefix)
        found: dict[str, tuple[int, str]] = {}
        for entry in out.decode("utf-8", "surrogateescape").split("\0"):
            if not entry:
                continue
            meta, _, path = entry.partition("\t")
            fields = meta.split()
            if len(fields) == 4 and path.startswith(prefix) and fields[3].isdigit():
                found[path[len(prefix) :]] = (int(fields[3]), fields[2])
        return found

    def sizes(self) -> dict[str, int]:
        """Relative path to size of every file in the learner folder."""
        return {rel: size for rel, (size, _) in self.entries().items()}


class RecordsClone:
    def __init__(
        self,
        remote: str,
        clone_dir: Path,
        *,
        credentials: GitCredentials | None = None,
        main: str = "main",
        git: str = "git",
    ) -> None:
        self.remote = remote
        self.clone_dir = Path(clone_dir)
        self.credentials: GitCredentials = credentials or NoCredentials()
        self.main = main
        self.git_bin = git

    # -- running git ------------------------------------------------------

    def _env(self, extra: Mapping[str, str], identity: tuple[str, str] | None) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GIT_ASKPASS="true",
            LC_ALL="C",
        )
        name, email = identity or (RELAY_NAME, RELAY_EMAIL)
        env.update(
            GIT_AUTHOR_NAME=name,
            GIT_AUTHOR_EMAIL=email,
            GIT_COMMITTER_NAME=name,
            GIT_COMMITTER_EMAIL=email,
        )
        env.update(extra)
        return env

    def run(
        self,
        *args: str,
        creds: bool = False,
        check: bool = True,
        identity: tuple[str, str] | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        extra = self.credentials.git_env() if creds else {}
        secrets = [v for v in extra.values() if len(v) >= 6]
        try:
            proc = subprocess.run(
                [self.git_bin, "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", *args],
                cwd=cwd or self.clone_dir,
                env=self._env(extra, identity),
                capture_output=True,
                check=False,
                timeout=300,
                creationflags=CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitError(_scrub(f"git {args[0]} did not run: {exc}", secrets)) from None
        if check and proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise GitError(_scrub(f"git {args[0]} failed: {err}", secrets))
        return proc

    def git(self, *args: str) -> bytes:
        return self.run(*args).stdout

    def _text(self, *args: str) -> str:
        return self.git(*args).decode("utf-8", "replace").strip()

    # -- clone and read ---------------------------------------------------

    def ensure_clone(self) -> None:
        if (self.clone_dir / ".git").exists():
            return
        self.clone_dir.parent.mkdir(parents=True, exist_ok=True)
        self.run(
            "clone",
            "--quiet",
            self.remote,
            str(self.clone_dir),
            creds=True,
            cwd=self.clone_dir.parent,
        )
        self.run("checkout", "-q", self.main)

    def rev(self, ref: str) -> str | None:
        proc = self.run("rev-parse", "--verify", "-q", ref + "^{commit}", check=False)
        return proc.stdout.decode().strip() if proc.returncode == 0 else None

    def read_blob(self, ref: str, path: str) -> bytes | None:
        proc = self.run("cat-file", "blob", f"{ref}:{path}", check=False)
        return proc.stdout if proc.returncode == 0 else None

    def read_main(self, path: str) -> bytes | None:
        return self.read_blob(f"refs/heads/{self.main}", path)

    def branch_name(self, learner_id: int) -> str:
        return f"learner/{learner_id}"

    def has_branch(self, learner_id: int) -> bool:
        return self.rev(f"refs/heads/{self.branch_name(learner_id)}") is not None

    def view(self, learner_id: int) -> LearnerView:
        """The learner folder at the branch tip, or at ``main`` when there is no branch."""
        ref = (
            f"refs/heads/{self.branch_name(learner_id)}"
            if self.has_branch(learner_id)
            else f"refs/heads/{self.main}"
        )
        return LearnerView(self, learner_id, ref)

    def is_ancestor(self, older: str, newer: str) -> bool:
        proc = self.run("merge-base", "--is-ancestor", older, newer, check=False)
        if proc.returncode in (0, 1):
            return proc.returncode == 0
        raise GitError("git merge-base failed")

    # -- write ------------------------------------------------------------

    def _checkout(self, *args: str) -> None:
        self.run("clean", "-fdq")
        self.run("checkout", "-q", "-f", *args)

    def commit_learner(
        self, learner_id: int, files: Mapping[str, bytes], message: str
    ) -> str | None:
        """Commit ``files`` (relative to the learner folder) on ``learner/<id>``.

        The branch is created from ``main`` when it does not exist. Returns the new commit,
        or ``None`` when nothing changed.
        """
        branch = self.branch_name(learner_id)
        if self.has_branch(learner_id):
            self._checkout(branch)
        else:
            self._checkout("-b", branch, self.main)
        rels: list[str] = []
        for rel, data in files.items():
            rel_path = f"learners/{learner_id}/{rel}"
            target = self.clone_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f".{target.name}.tmp")
            tmp.write_bytes(data)
            replace_file(tmp, target)
            rels.append(rel_path)
        self.run("add", "--", *rels)
        if self.run("diff", "--cached", "--quiet", check=False).returncode == 0:
            return None
        identity = (f"learner-{learner_id}", f"{learner_id}@users.noreply.github.com")
        self.run("commit", "-q", "-m", message, identity=identity)
        return self._text("rev-parse", "HEAD")

    def merge_learner(self, learner_id: int) -> str:
        """Merge ``learner/<id>`` into ``main`` with ``--no-ff``.

        Returns ``merged``, ``noop`` (already in ``main``) or ``conflict`` (aborted).
        """
        branch = self.branch_name(learner_id)
        if self.is_ancestor(f"refs/heads/{branch}", f"refs/heads/{self.main}"):
            return "noop"
        self._checkout(self.main)
        proc = self.run(
            "merge", "--no-ff", "--no-edit", "-m", f"Merge {branch}", branch, check=False
        )
        if proc.returncode == 0:
            return "merged"
        self.run("merge", "--abort", check=False)
        self.run("reset", "-q", "--hard", "HEAD", check=False)
        return "conflict"

    def delete_branch(self, learner_id: int) -> None:
        self._checkout(self.main)
        self.run("branch", "-D", self.branch_name(learner_id), check=False)

    # -- remote -----------------------------------------------------------

    def origin_main(self) -> str:
        return f"refs/remotes/origin/{self.main}"

    def fetch(self) -> None:
        self.run("fetch", "--quiet", "origin", creds=True)

    def adopt_remote_branches(self) -> None:
        """Create or fast-forward local ``learner/<id>`` branches from ``origin``."""
        self._checkout(self.main)
        out = self._text(
            "for-each-ref", "--format=%(refname) %(objectname)", "refs/remotes/origin/learner/"
        )
        for line in out.splitlines():
            ref, _, sha = line.partition(" ")
            name = ref.removeprefix("refs/remotes/origin/")
            if BRANCH_RE.fullmatch(name) is None:
                continue
            local = self.rev(f"refs/heads/{name}")
            if local is None or (local != sha and self.is_ancestor(local, sha)):
                self.run("update-ref", f"refs/heads/{name}", sha)

    def reset_main(self) -> None:
        self._checkout(self.main)
        self.run("reset", "-q", "--hard", self.origin_main())

    def unmerged_learners(self) -> list[int]:
        out = self._text(
            "for-each-ref",
            "--format=%(refname:short)",
            f"--no-merged=refs/heads/{self.main}",
            "refs/heads/learner/",
        )
        ids = []
        for name in out.splitlines():
            match = BRANCH_RE.fullmatch(name)
            if match:
                ids.append(int(match.group(1)))
        return sorted(ids)

    def refs_to_push(self) -> list[str]:
        """Branches whose local tip is not yet on ``origin`` (and not behind it)."""
        local = self._refs("refs/heads/")
        remote = self._refs("refs/remotes/origin/")
        todo: list[str] = []
        for name, sha in sorted(local.items()):
            if name != self.main and BRANCH_RE.fullmatch(name) is None:
                continue
            theirs = remote.get(name)
            if theirs is None or (theirs != sha and not self.is_ancestor(sha, theirs)):
                todo.append(name)
        return todo

    def _refs(self, prefix: str) -> dict[str, str]:
        out = self._text("for-each-ref", "--format=%(refname) %(objectname)", prefix)
        refs: dict[str, str] = {}
        for line in out.splitlines():
            ref, _, sha = line.partition(" ")
            refs[ref.removeprefix(prefix)] = sha
        return refs

    def push(self, branches: list[str]) -> str:
        """One ``git push --atomic`` of all ``branches``: ``ok``, ``rejected`` or ``error``."""
        specs = [f"refs/heads/{b}:refs/heads/{b}" for b in branches]
        proc = self.run("push", "--atomic", "--quiet", "origin", *specs, creds=True, check=False)
        if proc.returncode == 0:
            return "ok"
        err = proc.stderr.decode("utf-8", "replace").lower()
        if "rejected" in err or "non-fast-forward" in err or "fetch first" in err:
            return "rejected"
        return "error"


def _scrub(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, "***")
    return text
