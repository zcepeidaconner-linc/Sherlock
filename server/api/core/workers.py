"""Worker processes for CPU-heavy work (spec section 3; a Copier option).

    results = get_pool().run(compute, [(a,), (b,), (c,)])

runs compute(a), compute(b) and compute(c) in WORKERS processes and returns
their results in order. The processes start when work arrives and shut down
after IDLE_S seconds without any, so they exist only around the work that needs
them; the pool is also closed when the server stops (core/lifecycle.py).

They are started with `spawn`, not `fork`: this process runs threads
(uvicorn's, the job queue's, the database pool's), and a forked child would
inherit their locks in whatever state they were in. So `fn` and its arguments
must be importable and picklable: a module-level function, plain values.

A pool that breaks - a worker killed, or out of memory - is dropped, and
BrokenProcessPool is raised; the next call starts a fresh pool.
"""

from __future__ import annotations

import multiprocessing
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any

from .lifecycle import at_shutdown

WORKERS = 4
IDLE_S = 300.0


class WorkerPool:
    def __init__(self, workers: int = WORKERS, idle_s: float = IDLE_S) -> None:
        self.workers, self.idle_s = workers, idle_s
        self._lock = threading.Lock()
        self._pool: ProcessPoolExecutor | None = None
        self._timer: threading.Timer | None = None
        self._busy = 0

    def run(self, fn: Callable[..., Any], argsets: Sequence[tuple]) -> list:
        """fn(*args) for each args, in the workers; the results in order. Raises
        what a worker raised, or BrokenProcessPool."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._pool is None:
                self._pool = ProcessPoolExecutor(
                    max_workers=self.workers, mp_context=multiprocessing.get_context("spawn"))
            pool = self._pool
            self._busy += 1
        try:
            return [f.result() for f in [pool.submit(fn, *args) for args in argsets]]
        except BrokenProcessPool:
            self._drop(pool)
            raise
        finally:
            with self._lock:
                self._busy -= 1
                if not self._busy and self._pool is not None:
                    self._timer = threading.Timer(self.idle_s, self._idle)
                    self._timer.daemon = True
                    self._timer.start()

    def alive(self) -> bool:
        with self._lock:
            return self._pool is not None

    def _drop(self, pool: ProcessPoolExecutor) -> None:
        with self._lock:
            if self._pool is pool:
                self._pool = None
        pool.shutdown(wait=False, cancel_futures=True)

    def _idle(self) -> None:
        with self._lock:
            if self._busy or self._pool is None:
                return
            pool, self._pool, self._timer = self._pool, None, None
        pool.shutdown(wait=False, cancel_futures=True)

    def close(self) -> None:
        with self._lock:
            pool, self._pool = self._pool, None
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)


_pool: WorkerPool | None = None
_pool_lock = threading.Lock()


def get_pool() -> WorkerPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = WorkerPool()
            at_shutdown(_pool.close)
        return _pool
