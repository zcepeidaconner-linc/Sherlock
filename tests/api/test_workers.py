"""The CPU worker pool: results in order, processes only while there is work."""

from __future__ import annotations

import os
import time
from concurrent.futures.process import BrokenProcessPool

import pytest

from server.api.core import lifecycle, workers
from server.api.core.workers import WorkerPool


def square(n: int) -> int:
    return n * n


def pid(_: int) -> int:
    return os.getpid()


def die(_: int) -> None:
    os._exit(1)


def test_work_runs_in_other_processes_and_comes_back_in_order():
    pool = WorkerPool(workers=2, idle_s=60)
    try:
        assert pool.run(square, [(1,), (2,), (3,)]) == [1, 4, 9]
        assert os.getpid() not in pool.run(pid, [(0,), (1,)])
    finally:
        pool.close()


def test_the_processes_stop_when_idle():
    pool = WorkerPool(workers=1, idle_s=0.2)
    pool.run(square, [(2,)])
    assert pool.alive()
    deadline = time.monotonic() + 5
    while pool.alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not pool.alive()


def test_a_broken_pool_is_dropped_and_the_next_call_starts_afresh():
    pool = WorkerPool(workers=1, idle_s=60)
    try:
        with pytest.raises(BrokenProcessPool):
            pool.run(die, [(0,)])
        assert not pool.alive()
        assert pool.run(square, [(3,)]) == [9]
    finally:
        pool.close()


def test_the_shared_pool_closes_when_the_server_stops(monkeypatch):
    monkeypatch.setattr(workers, "_pool", None)
    pool = workers.get_pool()
    pool.run(square, [(4,)])
    lifecycle.run_shutdown()
    assert not pool.alive()
