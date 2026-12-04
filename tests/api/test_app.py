"""The real application: what is guarded, what stays open, and how it starts."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from server.api import main
from server.api.core.config import get_settings

URL = "https://example-project.supabase.co"


def paths(routes):
    """Every path the app answers, through included routers. A route type this
    does not know fails the test rather than being skipped."""
    for route in routes:
        if hasattr(route, "path"):
            yield route.path
        elif hasattr(route, "original_router"):
            yield from paths(route.original_router.routes)
        else:
            raise AssertionError(f"unknown kind of route: {type(route).__name__}")


def build(fresh_settings, **env) -> TestClient:
    # No built front end, whatever a laptop has in web/dist: these tests are
    # about the API, and a mounted front end adds routes outside /api.
    fresh_settings.setenv("APP_FRONTEND_DIST", "/nonexistent/web/dist")
    for key, value in env.items():
        fresh_settings.setenv(key, value)
    return TestClient(main.create_app())


def test_every_route_lives_under_an_api_prefix(fresh_settings):
    app = build(fresh_settings).app
    outside = [p for p in paths(app.routes) if p.lstrip("/").split("/", 1)[0] not in main.API_PREFIXES]
    assert outside == []


def test_with_login_required_every_api_path_wants_a_token_and_health_stays_open(fresh_settings):
    c = build(fresh_settings, APP_REQUIRE_LOGIN="1", VITE_SUPABASE_URL=URL)
    assert c.get("/health").status_code == 200
    assert c.get("/health").json()["login"] == {"required": True, "configured": True}
    guarded = [p for p in paths(c.app.routes) if p.startswith("/api")]
    assert guarded, "no /api routes found"
    for path in guarded:
        r = c.get(re.sub(r"\{[^}]+\}", "x", path))
        assert r.status_code == 401, f"{path} answered {r.status_code} without a login"


def test_login_required_but_unconfigured_fails_closed(fresh_settings):
    c = build(fresh_settings, APP_REQUIRE_LOGIN="1", VITE_SUPABASE_URL="", SUPABASE_URL="",
              APP_SUPABASE_URL="")
    assert c.get("/health").status_code == 200
    assert c.get("/api/jobs/" + "a" * 32).status_code == 503


def test_production_requires_a_login_without_being_told(fresh_settings):
    fresh_settings.delenv("APP_REQUIRE_LOGIN", raising=False)
    fresh_settings.setenv("APP_ENV", "production")
    assert get_settings().login_required is True


def test_production_refuses_to_start_outside_cloudflare_access(fresh_settings):
    fresh_settings.setenv("APP_ENV", "production")
    fresh_settings.setenv("APP_CF_ACCESS_TEAM_DOMAIN", "")
    fresh_settings.setenv("APP_CF_ACCESS_AUD", "")
    with pytest.raises(RuntimeError, match="Cloudflare Access"):
        main.create_app()


def test_production_with_access_checks_it_at_the_origin(fresh_settings):
    c = build(fresh_settings, APP_ENV="production", APP_CF_ACCESS_TEAM_DOMAIN="example.cloudflareaccess.com",
              APP_CF_ACCESS_AUD="aud", VITE_SUPABASE_URL=URL)
    assert c.get("/health").status_code == 200
    r = c.get("/api/jobs/" + "a" * 32)
    assert (r.status_code, r.json()["detail"]) == (401, "no Cloudflare Access token on the request")
    assert r.headers["x-frame-options"] == "DENY"          # refusals carry the headers too
    assert c.get("/health").json()["access"] == {"enforced": True}


def test_every_response_has_the_headers_and_a_request_id(fresh_settings):
    r = build(fresh_settings, VITE_SUPABASE_URL=URL).get("/health")
    assert r.headers["content-security-policy"].startswith("default-src 'self'")
    assert URL in r.headers["content-security-policy"]
    assert re.fullmatch(r"[0-9a-f]{32}", r.headers["x-request-id"])


def test_cors_lets_only_the_dev_server_in_and_only_outside_production(fresh_settings):
    preflight = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    dev = build(fresh_settings).options("/api/jobs/x", headers=preflight)
    assert dev.headers.get("access-control-allow-origin") == "http://localhost:5173"
    other = build(fresh_settings).options("/api/jobs/x", headers={**preflight, "Origin": "null"})
    assert "access-control-allow-origin" not in other.headers


def test_a_large_body_is_refused_before_anything_reads_it(fresh_settings):
    c = build(fresh_settings, APP_MAX_BODY_BYTES="100")
    assert c.post("/api/jobs/x", content=b"x" * 101).status_code == 413


def test_the_health_page_never_shows_the_password(fresh_settings):
    c = build(fresh_settings, DATABASE_URL="postgresql://app_server.ref:pa55word@pooler.example.com:5432/postgres")
    body = c.get("/health").json()
    assert body["database"] == {"configured": True, "target": "pooler.example.com:5432/postgres as app_server.ref"}
    assert "pa55word" not in c.get("/health").text


def test_a_laptop_on_a_shared_database_leaves_its_jobs_alone(fresh_settings):
    fresh_settings.setenv("DATABASE_URL", "postgresql://u:p@pooler.example.com/postgres")
    assert main.owns_its_database() is False
    fresh_settings.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:54402/postgres")
    assert main.owns_its_database() is True
    fresh_settings.setenv("DATABASE_URL", "postgresql://u:p@pooler.example.com/postgres")
    fresh_settings.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    assert main.owns_its_database() is True


def test_a_root_path_in_front_does_not_open_the_api(fresh_settings):
    # Behind a proxy that mounts the app under a prefix (uvicorn --root-path),
    # the request's path still starts with the prefix; the login looks past it.
    fresh_settings.setenv("APP_FRONTEND_DIST", "/nonexistent/web/dist")
    fresh_settings.setenv("APP_REQUIRE_LOGIN", "1")
    fresh_settings.setenv("VITE_SUPABASE_URL", URL)
    c = TestClient(main.create_app(), root_path="/tool")
    assert c.get("/tool/api/jobs/" + "a" * 32).status_code == 401
    assert c.get("/tool/api/openapi.json").status_code == 401
    assert c.get("/tool/health").status_code == 200


def test_there_is_no_docs_page_for_the_csp_to_leave_blank(fresh_settings):
    c = build(fresh_settings)
    assert c.get("/api/docs").status_code == 404
    assert c.get("/api/openapi.json").status_code == 200


def test_production_refuses_to_start_with_the_login_turned_off(fresh_settings):
    fresh_settings.setenv("APP_ENV", "production")
    fresh_settings.setenv("APP_CF_ACCESS_TEAM_DOMAIN", "example.cloudflareaccess.com")
    fresh_settings.setenv("APP_CF_ACCESS_AUD", "aud")
    fresh_settings.setenv("APP_REQUIRE_LOGIN", "0")
    with pytest.raises(RuntimeError, match="APP_REQUIRE_LOGIN"):
        main.create_app()
