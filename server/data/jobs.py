"""Job rows in app.jobs (spec section 3, Jobs).

Every job is a row: its kind and label, its status, its progress and the last
300 lines of its log, and its outcome. Each call is its own short transaction
as app_server (db.as_system), the only role that may touch the table.

Ids are 32 hex characters wherever the app shows them; the column is a uuid,
read back with its dashes removed.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

LOG_LINES = 300
INTERRUPTED = "The server restarted while this ran. Run it again."
_SELECT = ("select replace(id::text, '-', ''), kind, label, status, progress, total, log, "
           "result, error, error_id, started_by, created_at, started_at, finished_at "
           "from app.jobs where id = %s")


@dataclass
class JobRecord:
    id: str
    kind: str
    label: str | None
    status: str
    progress: int = 0
    total: int = 0
    log: list[str] = field(default_factory=list)
    result: Any = None
    error: str | None = None
    error_id: str | None = None
    started_by: str | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class PostgresJobs:
    def __init__(self, connect: Callable[[], AbstractContextManager]) -> None:
        self._connect = connect

    def create(self, job_id: str, *, kind: str, label: str | None, started_by: str | None,
               status: str = "queued") -> None:
        with self._connect() as conn:
            conn.execute(
                "insert into app.jobs (id, kind, label, status, started_by, started_at) "
                "values (%s, %s, %s, %s, %s, case when %s = 'running' then now() end)",
                (job_id, kind, label, status, started_by, status))

    def start(self, job_id: str) -> None:
        with self._connect() as conn:
            conn.execute("update app.jobs set status = 'running', started_at = now() where id = %s",
                         (job_id,))

    def report(self, job_id: str, *, progress: int, total: int, log: list[str]) -> None:
        with self._connect() as conn:
            conn.execute("update app.jobs set progress = %s, total = %s, log = %s where id = %s",
                         (progress, total, list(log[-LOG_LINES:]), job_id))

    def succeed(self, job_id: str, result: Any) -> None:
        with self._connect() as conn:
            conn.execute("update app.jobs set status = 'succeeded', result = %s, finished_at = now() "
                         "where id = %s", (Jsonb(result), job_id))

    def fail(self, job_id: str, *, error: str, error_id: str) -> None:
        with self._connect() as conn:
            conn.execute("update app.jobs set status = 'failed', error = %s, error_id = %s, "
                         "finished_at = now() where id = %s", (error, error_id, job_id))

    def get(self, job_id: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute(_SELECT, (job_id,)).fetchone()
        return JobRecord(*row) if row else None

    def interrupt_unfinished(self) -> int:
        """Every queued or running job: one instance runs the app, so their
        process is gone."""
        with self._connect() as conn:
            return conn.execute("update app.jobs set status = 'interrupted', error = %s, "
                                "finished_at = now() where status in ('queued', 'running')",
                                (INTERRUPTED,)).rowcount
