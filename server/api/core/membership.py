"""The membership rules, as the API checks them (spec section 3).

Read from the database through server.data.membership, the same tables
app.is_member() reads, and kept for 60 seconds so a request does not cost a
query. A domain removed by a migration stops working in the API within a
minute, and in the database at once.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

TTL_S = 60.0


@dataclass(frozen=True)
class MembershipRules:
    domains: frozenset[str]
    mfa_required: bool


def from_database() -> MembershipRules:
    from server.data import db, membership  # noqa: PLC0415 - only when the API checks a token

    with db.as_system() as conn:
        domains, mfa_required = membership.read(conn)
    return MembershipRules(domains=domains, mfa_required=mfa_required)


class CachedRules:
    """rules() returns the rules, loading them again once they are TTL_S old."""

    def __init__(self, load: Callable[[], MembershipRules] = from_database,
                 ttl_s: float = TTL_S, clock: Callable[[], float] = time.monotonic) -> None:
        self._load, self._ttl_s, self._clock = load, ttl_s, clock
        self._rules: MembershipRules | None = None
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def __call__(self) -> MembershipRules:
        with self._lock:
            if self._rules is None or self._clock() - self._loaded_at >= self._ttl_s:
                self._rules = self._load()
                self._loaded_at = self._clock()
            return self._rules
