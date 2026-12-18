"""The relay server of profile R (contract 11.4): Starlette app and the service behind it.

Routes (all under ``/v1`` need ``Authorization: Bearer <token>``)::

    GET  /                          source link and commit string (AGPL), no login
    GET  /v1/course                 course.json of main
    GET  /v1/state                  {roster, profile, files[{path,size,sha256}], last_merge}
    GET  /v1/file?path=..&from=N    bytes of one file of the own learner folder
    POST /v1/sync                   {format_version, files[{path, base, append}], profile}
    POST /v1/erasure                erasure request, written to the operator's folder
    GET  /v1/deck/<repo>/archive    stub (501)

``RelayService`` does the work. A request goes through the ``SerialGate`` one at a time, is
written to the disk journal first, is validated (``validate.py``), is committed on
``learner/<id>`` and is answered. Merging into ``main`` and pushing happen in ``flush()``
(a background thread when ``flush_interval_s`` is set, or called by the operator or a test).

Privacy: the token is used for one ``authenticate`` call and is neither stored nor logged.
Nothing logs a client address. Log lines carry the learner id and the rejection code only.
Run uvicorn with ``access_log=False``.

ASSUMPTION(S7): a GitHub App user token from the device flow identifies the learner through
``GET /user`` (see ``github_auth.py``). ASSUMPTION(S10): the relay can tell whether the token
was issued for this app. Both live in ``github_auth.py``, not here.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from sunreeview import events as ev
from sunreeview.ids import GITHUB_ID_RE
from sunreeview.relay.auth import Authenticator, AuthError
from sunreeview.relay.queue import BusyError, Journal, RelayState, SerialGate
from sunreeview.relay.repo import GitError, RecordsClone
from sunreeview.relay.validate import Rejection, check_rel_path, parse_body, validate_submission
from sunreeview.store import contentrepo as cr
from sunreeview.store import profile as pf

log = logging.getLogger("sunreeview.relay")

MERGE_ATTEMPTS = 5
DEFAULT_SOURCE_URL = "https://github.com/OWNER/sunReeview"


@dataclass
class FlushResult:
    merged: list[int] = field(default_factory=list)
    conflicts: list[int] = field(default_factory=list)
    deleted: list[int] = field(default_factory=list)
    pushed: list[str] = field(default_factory=list)
    attempts: int = 0
    halted: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and not self.halted


class RelayService:
    def __init__(
        self,
        repo: RecordsClone,
        *,
        limits: ev.Limits | None = None,
        merge_interval_s: int | None = None,
        now: Callable[[], float] = time.time,
        min_interval_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        data_dir: Path | None = None,
        busy_timeout_s: float = 30.0,
        flush_on_request: bool = False,
    ) -> None:
        self.repo = repo
        self.limits = limits
        self.merge_interval_s = merge_interval_s
        self.now = now
        self.flush_on_request = flush_on_request
        data = (
            Path(data_dir) if data_dir else repo.clone_dir.with_name(repo.clone_dir.name + ".relay")
        )
        data.mkdir(parents=True, exist_ok=True)
        self.data_dir = data
        self.gate = SerialGate(
            min_interval_s=min_interval_s, busy_timeout_s=busy_timeout_s, now=now, sleep=sleep
        )
        self.journal = Journal(data / "queue")
        self.persist = RelayState(data / "state.json")
        self._sha_cache: dict[str, str] = {}

    # -- repository files -------------------------------------------------

    def course(self) -> cr.Course:
        raw = self.repo.read_main("course.json")
        if raw is None:
            raise Rejection("E_BUSY", "course.json is missing on main")
        try:
            return cr.Course.loads(raw)
        except cr.RepoFormatError as exc:
            raise Rejection("E_BUSY", f"course.json is not valid: {exc.detail}") from None

    def roster(self) -> cr.Roster:
        raw = self.repo.read_main("roster.yml")
        if raw is None:
            raise Rejection("E_BUSY", "roster.yml is missing on main")
        try:
            return cr.Roster.loads(raw)
        except cr.RepoFormatError as exc:
            raise Rejection("E_BUSY", f"roster.yml is not valid: {exc.detail}") from None

    # -- POST /v1/sync ----------------------------------------------------

    def submit(self, learner_id: int, raw: bytes) -> tuple[int, dict[str, Any]]:
        """Apply one sync request. Returns ``(HTTP status, body)``."""
        try:
            with self.gate.writing():
                job = self.journal.append(learner_id, raw)
                try:
                    result = self._apply(learner_id, raw)
                except Rejection as rej:
                    self.journal.done(job)
                    return rej.status, self._reject_body(learner_id, rej)
                except (GitError, OSError) as exc:
                    log.error("sync learner=%d failed: %s", learner_id, exc)
                    return 503, Rejection("E_BUSY", "the relay could not store the data").to_body()
                self.journal.done(job)
                return result
        except BusyError:
            return 503, Rejection("E_BUSY", "the relay is busy").to_body()

    def _reject_body(self, learner_id: int, rej: Rejection) -> dict[str, Any]:
        log.info("sync learner=%d rejected code=%s", learner_id, rej.code)
        body = rej.to_body()
        if rej.code == "E_STALE":
            with contextlib.suppress(Rejection, GitError):
                body["state"] = self._state(learner_id)
        return body

    def _apply(self, learner_id: int, raw: bytes) -> tuple[int, dict[str, Any]]:
        body = parse_body(raw)
        course = self.course()
        decision = cr.roster_decision(self.roster(), course.enrollment_mode, learner_id)
        if decision.action == "reject":
            detail = {"E_ERASED": "the learner is erased", "E_ROSTER": "the learner is not allowed"}
            raise Rejection(decision.code or "E_ROSTER", detail.get(decision.code or "", "refused"))
        # The relay has no join code check: an ``open`` course only holds an unlisted learner.
        hold = decision.action in ("hold", "enroll")
        limits = self.limits or course.limits.to_event_limits()
        plan = validate_submission(
            learner_id,
            body,
            self.repo.view(learner_id),
            course,
            limits,
            now_ms=int(self.now() * 1000),
            hold=hold,
        )
        if plan.writes:
            names = ", ".join(sorted(plan.writes))
            self.repo.commit_learner(
                learner_id, plan.writes, f"Learner {learner_id}: {names}"[:200]
            )
            log.info(
                "sync learner=%d committed files=%d lines=%d",
                learner_id,
                len(plan.writes),
                plan.new_lines,
            )
        if self.flush_on_request and not hold:
            self.flush()
        payload: dict[str, Any] = {
            "accepted": plan.accepted,
            "merged": "pending" if hold else self._merged_state(learner_id),
        }
        if plan.profile is not None and body.get("profile") is not None:
            payload["profile"] = {"rev": plan.profile.rev}
        return (202 if hold else 200), payload

    def _merged_state(self, learner_id: int) -> str:
        """``done`` when ``origin/main`` holds the whole branch, else ``queued``."""
        if not self.repo.has_branch(learner_id):
            return "done"
        try:
            ok = self.repo.is_ancestor(
                f"refs/heads/{self.repo.branch_name(learner_id)}", self.repo.origin_main()
            )
        except GitError:
            ok = False
        return "done" if ok else "queued"

    def recover(self) -> int:
        """Replay requests that were journaled but not finished (after a crash). Returns count."""
        count = 0
        for job in self.journal.pending():
            try:
                with self.gate.writing():
                    self._apply(job.learner_id, job.body)
                self.journal.done(job.name)
            except Rejection:
                self.journal.done(job.name)
            except Exception as exc:
                log.error("journal job %s failed: %s", job.name, exc)
                self.journal.fail(job.name)
            count += 1
        return count

    # -- GET endpoints ----------------------------------------------------

    def state(self, learner_id: int) -> dict[str, Any]:
        with self.gate.reading():
            return self._state(learner_id)

    def _state(self, learner_id: int) -> dict[str, Any]:
        course = self.course()
        roster = self.roster()
        status = roster.status(learner_id)
        label = status or ("pending" if course.enrollment_mode == "pending" else "closed")
        view = self.repo.view(learner_id)
        files = []
        for rel, (size, blob) in sorted(view.entries().items()):
            if not rel.startswith("events/"):
                continue
            sha = self._sha_cache.get(blob)
            if sha is None:
                sha = hashlib.sha256(view.read(rel) or b"").hexdigest()
                self._sha_cache[blob] = sha
            files.append({"path": rel, "size": size, "sha256": sha})
        stored = view.read("profile.json")
        profile = None
        if stored is not None:
            with contextlib.suppress(pf.ProfileError):
                profile = pf.Profile.loads(
                    stored, strict=False, max_bytes=len(stored) + 1
                ).to_dict()
        last = self.state_last_merge(learner_id)
        return {"roster": label, "profile": profile, "files": files, "last_merge": last}

    def state_last_merge(self, learner_id: int) -> str | None:
        stamp = self.persist.last_merge.get(str(learner_id))
        if stamp is None:
            return None
        return datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def read_file(self, learner_id: int, path: str, start: int) -> bytes | None:
        with self.gate.reading():
            check_rel_path(learner_id, path)
            data = self.repo.view(learner_id).read(path)
            return None if data is None else data[start:]

    def erasure(self, learner_id: int) -> None:
        """Record an erasure request for the operator (contract 10.5). Idempotent."""
        folder = self.data_dir / "erasure"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{learner_id}.json"
        if not target.exists():
            stamp = datetime.fromtimestamp(self.now(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            target.write_text(
                json.dumps({"github_id": learner_id, "requested_at": stamp}) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            log.warning("erasure requested learner=%d", learner_id)

    # -- flush (merge and push) -------------------------------------------

    def flush(self) -> FlushResult:
        """Merge due learners into ``main`` and push every changed ref in one ``git push``."""
        result = FlushResult()
        try:
            with self.gate.reading():
                self._flush(result)
        except BusyError:
            result.error = "busy"
        except (GitError, Rejection, OSError) as exc:
            result.error = str(exc)
            log.error("flush failed: %s", exc)
        return result

    def _origin_ok(self, result: FlushResult) -> bool:
        """Requirement 7: the last known tip of ``main`` must still be an ancestor."""
        origin = self.repo.rev(self.repo.origin_main())
        if origin is None:
            result.error = "origin has no main"
            return False
        tip = self.persist.main_tip
        if tip and not self.repo.is_ancestor(tip, origin):
            result.halted = True
            log.error("origin/main no longer contains the last known tip %s: merging stopped", tip)
            return False
        return True

    def _flush(self, result: FlushResult) -> None:
        self.repo.fetch()
        self.repo.adopt_remote_branches()
        for attempt in range(1, MERGE_ATTEMPTS + 1):
            result.attempts = attempt
            if not self._origin_ok(result):
                return
            self.repo.reset_main()
            course, roster = self.course(), self.roster()
            interval = (
                self.merge_interval_s
                if self.merge_interval_s is not None
                else course.merge_interval_s
            )
            now = self.now()
            merged: list[int] = []
            conflicts: list[int] = []
            for learner_id in self.repo.unmerged_learners():
                status = roster.status(learner_id)
                if status == "erased":
                    self.repo.delete_branch(learner_id)
                    result.deleted.append(learner_id)
                    continue
                last = self.persist.last_merge.get(str(learner_id))
                if status != "active" or (last is not None and now - last < interval):
                    continue
                outcome = self.repo.merge_learner(learner_id)
                if outcome == "merged":
                    merged.append(learner_id)
                elif outcome == "conflict":
                    conflicts.append(learner_id)
                    log.warning("merge conflict, learner=%d skipped", learner_id)
            result.conflicts = conflicts
            refs = self.repo.refs_to_push()
            if not refs:
                self._remember_tip()
                return
            outcome = self.repo.push(refs)
            if outcome == "ok":
                for learner_id in merged:
                    self.persist.last_merge[str(learner_id)] = now
                result.merged, result.pushed = merged, refs
                self._remember_tip()
                return
            if outcome == "error":
                result.error = "push failed, the work stays queued"
                return
            self.repo.fetch()
            self.repo.adopt_remote_branches()
        result.error = f"push rejected {MERGE_ATTEMPTS} times, the work stays queued"

    def _remember_tip(self) -> None:
        tip = self.repo.rev(f"refs/heads/{self.repo.main}")
        self.persist.main_tip = tip
        self.persist.save()


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _reject(rej: Rejection) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if rej.code == "E_AUTH" else {}
    if rej.code == "E_BUSY":
        headers["Retry-After"] = "5"
    return JSONResponse(rej.to_body(), status_code=rej.status, headers=headers)


def create_app(
    repo: RecordsClone,
    authenticator: Authenticator,
    *,
    limits: ev.Limits | None = None,
    merge_interval_s: int | None = None,
    now: Callable[[], float] = time.time,
    min_interval_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
    data_dir: Path | None = None,
    flush_interval_s: float | None = None,
    flush_on_request: bool = False,
    busy_timeout_s: float = 30.0,
    max_body_bytes: int | None = None,
    source_url: str = DEFAULT_SOURCE_URL,
    commit: str = "unknown",
) -> Starlette:
    """Build the relay app. ``app.state.service`` is the ``RelayService``.

    ``limits`` and ``merge_interval_s`` override the values of ``course.json`` when given.
    """
    service = RelayService(
        repo,
        limits=limits,
        merge_interval_s=merge_interval_s,
        now=now,
        min_interval_s=min_interval_s,
        sleep=sleep,
        data_dir=data_dir,
        busy_timeout_s=busy_timeout_s,
        flush_on_request=flush_on_request,
    )
    body_cap = max_body_bytes or (2 * (limits or ev.Limits()).submit_bytes + 262_144)

    def learner_of(request: Request) -> int:
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise Rejection("E_AUTH", "a bearer token is needed")
        try:
            learner_id = authenticator.authenticate(token)
        except AuthError:
            raise Rejection("E_AUTH", "the token is not valid") from None
        except Exception:
            log.error("authentication backend failed")
            raise Rejection("E_BUSY", "the identity check is not available") from None
        if not isinstance(learner_id, int) or GITHUB_ID_RE.fullmatch(str(learner_id)) is None:
            raise Rejection("E_AUTH", "the token is not valid")
        return learner_id

    async def read_body(request: Request) -> bytes:
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > body_cap:
            raise Rejection("E_SIZE", f"body is larger than {body_cap} bytes")
        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > body_cap:
                raise Rejection("E_SIZE", f"body is larger than {body_cap} bytes")
            chunks.append(chunk)
        return b"".join(chunks)

    async def home(request: Request) -> Response:
        text = (
            "sunReeview relay\n"
            "License: GNU AGPL-3.0-or-later\n"
            f"Source: {source_url}\n"
            f"Commit: {commit}\n"
        )
        return PlainTextResponse(text)

    async def sync(request: Request) -> Response:
        try:
            learner_id = learner_of(request)
            raw = await read_body(request)
        except Rejection as rej:
            return _reject(rej)
        status, body = await run_in_threadpool(service.submit, learner_id, raw)
        headers = {"Retry-After": "5"} if status == 503 else {}
        return JSONResponse(body, status_code=status, headers=headers)

    def guarded(fn: Callable[[Request, int], Response]) -> Callable[[Request], Response]:
        def endpoint(request: Request) -> Response:
            try:
                return fn(request, learner_of(request))
            except Rejection as rej:
                return _reject(rej)
            except BusyError:
                return _reject(Rejection("E_BUSY", "the relay is busy"))
            except GitError as exc:
                log.error("read failed: %s", exc)
                return _reject(Rejection("E_BUSY", "the relay could not read the repository"))

        return endpoint

    def course_view(request: Request, learner_id: int) -> Response:
        with service.gate.reading():
            service.course()  # a broken course.json is E_BUSY, not served
            raw = repo.read_main("course.json") or b""
        return Response(raw, media_type="application/json")

    def state_view(request: Request, learner_id: int) -> Response:
        return JSONResponse(service.state(learner_id))

    def file_view(request: Request, learner_id: int) -> Response:
        path = request.query_params.get("path", "")
        start_text = request.query_params.get("from", "0")
        if not start_text.isdigit():
            raise Rejection("E_SCHEMA", "from must be a non-negative integer")
        data = service.read_file(learner_id, path, int(start_text))
        if data is None:
            return JSONResponse(
                {"code": "E_PATH", "path": path, "line": None, "detail": "no such file"},
                status_code=404,
            )
        return Response(data, media_type="application/octet-stream")

    def erasure_view(request: Request, learner_id: int) -> Response:
        service.erasure(learner_id)
        return JSONResponse({"requested": True}, status_code=202)

    def archive_view(request: Request, learner_id: int) -> Response:
        # Deck repository access is not built yet (see the lane notes).
        return JSONResponse(
            {"code": "E_UNSUPPORTED", "path": None, "line": None, "detail": "not implemented"},
            status_code=501,
        )

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        stop = threading.Event()
        thread: threading.Thread | None = None
        await run_in_threadpool(service.recover)
        if flush_interval_s:

            def loop() -> None:
                while not stop.wait(flush_interval_s):
                    service.flush()

            thread = threading.Thread(target=loop, name="relay-flush", daemon=True)
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if thread is not None:
                thread.join(timeout=5)

    app = Starlette(
        routes=[
            Route("/", home, methods=["GET"]),
            Route("/v1/course", guarded(course_view), methods=["GET"]),
            Route("/v1/state", guarded(state_view), methods=["GET"]),
            Route("/v1/file", guarded(file_view), methods=["GET"]),
            Route("/v1/sync", sync, methods=["POST"]),
            Route("/v1/erasure", guarded(erasure_view), methods=["POST"]),
            Route("/v1/deck/{repo}/archive", guarded(archive_view), methods=["GET"]),
        ],
        lifespan=lifespan,
    )
    app.state.service = service
    return app
