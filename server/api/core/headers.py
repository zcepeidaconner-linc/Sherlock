"""The headers every response carries, and who may call cross-origin (spec
sections 3 and 4).

The Content-Security-Policy lets the page run only its own code and styles,
load fonts and images only from itself (and images from Supabase's signed
links), and connect only to its own API, the Supabase project, and - only when
their keys are set - Sentry and PostHog. With no UI kit there is no runtime
CSS-in-JS, so styles need no 'unsafe-inline'.
"""

from __future__ import annotations

from typing import Any

from .paths import route_path

DEV_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
SENTRY_INGEST = "https://*.ingest.us.sentry.io"
POSTHOG = "https://*.posthog.com"


def content_security_policy(supabase_url: str | None, *, sentry: bool = False,
                            posthog: bool = False) -> str:
    supabase = (supabase_url or "").rstrip("/")
    img = " ".join(p for p in ("'self'", "data:", "blob:", supabase) if p)
    connect = " ".join(p for p in ("'self'", supabase, SENTRY_INGEST if sentry else "",
                                   POSTHOG if posthog else "") if p)
    return ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
            f"img-src {img}; connect-src {connect}; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def cors_origins(production: bool) -> list[str]:
    """Production answers no cross-origin call: the app is served from the API's
    own origin. Elsewhere only the Vite dev server may call. Never "null", which
    any sandboxed page or file:// document can send."""
    return [] if production else list(DEV_ORIGINS)


class HeadersMiddleware:
    """Pure ASGI, so streaming responses pass through untouched. Hashed assets
    are cached for a year (the page itself is served no-cache by
    core/frontend.py), and the security headers go on everything."""

    def __init__(self, app: Any, csp: str) -> None:
        self.app = app
        self.headers = [
            (b"content-security-policy", csp.encode("latin-1")),
            (b"x-frame-options", b"DENY"),
            (b"x-content-type-options", b"nosniff"),
            (b"referrer-policy", b"strict-origin-when-cross-origin"),
            (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
            (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
            (b"cross-origin-opener-policy", b"same-origin"),
        ]

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = route_path(scope)

        async def send_with_headers(message: dict) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or []) + self.headers
                if path.startswith("/assets/"):
                    headers.append((b"cache-control", b"public, max-age=31536000, immutable"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
