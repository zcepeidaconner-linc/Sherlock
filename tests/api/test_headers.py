"""The security headers, the Content-Security-Policy, caching, and CORS."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.api.core.headers import HeadersMiddleware, content_security_policy, cors_origins

SUPABASE = "https://abcdefgh.supabase.co"


def _client(csp: str = "default-src 'self'") -> TestClient:
    app = FastAPI()

    @app.get("/{path:path}")
    def anything(path: str):
        return {"path": path}

    app.add_middleware(HeadersMiddleware, csp=csp)
    return TestClient(app)


def test_every_response_carries_the_security_headers():
    r = _client().get("/api/anything")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
    assert r.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert r.headers["cross-origin-opener-policy"] == "same-origin"
    assert r.headers["content-security-policy"] == "default-src 'self'"


def test_hashed_assets_are_cached_for_a_year():
    c = _client()
    assert c.get("/assets/index-abc123.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "cache-control" not in c.get("/api/thing").headers


def test_the_csp_allows_only_the_app_and_supabase_by_default():
    csp = content_security_policy(SUPABASE + "/")
    assert csp == ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
                   f"img-src 'self' data: blob: {SUPABASE}; connect-src 'self' {SUPABASE}; "
                   "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp


def test_sentry_and_posthog_are_allowed_only_when_their_keys_are_set():
    csp = content_security_policy(SUPABASE, sentry=True, posthog=True)
    assert f"connect-src 'self' {SUPABASE} https://*.ingest.us.sentry.io https://*.posthog.com;" in csp
    assert "sentry" not in content_security_policy(SUPABASE, posthog=True)
    assert "posthog" not in content_security_policy(SUPABASE, sentry=True)


def test_production_takes_no_cross_origin_calls_and_null_is_never_allowed():
    assert cors_origins(production=True) == []
    assert cors_origins(production=False) == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert "null" not in cors_origins(production=False)
