"""Error reporting to Sentry (spec section 5).

Off unless SENTRY_DSN is set, so tests and laptops send nothing.

What is sent: unexpected errors (5xx answers and exceptions) with the route and
the signed-in email; failed background jobs, tagged with their id and kind; and
20% of requests as performance traces. What is never sent: request bodies; the
local variables of each stack frame, which can hold data and the request's raw
headers; cookies; the Authorization and Cloudflare Access token headers; and
Cloudflare's headers naming the visitor's address. scrub_event runs on traces
as well as errors, since a trace carries the request's headers too. The only
personal data is the email the login middleware attaches.
"""

from __future__ import annotations

from typing import Any

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from .config import Settings, release
from .errors import UnexpectedError

_FAILED = {*range(500, 600)}
_SECRET_HEADERS = {"authorization", "cookie", "cf-access-jwt-assertion",
                   "cf-connecting-ip", "true-client-ip", "x-forwarded-for"}


def init_sentry(settings: Settings, transport: Any = None) -> bool:
    if not settings.sentry_dsn:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.env,
        release=release() or "unknown",
        traces_sample_rate=settings.sentry_traces_sample_rate,
        # No trace headers on the server's own outgoing requests: no outside
        # service continues our traces, and some reject signed requests whose
        # headers changed.
        trace_propagation_targets=[],
        # What Sentry may collect on its own: nothing personal (the login
        # middleware adds the email itself), no cookies, no request bodies, no
        # query parameters' values, no stack-frame variables. scrub_event below
        # removes the token headers whatever this says.
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_bodies": [],
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": False,
            "gen_ai": {"inputs": False, "outputs": False},
            "graphql": {"document": False, "variables": False},
        },
        integrations=[StarletteIntegration(failed_request_status_codes=_FAILED),
                      FastApiIntegration(failed_request_status_codes=_FAILED)],
        before_send=scrub_event,
        before_send_transaction=scrub_event,
        transport=transport,
    )
    return True


def scrub_event(event: dict, hint: dict) -> dict | None:
    exc_info = hint.get("exc_info")
    if exc_info and isinstance(exc_info[1], UnexpectedError):
        return None      # errors.unexpected() already reported its cause, under this ID
    request = event.get("request") or {}
    request.pop("data", None)
    request.pop("cookies", None)
    headers = request.get("headers") or {}
    for name in [n for n in headers if n.lower() in _SECRET_HEADERS]:
        headers.pop(name)
    return event


def set_user(email: str | None) -> None:
    if email:
        sentry_sdk.get_isolation_scope().set_user({"email": email})


def set_request_id(request_id: str) -> None:
    sentry_sdk.get_isolation_scope().set_tag("request_id", request_id)


def capture_job_failure(job_id: str, kind: str) -> str | None:
    """Report the exception being handled, tagged with the job; return its event
    ID, or None while Sentry is off. Call from an except block."""
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("job_id", job_id)
        scope.set_tag("job_kind", kind)
        return sentry_sdk.capture_exception()
