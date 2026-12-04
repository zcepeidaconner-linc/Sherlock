"""/health and /health/db: open, cheap, and never the password (spec section 3).

/health answers 200 whenever the process is up, with what it knows about
itself; the platform restarts an instance whose health check fails, and
restarting does not fix a missing setting. /health/db makes one round trip to
the database.
"""

from __future__ import annotations

from fastapi import APIRouter

from server.data import db

from .config import get_settings, release
from .errors import unexpected

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "env": settings.env,
        "release": release() or "unknown",
        "database": {"configured": db.configured(), "target": db.describe()},
        "login": {"required": settings.login_required, "configured": bool(settings.supabase_url)},
        "access": {"enforced": settings.access_configured},
        "frontend": {"served": (settings.frontend_dist / "index.html").is_file()},
    }


# HEAD as well, for uptime monitors and Cloudflare's probes; one operation in
# the schema, so the generated API types have one name for it.
router.head("/health", include_in_schema=False)(health)


@router.get("/health/db")
def health_db() -> dict:
    try:
        ms = db.ping()
    except Exception as exc:  # noqa: BLE001 - reported under an error ID
        raise unexpected(exc, status_code=503) from None
    return {"status": "ok", "round_trip_ms": round(ms, 1)}
