"""The job queue: rows in memory and in app.jobs, failures under an error ID,
and the polling route."""

from __future__ import annotations

import re
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.api.jobs import queue as jobs_queue
from server.api.jobs.queue import JobQueue, MemoryJobs
from server.api.jobs.router import router
from server.data import db
from server.data.jobs import INTERRUPTED, PostgresJobs
from tests.conftest import admin


def wait_for(q: JobQueue, job_id: str, timeout_s: float = 5.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        job = q.get(job_id)
        if job and job.status in ("succeeded", "failed", "interrupted"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def counting(run, n):
    for i in range(n):
        run.log(f"step {i}")
        run.progress(i + 1, n)
    return {"counted": n}


def broken(run):
    run.log("about to fail")
    raise RuntimeError("password=hunter2 in the traceback")


@pytest.fixture
def memory_queue():
    q = JobQueue(max_workers=2, store=MemoryJobs())
    yield q
    q.shutdown(wait=True)


def test_a_job_runs_and_keeps_its_result_progress_and_log(memory_queue):
    job_id = memory_queue.start("count", counting, (3,), label="Count to 3", started_by="a@members.test")
    job = wait_for(memory_queue, job_id)
    assert (job.status, job.result, job.progress, job.total) == ("succeeded", {"counted": 3}, 3, 3)
    assert memory_queue.store.get(job_id).log == ["step 0", "step 1", "step 2"]


def test_a_failed_job_carries_an_error_id_not_its_text(memory_queue):
    job = wait_for(memory_queue, memory_queue.start("broken", broken))
    assert job.status == "failed"
    assert re.fullmatch(r"Something went wrong\. Error ID: [0-9a-f]{32}", job.error)
    assert job.error_id in job.error and "hunter2" not in job.error


def test_a_result_is_shown_only_once_the_job_succeeded(memory_queue):
    release = threading.Event()

    def waits(run):
        release.wait(5)
        return {"secret": "not yet"}

    job_id = memory_queue.start("waits", waits)
    assert memory_queue.get(job_id).result is None
    release.set()
    assert wait_for(memory_queue, job_id).result == {"secret": "not yet"}


def test_an_id_that_is_not_32_hex_is_never_looked_up(memory_queue):
    for bad in ("", "nope", "../../etc/passwd", "A" * 32, "a" * 33):
        assert memory_queue.get(bad) is None


def test_a_restart_marks_unfinished_jobs_interrupted():
    store = MemoryJobs()
    store.create("a" * 32, kind="count", label=None, started_by=None)
    store.create("b" * 32, kind="count", label=None, started_by=None, status="running")
    assert JobQueue(store=store).interrupt_unfinished() == 2
    assert store.get("a" * 32).error == INTERRUPTED


def test_the_rows_live_in_app_jobs_as_app_server(local_database):
    q = JobQueue(max_workers=1, store=PostgresJobs(db.as_system))
    try:
        job_id = q.start("count", counting, (2,), label="Count to 2", started_by="a@members.test")
        job = wait_for(q, job_id)
        assert (job.status, job.result, job.label) == ("succeeded", {"counted": 2}, "Count to 2")
        assert admin("select started_by, log from app.jobs where id = %s", (job_id,)) == [
            ("a@members.test", ["step 0", "step 1"])]
        failed = wait_for(q, q.start("broken", broken))
        assert failed.status == "failed" and "hunter2" not in failed.error
    finally:
        q.shutdown(wait=True)
        admin("delete from app.jobs where kind in ('count', 'broken')")


def test_the_route_reports_a_job_and_404s_anything_else(monkeypatch, memory_queue):
    monkeypatch.setattr(jobs_queue, "_queue", memory_queue)
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)
    job_id = memory_queue.start("count", counting, (1,))
    wait_for(memory_queue, job_id)
    body = c.get(f"/api/jobs/{job_id}").json()
    assert (body["id"], body["status"], body["result"]) == (job_id, "succeeded", {"counted": 1})
    assert "log" not in body
    assert c.get("/api/jobs/" + "f" * 32).status_code == 404
    assert c.get("/api/jobs/not-an-id").status_code == 404
