"""The job queue (spec section 3, Jobs).

Background work runs on an in-process pool of APP_JOB_MAX_WORKERS threads.
Every job is a row (server.data.jobs, app.jobs) that GET /api/jobs/{id} reads,
so its status, progress and log are where any request can find them, and a
restart marks whatever it left unfinished as interrupted. Without a database
(unit tests, a laptop with none) the same rows live in this process's memory.

    queue = get_queue()
    job_id = queue.start("notes_export", export, (claims,), label="All notes",
                         started_by=who(request))

runs export(run, claims) on a worker thread; `run` reports progress and log
lines (JobRun). A job that writes a user's rows takes that user's verified
claims as an argument and writes through db.as_user(claims), so the user's
rules and stamping apply; a system job writes no api rows at all.

A result must be JSON when the rows are in Postgres. A failure keeps the rule
of core/errors.py: the traceback goes to Sentry and the log under an error ID,
and the job carries only the ID.
"""

from __future__ import annotations

import copy
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from server.data.jobs import INTERRUPTED, LOG_LINES, JobRecord

from ..core.config import get_settings
from ..core.errors import message
from ..core.observability import capture_job_failure

log = logging.getLogger("server.jobs")
_ID = re.compile(r"[0-9a-f]{32}")
FLUSH_EVERY_S = 0.5     # a running job writes its progress at most this often


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Job:
    """What GET /api/jobs/{id} shows: never the log, and the result only once
    the job succeeded."""
    id: str
    kind: str
    label: str | None
    status: str
    progress: int
    total: int
    result: Any
    error: str | None
    error_id: str | None
    created_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, r: JobRecord) -> Job:
        return cls(id=r.id, kind=r.kind, label=r.label, status=r.status, progress=r.progress,
                   total=r.total, result=r.result if r.status == "succeeded" else None,
                   error=r.error, error_id=r.error_id, created_at=r.created_at,
                   started_at=r.started_at, finished_at=r.finished_at)


class MemoryJobs:
    """The job rows in this process, for when there is no database."""

    def __init__(self) -> None:
        self._rows: dict[str, JobRecord] = {}
        self._lock = threading.Lock()

    def create(self, job_id, *, kind, label, started_by, status="queued") -> None:
        with self._lock:
            self._rows[job_id] = JobRecord(
                id=job_id, kind=kind, label=label, status=status, started_by=started_by,
                created_at=_now(), started_at=_now() if status == "running" else None)

    def start(self, job_id) -> None:
        with self._lock:
            row = self._rows[job_id]
            row.status, row.started_at = "running", _now()

    def report(self, job_id, *, progress, total, log) -> None:
        with self._lock:
            row = self._rows[job_id]
            row.progress, row.total, row.log = progress, total, list(log[-LOG_LINES:])

    def succeed(self, job_id, result) -> None:
        with self._lock:
            row = self._rows[job_id]
            row.status, row.result, row.finished_at = "succeeded", result, _now()

    def fail(self, job_id, *, error, error_id) -> None:
        with self._lock:
            row = self._rows[job_id]
            row.status, row.error, row.error_id, row.finished_at = "failed", error, error_id, _now()

    def get(self, job_id) -> JobRecord | None:
        with self._lock:
            row = self._rows.get(job_id)
            return copy.copy(row) if row else None

    def interrupt_unfinished(self) -> int:
        with self._lock:
            live = [r for r in self._rows.values() if r.status in ("queued", "running")]
            for r in live:
                r.status, r.error, r.finished_at = "interrupted", INTERRUPTED, _now()
        return len(live)


class JobRun:
    """What a running job reports: progress and log lines, written to its row at
    most every FLUSH_EVERY_S seconds and once more when it ends."""

    def __init__(self, store, job_id: str) -> None:
        self._store = store
        self.id = job_id
        self._lines: list[str] = []
        self._done = self._total = 0
        self._flushed = 0.0
        self._lock = threading.Lock()

    def log(self, line: str) -> None:
        with self._lock:
            self._lines.append(str(line))
        self._maybe_flush()

    def progress(self, done: int, total: int) -> None:
        with self._lock:
            self._done, self._total = done, total
        self._maybe_flush()

    def _maybe_flush(self) -> None:
        if time.monotonic() - self._flushed >= FLUSH_EVERY_S:
            self.flush()

    def flush(self) -> None:
        with self._lock:
            lines, done, total = self._lines[-LOG_LINES:], self._done, self._total
            self._flushed = time.monotonic()
        self._store.report(self.id, progress=done, total=total, log=lines)


class JobQueue:
    def __init__(self, max_workers: int = 2, store=None) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="job")
        self.store = store if store is not None else MemoryJobs()

    def start(self, kind: str, fn: Callable[..., Any], args: tuple = (), *,
              label: str | None = None, started_by: str | None = None) -> str:
        """Run fn(run, *args) as a job; return its id."""
        job_id = uuid.uuid4().hex
        self.store.create(job_id, kind=kind, label=label, started_by=started_by)
        self._executor.submit(self._run, job_id, kind, fn, args)
        return job_id

    def _run(self, job_id: str, kind: str, fn: Callable[..., Any], args: tuple) -> None:
        run = JobRun(self.store, job_id)
        try:
            self.store.start(job_id)
            value = fn(run, *args)
            run.flush()
            self.store.succeed(job_id, value)
        except BaseException:  # noqa: BLE001 - every failure is recorded, with its ID
            self._failed(job_id, kind, run)

    def _failed(self, job_id: str, kind: str, run: JobRun) -> None:
        """Called from an except block: the traceback goes to Sentry and the log
        under an error ID, and the job carries only the ID."""
        error_id = capture_job_failure(job_id, kind) or uuid.uuid4().hex
        log.error("job %s (%s) failed, error %s", job_id, kind, error_id, exc_info=True)
        # Each write on its own: a log that cannot be written must not keep the
        # failure from being recorded.
        try:
            run.flush()
        except Exception:  # noqa: BLE001
            log.error("job %s: its last log lines could not be written", job_id, exc_info=True)
        try:
            self.store.fail(job_id, error=message(error_id), error_id=error_id)
        except Exception:  # noqa: BLE001
            log.error("job %s: its failure could not be recorded", job_id, exc_info=True)

    def get(self, job_id: str) -> Job | None:
        """The job, or None - also for anything that is not 32 hex characters,
        which is never looked up."""
        if not _ID.fullmatch(job_id or ""):
            return None
        row = self.store.get(job_id)
        return Job.of(row) if row else None

    def interrupt_unfinished(self) -> int:
        return self.store.interrupt_unfinished()

    def shutdown(self, wait: bool = False) -> None:
        self._executor.shutdown(wait=wait, cancel_futures=not wait)


def _store():
    """Postgres when a database is configured, else this process's memory."""
    from server.data import db  # noqa: PLC0415
    from server.data.jobs import PostgresJobs  # noqa: PLC0415

    return PostgresJobs(db.as_system) if db.configured() else MemoryJobs()


_queue: JobQueue | None = None
_queue_lock = threading.Lock()


def get_queue() -> JobQueue:
    global _queue
    with _queue_lock:
        if _queue is None:
            _queue = JobQueue(max_workers=get_settings().job_max_workers, store=_store())
        return _queue


def reset_queue() -> None:
    """Stop the queue and forget it: at shutdown, and between tests."""
    global _queue
    with _queue_lock:
        if _queue is not None:
            _queue.shutdown(wait=False)
        _queue = None
