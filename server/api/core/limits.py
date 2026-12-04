"""Requests with a body over APP_MAX_BODY_BYTES answer 413 (spec section 3).

Uploads go from the browser straight to Supabase Storage, so the API never
needs a large body, and refusing one early keeps a slow or huge upload from
holding a worker. A declared Content-Length over the limit is refused before
the app runs; a body that runs past the limit as it streams is refused when
the route reads past it.
"""

from __future__ import annotations

from typing import Any

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

TOO_LARGE = "The request is too large."


class BodySizeLimitMiddleware:
    def __init__(self, app: Any, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for key, value in scope.get("headers") or ():
            if key == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = self.max_bytes + 1
                if declared > self.max_bytes:
                    await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
                    return
        received = 0

        async def limited_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # Raised inside the route's read of the body, where
                    # FastAPI's own handler turns it into the 413 answer.
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)
