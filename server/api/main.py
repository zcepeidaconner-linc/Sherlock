"""The application factory (spec section 3).

One deployable: the API and, when the built front end is beside it, the browser
app too, served from / so that one hostname carries the whole thing behind one
Cloudflare Access session.

    uv run uvicorn server.api.main:app --reload

Every request passes through, outermost first:

    RequestLogMiddleware     one JSON line, and an X-Request-ID on the response
    HeadersMiddleware        CSP and the security headers, on every response
    CloudflareAccess         the Access token, when configured (required in production)
    CORS                     the Vite dev server only, never in production
    SupabaseLogin            a member's token on every /api request
    BodySizeLimit            413 for a body over APP_MAX_BODY_BYTES
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from server.data import db

from .account import router as account
from .core import errors, health
from .core.access import CloudflareAccessMiddleware
from .core.config import get_settings
from .core.frontend import mount_frontend
from .core.headers import HeadersMiddleware, content_security_policy, cors_origins
from .core.lifecycle import run_shutdown
from .core.limits import BodySizeLimitMiddleware
from .core.login import SupabaseLoginMiddleware
from .core.logs import RequestLogMiddleware
from .core.membership import CachedRules
from .core.observability import init_sentry
from .jobs import router as jobs
from .jobs.queue import get_queue, reset_queue
from .notes import router as notes

log = logging.getLogger("server.app")

# Every first path segment the API owns. Everything under one of these is the
# API's (an unknown path there is a JSON 404); everything else is the front end.
API_PREFIXES = frozenset({"api", "health"})
# The ones that stay open; the rest need a member's token (core/login.py).
OPEN_PREFIXES = frozenset({"health"})


def owns_its_database() -> bool:
    """May this server change what other servers share, such as the job list?
    Only the production server, or one whose database is on its own machine. A
    laptop whose .env names production's database must not mark the live
    server's running jobs as interrupted when it starts."""
    return get_settings().is_production or db.on_this_machine()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if owns_its_database():
        try:
            left = get_queue().interrupt_unfinished()
            if left:
                log.warning("jobs: %d left unfinished by the previous process marked interrupted", left)
        except Exception:  # noqa: BLE001 - the database may be down; the app still starts
            log.error("jobs: could not mark unfinished jobs interrupted", exc_info=True)
    yield
    reset_queue()
    run_shutdown()
    db.close_pool()


def _configure_logging() -> None:
    """uvicorn configures only its own loggers; without this, the app's INFO
    lines - the request log among them - would vanish."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
    logging.getLogger("server").setLevel(logging.INFO)


def create_app() -> FastAPI:
    _configure_logging()
    settings = get_settings()
    if settings.is_production and not settings.access_configured:
        raise RuntimeError("APP_CF_ACCESS_TEAM_DOMAIN and APP_CF_ACCESS_AUD must both be set in "
                           "production: the app does not run outside Cloudflare Access.")
    if settings.is_production and not settings.login_required:
        raise RuntimeError("APP_REQUIRE_LOGIN cannot be turned off in production: every /api "
                           "request needs a signed-in member.")
    init_sentry(settings)
    # No docs pages: Swagger UI loads its script from a CDN and runs an inline
    # one, which the CSP rightly refuses, so it would only ever show blank. The
    # schema stays, under /api where the login guards it.
    app = FastAPI(title="API", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json", swagger_ui_oauth2_redirect_url=None)
    errors.install(app)

    # Added innermost first: Starlette runs the middleware added last first.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    if settings.login_required:
        app.add_middleware(SupabaseLoginMiddleware, supabase_url=settings.supabase_url,
                           rules=CachedRules(), guarded=API_PREFIXES - OPEN_PREFIXES)
    origins = cors_origins(settings.is_production)
    if origins:
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                           allow_methods=["*"], allow_headers=["*"])
    if settings.access_configured:
        app.add_middleware(CloudflareAccessMiddleware, team_domain=settings.cf_access_team_domain,
                           aud=settings.cf_access_aud)
    app.add_middleware(HeadersMiddleware, csp=content_security_policy(
        settings.supabase_url, sentry=bool(settings.browser_sentry_dsn),
        posthog=bool(settings.posthog_key)))
    app.add_middleware(RequestLogMiddleware)

    app.include_router(health.router)
    app.include_router(account.router)
    app.include_router(jobs.router)
    app.include_router(notes.router)

    if (settings.frontend_dist / "index.html").is_file():
        mount_frontend(app, settings.frontend_dist, API_PREFIXES)
    return app


app = create_app()
