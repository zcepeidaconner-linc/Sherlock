"""One JSON line per request (spec section 5).

    {"request_id": ..., "method": "GET", "route": "/api/jobs/{job_id}",
     "status": 200, "duration_ms": 12.3, "user": "someone@example.org"}

The route is the template, never the path, so ids and values a user typed stay
out of the log; the user is the signed-in email the login set. Headers, bodies
and tokens are never logged. The request id is the caller's X-Request-ID when
it is a plain token, else a new one; it goes back on the response and onto the
request's Sentry events, so a log line, an error report and a user's report can
be matched.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Any

from .observability import set_request_id

log = logging.getLogger("server.requests")
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")


def _incoming_id(scope: dict) -> str | None:
    for key, value in scope.get("headers") or ():
        if key == b"x-request-id":
            text = value.decode("latin-1").strip()
            return text if _REQUEST_ID.fullmatch(text) else None
    return None


class RequestLogMiddleware:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = _incoming_id(scope) or uuid.uuid4().hex
        set_request_id(request_id)
        started = time.perf_counter()
        status = 500

        async def send_with_id(message: dict) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers") or [])
                headers.append((b"x-request-id", request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            route = scope.get("route")
            log.info(json.dumps({
                "request_id": request_id,
                "method": scope.get("method"),
                "route": getattr(route, "path", None) or "(unmatched)",
                "status": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "user": (scope.get("state") or {}).get("user_email"),
            }))
