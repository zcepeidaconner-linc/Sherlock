"""Work to do when the server stops, registered by whoever started it.

A module that starts something long-lived - the CPU worker pool, say - calls
at_shutdown(close) when it starts it, so the app factory needs to know nothing
about optional modules.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

log = logging.getLogger("server.lifecycle")
_callbacks: list[Callable[[], None]] = []
_lock = threading.Lock()


def at_shutdown(fn: Callable[[], None]) -> None:
    with _lock:
        if fn not in _callbacks:
            _callbacks.append(fn)


def run_shutdown() -> None:
    with _lock:
        callbacks, _callbacks[:] = list(_callbacks), []
    for fn in reversed(callbacks):
        try:
            fn()
        except Exception:  # noqa: BLE001 - one failure must not keep the rest from running
            log.error("shutdown step %s failed", getattr(fn, "__name__", fn), exc_info=True)
