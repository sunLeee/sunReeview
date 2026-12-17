"""Disk state of the relay: write gate, request journal and small persistent state.

* ``SerialGate`` makes every write go one at a time with a minimum gap (contract 11.4
  requirement 1). A request that cannot get the gate in time gets ``E_BUSY``.
* ``Journal`` stores each accepted request on disk before it is applied and removes it when
  it is done (requirement 2). After a crash the leftover jobs are replayed. Replay is safe
  because the base offsets make every request idempotent (requirement 3).
  A job holds the learner id and the request body. It never holds a token.
* ``RelayState`` keeps the last merge time per learner and the tip of ``main`` that the relay
  pushed last (requirement 7).

Only the standard library is used.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from sunreeview.store.fsutil import O_BINARY, replace_file


class BusyError(Exception):
    """The write gate could not be taken in time."""


class SerialGate:
    """One lock for all repository work, plus a minimum gap between two writes."""

    def __init__(
        self,
        *,
        min_interval_s: float = 1.0,
        busy_timeout_s: float = 30.0,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._lock = threading.RLock()
        self._min = max(0.0, min_interval_s)
        self._timeout = busy_timeout_s
        self._now = now
        self._sleep = sleep
        self._last_end: float | None = None

    @contextlib.contextmanager
    def reading(self) -> Iterator[None]:
        if not self._lock.acquire(timeout=self._timeout):
            raise BusyError("the relay is busy")
        try:
            yield
        finally:
            self._lock.release()

    @contextlib.contextmanager
    def writing(self) -> Iterator[None]:
        with self.reading():
            if self._last_end is not None and self._min > 0:
                wait = self._last_end + self._min - self._now()
                if wait > 0:
                    self._sleep(min(wait, self._min))
            try:
                yield
            finally:
                self._last_end = self._now()


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_BINARY, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view) :]
        os.fsync(fd)
    finally:
        os.close(fd)
    replace_file(tmp, path)


@dataclass(frozen=True, slots=True)
class Job:
    name: str
    learner_id: int
    body: bytes


class Journal:
    """Requests that are accepted but not yet applied. One file per request."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        existing = [int(p.stem) for p in directory.glob("*.job") if p.stem.isdigit()]
        self._next = max(existing, default=0) + 1

    def append(self, learner_id: int, body: bytes) -> str:
        name = f"{self._next:012d}.job"
        self._next += 1
        header = json.dumps({"id": learner_id}).encode("ascii") + b"\n"
        _atomic_write(self.directory / name, header + body)
        return name

    def done(self, name: str) -> None:
        with contextlib.suppress(FileNotFoundError):
            (self.directory / name).unlink()

    def fail(self, name: str) -> None:
        """Park a job that keeps failing, so a restart does not replay it again."""
        with contextlib.suppress(FileNotFoundError):
            (self.directory / name).rename(self.directory / (name + ".failed"))

    def pending(self) -> list[Job]:
        jobs: list[Job] = []
        for path in sorted(self.directory.glob("*.job")):
            raw = path.read_bytes()
            head, _, body = raw.partition(b"\n")
            try:
                learner_id = int(json.loads(head)["id"])
            except (ValueError, KeyError, TypeError):
                self.fail(path.name)
                continue
            jobs.append(Job(path.name, learner_id, body))
        return jobs


class RelayState:
    """``state.json``: last merge time per learner and the last pushed tip of ``main``."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_merge: dict[str, float] = {}
        self.main_tip: str | None = None
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.last_merge = {str(k): float(v) for k, v in data.get("last_merge", {}).items()}
                tip = data.get("main_tip")
                self.main_tip = tip if isinstance(tip, str) else None
            except (ValueError, OSError, AttributeError):
                self.last_merge, self.main_tip = {}, None

    def save(self) -> None:
        data = {"last_merge": self.last_merge, "main_tip": self.main_tip}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.path, json.dumps(data, sort_keys=True).encode("utf-8"))
