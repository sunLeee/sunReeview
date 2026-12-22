"""The operator app keeps its own copy of the public records repository (contract 11.5).

There is no server, so the operator app updates the clone itself. ``RecordsMirror`` does it
in one of two ways:

* with a ``git`` binary: ``clone`` the first time, then ``fetch`` and a fast-forward only
  merge. When the history of ``main`` was rewritten (force push, contract 11.4 item 7) the
  mirror stops, keeps the last good working tree and reports ``history_changed``.
* without ``git``: the snapshot of ``main`` from ``GET /repos/{o}/{r}/tarball/{ref}`` is
  checked (path escape, links, sizes) in a staging folder and then applied file by file.

The repository is public, so no token is needed. A token only widens the rate limit; it is
sent to the API host only and never written to a file, a log line or an error text.

``refresh`` never raises: the outcome and the error are in the returned ``MirrorResult`` and
in ``status()``. A failed refresh never touches the folder, so the dashboard keeps showing the
last good state.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, Any, BinaryIO

from sunreeview.store.fsutil import CREATE_NO_WINDOW, replace_file

logger = logging.getLogger(__name__)

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_BRANCH = "main"
DEFAULT_INTERVAL_MINUTES = 30
STALE_GRACE_SECONDS = 60
MAX_DOWNLOAD_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_FILES = 200_000
GIT_TIMEOUT_SECONDS = 600
HTTP_TIMEOUT_SECONDS = 60

REPO_SPEC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_LEARNER_PATH_RE = re.compile(r"^learners/([1-9][0-9]{0,15})(?:/|$)")

# Codes shown on the operator screen (the text is Korean in ops.js, keyed by the code).
E_HISTORY = "history_changed"
E_GIT = "git_failed"
E_NETWORK = "network"
E_RATE = "rate_limited"
E_ARCHIVE = "bad_archive"
E_TOO_LARGE = "too_large"
E_FOLDER = "bad_folder"


class MirrorError(Exception):
    """A refresh failed. ``code`` is stable; ``message`` is short and never has a token."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class MirrorLimits:
    max_download: int = MAX_DOWNLOAD_BYTES
    max_total: int = MAX_TOTAL_BYTES
    max_file: int = MAX_FILE_BYTES
    max_files: int = MAX_FILES


@dataclass(slots=True)
class MirrorResult:
    status: str  # "updated", "unchanged" or "error"
    commit: str | None = None
    changed_learners: list[int] = field(default_factory=list)
    other_changed: bool = False
    error: MirrorError | None = None


def parse_repo_spec(spec: str) -> tuple[str, str] | None:
    """``owner/name`` (or a github.com URL of it) as a pair, else ``None``."""
    text = spec.strip()
    match = re.match(r"^https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$", text)
    if match:
        text = f"{match.group(1)}/{match.group(2)}"
    if REPO_SPEC_RE.fullmatch(text) is None:
        return None
    owner, name = text.split("/")
    return owner, name


def repo_url_of(spec: str) -> str:
    """The clone URL for ``owner/name``; any other text (a URL or a path) is kept as is."""
    pair = parse_repo_spec(spec)
    return f"https://github.com/{pair[0]}/{pair[1]}.git" if pair else spec


class GithubTarball:
    """``GET /repos/{o}/{r}/tarball/{ref}`` as a byte stream. ``api_base`` is injected."""

    def __init__(
        self,
        repo: str,
        *,
        api_base: str = DEFAULT_API_BASE,
        token: str | None = None,
        timeout: float = HTTP_TIMEOUT_SECONDS,
    ) -> None:
        if parse_repo_spec(repo) is None:
            raise ValueError("repo must look like owner/name")
        if not api_base.startswith(("http://", "https://")):
            raise ValueError("api_base must be an http(s) URL")
        self.repo = repo
        self.api_base = api_base.rstrip("/")
        self._token = token or None
        self._timeout = timeout

    def open(self, ref: str) -> BinaryIO:
        quoted = urllib.parse.quote(ref, safe="")
        url = f"{self.api_base}/repos/{self.repo}/tarball/{quoted}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "sunreeview-ops",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        opener = urllib.request.build_opener(_NoAuthOnRedirect())
        try:
            response: BinaryIO = opener.open(
                urllib.request.Request(url, headers=headers), timeout=self._timeout
            )
            return response
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429) and exc.headers.get("X-RateLimit-Remaining") == "0":
                raise MirrorError(E_RATE, "GitHub rate limit reached; try again later.") from None
            raise MirrorError(E_NETWORK, f"GitHub answered HTTP {exc.code}.") from None
        except (urllib.error.URLError, OSError, ValueError):
            raise MirrorError(E_NETWORK, "Could not reach GitHub.") from None


class _NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """The tarball URL redirects to another host: do not forward the token there."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if (
            new is not None
            and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc
        ):
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


class _LimitedReader:
    """File-like wrapper that stops a download at ``limit`` bytes."""

    def __init__(self, raw: BinaryIO, limit: int) -> None:
        self._raw, self._left = raw, limit

    def read(self, size: int = -1) -> bytes:
        want = 1 << 16 if size is None or size < 0 else size
        data = self._raw.read(min(want, self._left + 1))
        if len(data) > self._left:
            raise MirrorError(E_TOO_LARGE, "The archive is larger than the download limit.")
        self._left -= len(data)
        return data


class RecordsMirror:
    """Keeps ``folder`` equal to ``main`` of the records repository."""

    def __init__(
        self,
        repo_url: str,
        folder: Path,
        *,
        git: str | None = "git",
        api: GithubTarball | None = None,
        branch: str = DEFAULT_BRANCH,
        token: str | None = None,
        interval_minutes: int = DEFAULT_INTERVAL_MINUTES,
        state_path: Path | None = None,
        limits: MirrorLimits | None = None,
        now_ms: Callable[[], int] | None = None,
        on_change: Callable[[MirrorResult], None] | None = None,
    ) -> None:
        self.repo_url = repo_url
        self.folder = Path(folder)
        self._git = git
        self._api = api
        self.branch = branch
        self._token = token or None
        self.interval_minutes = max(1, int(interval_minutes))
        self._limits = limits or MirrorLimits()
        self._now_ms = now_ms or (lambda: int(time.time() * 1000))
        self.on_change = on_change
        self._state_path = state_path or self.folder.with_name(f".{self.folder.name}.mirror.json")
        self._lock = threading.Lock()
        self._refreshing = False
        self._state: dict[str, Any] = self._load_state()
        self.folder.mkdir(parents=True, exist_ok=True)

    # ----- status ------------------------------------------------------------------------

    def _load_state(self) -> dict[str, Any]:
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_state(self) -> None:
        tmp = self._state_path.with_name(self._state_path.name + ".tmp")
        try:
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(self._state, sort_keys=True), encoding="utf-8", newline="\n")
            replace_file(tmp, self._state_path)
        except OSError as exc:
            # The mirror goes on in memory; after a restart it starts from the old position.
            logger.warning("the mirror state could not be saved: %s", type(exc).__name__)
            with contextlib.suppress(OSError):
                tmp.unlink()

    def set_interval(self, minutes: int) -> None:
        self.interval_minutes = max(1, int(minutes))

    def status(self) -> dict[str, Any]:
        """What the operator screen shows. No path of this machine, no token."""
        now = self._now_ms()
        fetched = self._state.get("fetched_at")
        limit_ms = self.interval_minutes * 60_000 + STALE_GRACE_SECONDS * 1000
        return {
            "configured": True,
            "mode": self._state.get("mode"),
            "commit": self._state.get("commit"),
            "last_merge_at": self._state.get("last_merge_at"),
            "fetched_at": fetched,
            "attempted_at": self._state.get("attempted_at"),
            "interval_minutes": self.interval_minutes,
            "stale": fetched is None or now - fetched > limit_ms,
            "error": self._state.get("error"),
            "refreshing": self._refreshing,
            "changed_learners": self._state.get("changed_learners", []),
        }

    # ----- refresh -----------------------------------------------------------------------

    def refresh(self) -> MirrorResult:
        """Fetch now. Never raises. A second call during a refresh waits for the first."""
        with self._lock:
            self._refreshing = True
            try:
                result = self._refresh()
            except MirrorError as exc:
                result = MirrorResult("error", error=exc)
            except Exception as exc:  # the loop must live on; the cause goes to the log
                logger.error("the records mirror failed unexpectedly:\n%s", self._scrubbed(exc))
                result = MirrorResult("error", error=MirrorError(E_FOLDER, "Unexpected failure."))
            finally:
                self._refreshing = False
            now = self._now_ms()
            self._state["attempted_at"] = now
            if result.status == "error" and result.error is not None:
                self._state["error"] = {"code": result.error.code, "message": result.error.message}
            else:
                self._state.update(error=None, fetched_at=now)
                if result.commit:
                    self._state["commit"] = result.commit
                if result.status == "updated":
                    self._state["changed_learners"] = result.changed_learners
            self._save_state()
        if result.status == "updated" and self.on_change is not None:
            self.on_change(result)
        return result

    def _scrubbed(self, exc: BaseException) -> str:
        """The traceback of ``exc`` as text, with the token (if any) replaced."""
        text = "".join(traceback.format_exception(exc))
        return text.replace(self._token, "***") if self._token else text

    def _git_path(self) -> str | None:
        return shutil.which(self._git) if self._git else None

    def _refresh(self) -> MirrorResult:
        git = self._git_path()
        is_clone = (self.folder / ".git").exists()
        if git is not None:
            return self._refresh_git(git, is_clone)
        if is_clone:
            raise MirrorError(E_GIT, "This folder is a git clone but git is not available.")
        if self._api is None:
            raise MirrorError(E_GIT, "Neither git nor the GitHub API is available.")
        return self._refresh_tarball(self._api)

    # ----- git ---------------------------------------------------------------------------

    def _run_git(
        self, git: str, *args: str, cwd: Path | None = None, ok: tuple[int, ...] = (0,)
    ) -> subprocess.CompletedProcess[str]:
        cmd = [
            git,
            "-c",
            "core.symlinks=false",
            "-c",
            # Windows git defaults to autocrlf=true, which would turn LF files into CRLF ones
            # (2026-12-17 decision: Windows support). Records files are LF only by contract.
            "core.autocrlf=false",
            "-c",
            f"core.hooksPath={os.devnull}",
            "-c",
            "protocol.ext.allow=never",
            *args,
        ]
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
        if self._token and self.repo_url.startswith("https://"):
            raw = base64.b64encode(f"x-access-token:{self._token}".encode()).decode()
            env.update(
                GIT_CONFIG_COUNT="1",
                GIT_CONFIG_KEY_0="http.extraheader",
                GIT_CONFIG_VALUE_0=f"Authorization: Basic {raw}",
            )
        try:
            proc = subprocess.run(  # noqa: S603
                cmd,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=GIT_TIMEOUT_SECONDS,
                check=False,
                creationflags=CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise MirrorError(E_GIT, "git could not run.") from None
        if proc.returncode not in ok:
            tail = (proc.stderr.strip().splitlines() or ["git failed"])[-1][:160]
            if self._token:
                tail = tail.replace(self._token, "***")
            raise MirrorError(E_GIT, f"git {args[0]} failed: {tail}")
        return proc

    def _refresh_git(self, git: str, is_clone: bool) -> MirrorResult:
        if self.repo_url.startswith("-"):
            raise MirrorError(E_FOLDER, "Bad repository address.")
        if not is_clone:
            if any(self.folder.iterdir()):
                raise MirrorError(E_FOLDER, "The folder is not empty and not a git clone.")
            self._run_git(
                git, "clone", "--quiet", "--no-tags", "--branch", self.branch,
                "--", self.repo_url, str(self.folder),
            )  # fmt: skip
            commit = self._head(git)
            self._state.update(mode="git", last_merge_at=self._commit_time(git, commit))
            ids = self._learner_ids()
            return MirrorResult("updated", commit, ids, other_changed=True)
        old = self._head(git)
        remote = f"refs/remotes/origin/{self.branch}"
        self._run_git(
            git, "fetch", "--quiet", "--no-tags", "origin",
            f"+refs/heads/{self.branch}:{remote}", cwd=self.folder,
        )  # fmt: skip
        new = self._run_git(git, "rev-parse", remote, cwd=self.folder).stdout.strip()
        if new == old:
            self._state["mode"] = "git"
            return MirrorResult("unchanged", old)
        # Exit 1 means "not an ancestor": the history of main was rewritten.
        anc = self._run_git(
            git, "merge-base", "--is-ancestor", old, new, cwd=self.folder, ok=(0, 1)
        )  # fmt: skip
        if anc.returncode == 1:
            raise MirrorError(
                E_HISTORY,
                "The history of main changed (force push). Updates stopped; "
                "the last good records are kept. Check the repository, then clear the folder.",
            )
        diff = self._run_git(git, "diff", "--name-only", "-z", old, new, cwd=self.folder)
        paths = [p for p in diff.stdout.split("\0") if p]
        self._run_git(git, "merge", "--ff-only", "--quiet", new, cwd=self.folder)
        self._state.update(mode="git", last_merge_at=self._commit_time(git, new))
        return _result_of(new, paths)

    def _head(self, git: str) -> str:
        return self._run_git(git, "rev-parse", "HEAD", cwd=self.folder).stdout.strip()

    def _commit_time(self, git: str, commit: str) -> int | None:
        out = self._run_git(git, "log", "-1", "--format=%ct", commit, cwd=self.folder).stdout
        return int(out.strip()) * 1000 if out.strip().isdigit() else None

    def _learner_ids(self) -> list[int]:
        base = self.folder / "learners"
        try:
            return sorted(int(p.name) for p in base.iterdir() if p.name.isdigit())
        except OSError:
            return []

    # ----- tarball -----------------------------------------------------------------------

    def _refresh_tarball(self, api: GithubTarball) -> MirrorResult:
        stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=self.folder.parent))
        try:
            raw = api.open(self.branch)
            try:
                commit, merged_at, files = self._extract(raw, stage)
            finally:
                raw.close()
            changed = self._apply(stage, files)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        self._state.update(mode="tarball")
        if merged_at is not None:
            self._state["last_merge_at"] = merged_at
        if not changed and commit == self._state.get("commit"):
            return MirrorResult("unchanged", commit)
        return _result_of(commit, sorted(changed))

    def _extract(self, raw: BinaryIO, stage: Path) -> tuple[str, int | None, list[str]]:
        """Check and unpack the archive into ``stage``. Returns commit, time, relative files."""
        lim = self._limits
        files: list[str] = []
        total = 0
        top: str | None = None
        merged_at: int | None = None
        try:
            tar = tarfile.open(fileobj=_LimitedReader(raw, lim.max_download), mode="r|gz")  # type: ignore[call-overload]  # stream mode needs only read()
            with tar:
                for member in tar:
                    parts = _clean_parts(member.name)
                    if top is None:
                        top = parts[0]
                    if parts[0] != top:
                        raise MirrorError(E_ARCHIVE, "The archive has more than one top folder.")
                    if not (member.isreg() or member.isdir()):
                        raise MirrorError(E_ARCHIVE, "The archive has a link or a special file.")
                    if len(parts) == 1:
                        if member.isdir():
                            merged_at = int(member.mtime) * 1000
                            continue
                        raise MirrorError(E_ARCHIVE, "The archive has a file outside its folder.")
                    rel_parts = parts[1:]
                    if any(p.lower() == ".git" for p in rel_parts):
                        raise MirrorError(E_ARCHIVE, "The archive has a .git entry.")
                    dest = stage.joinpath(*rel_parts)
                    if member.isdir():
                        dest.mkdir(parents=True, exist_ok=True)
                        continue
                    total += member.size
                    if member.size > lim.max_file or total > lim.max_total:
                        raise MirrorError(E_TOO_LARGE, "The archive is larger than the limit.")
                    if len(files) >= lim.max_files:
                        raise MirrorError(E_TOO_LARGE, "The archive has too many files.")
                    if dest.exists() or dest.is_symlink():
                        raise MirrorError(E_ARCHIVE, "The archive repeats a path.")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    src = tar.extractfile(member)
                    if src is None:
                        raise MirrorError(E_ARCHIVE, "Unreadable archive member.")
                    with src, dest.open("xb") as out:
                        shutil.copyfileobj(src, out)
                    files.append("/".join(rel_parts))
                comment = tar.pax_headers.get("comment", "")
        except MirrorError:
            raise
        except (tarfile.TarError, OSError, EOFError, ValueError, UnicodeError):
            raise MirrorError(E_ARCHIVE, "The archive could not be read.") from None
        if top is None:
            raise MirrorError(E_ARCHIVE, "The archive is empty.")
        # ASSUMPTION(O1): GitHub tarballs name the folder <owner>-<repo>-<short sha>, carry the
        # full commit id in the pax global header comment, and give the top folder the commit
        # time as its mtime. Anything else falls back to the folder name suffix.
        commit = comment if _SHA_RE.fullmatch(comment) else top.rsplit("-", 1)[-1]
        return commit, merged_at, files

    def _apply(self, stage: Path, files: list[str]) -> set[str]:
        """Copy only the files that differ into the folder. Returns the changed paths."""
        base = self.folder.resolve()
        changed: set[str] = set()
        keep = set(files)
        for rel in files:
            src, dest = stage / rel, self.folder / rel
            if dest.is_file() and not dest.is_symlink() and _same_bytes(src, dest):
                continue
            if base not in dest.parent.resolve().parents and dest.parent.resolve() != base:
                raise MirrorError(E_FOLDER, "A folder inside the records folder is a link.")
            dest.parent.mkdir(parents=True, exist_ok=True)
            replace_file(src, dest)
            changed.add(rel)
        for root, dirs, names in os.walk(self.folder, topdown=False):
            for name in names:
                path = Path(root, name)
                rel = path.relative_to(self.folder).as_posix()
                if rel not in keep:
                    path.unlink()
                    changed.add(rel)
            for name in dirs:
                with contextlib.suppress(OSError):
                    Path(root, name).rmdir()  # only empty folders go
        return changed


def _clean_parts(name: str) -> list[str]:
    if "\0" in name or "\\" in name or name.startswith("/") or ":" in name.split("/")[0]:
        raise MirrorError(E_ARCHIVE, "The archive has an unsafe path.")
    parts = name.rstrip("/").split("/") if name != "/" else [""]
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise MirrorError(E_ARCHIVE, "The archive has an unsafe path.")
    return parts


def _same_bytes(a: Path, b: Path) -> bool:
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        with a.open("rb") as fa, b.open("rb") as fb:
            while True:
                x, y = fa.read(1 << 16), fb.read(1 << 16)
                if x != y:
                    return False
                if not x:
                    return True
    except OSError:
        return False


def _result_of(commit: str, paths: list[str]) -> MirrorResult:
    learners: set[int] = set()
    other = False
    for path in paths:
        match = _LEARNER_PATH_RE.match(path)
        if match:
            learners.add(int(match.group(1)))
        else:
            other = True
    return MirrorResult("updated", commit, sorted(learners), other_changed=other)


class MirrorLoop:
    """Calls ``mirror.refresh`` every interval in a background thread; ``trigger`` runs it now."""

    def __init__(self, mirror: RecordsMirror) -> None:
        self._mirror = mirror
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, name="records-mirror", daemon=True)

    def start(self) -> None:
        self._thread.start()

    @property
    def folder(self) -> Path:
        return self._mirror.folder

    def attach(self, invalidate: Callable[[list[int]], None]) -> None:
        """Tell the reader which learner folders changed after each fetch."""

        def changed(result: MirrorResult) -> None:
            invalidate(result.changed_learners)

        self._mirror.on_change = changed

    def status(self) -> dict[str, Any]:
        return self._mirror.status()

    def trigger(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._mirror.refresh()
            self._wake.wait(self._mirror.interval_minutes * 60)
            self._wake.clear()


def build_loop(
    repo: str,
    records: Path | None,
    data_dir: Path,
    interval_minutes: int,
    *,
    api_base: str | None = None,
    token: str | None = None,
) -> MirrorLoop:
    """The mirror of ``sunreeview serve --ops --repo``. The folder is under the app data folder."""
    pair = parse_repo_spec(repo)
    if pair is not None:
        slug = f"{pair[0]}__{pair[1]}"
    else:
        slug = "custom-" + hashlib.sha256(repo.encode("utf-8")).hexdigest()[:12]
    folder = records if records is not None else data_dir / "ops-records" / slug
    api = (
        GithubTarball(f"{pair[0]}/{pair[1]}", api_base=api_base or DEFAULT_API_BASE, token=token)
        if pair is not None
        else None
    )
    mirror = RecordsMirror(
        repo_url_of(repo),
        folder,
        git="git",
        api=api,
        token=token,
        interval_minutes=interval_minutes,
        state_path=data_dir / "ops-records" / f"{slug}.mirror.json",
    )
    return MirrorLoop(mirror)
