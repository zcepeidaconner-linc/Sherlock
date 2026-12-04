"""GET /api/me, the schema printer, and the health check's operations."""

from __future__ import annotations

import json
import subprocess
import sys
import warnings

from fastapi.testclient import TestClient

from server.api import main
from tests.conftest import ROOT


def build(fresh_settings) -> TestClient:
    fresh_settings.setenv("APP_FRONTEND_DIST", "/nonexistent/web/dist")
    return TestClient(main.create_app())


def test_me_answers_who_the_api_takes_the_caller_to_be(fresh_settings):
    # With the login off, as on a laptop by default, nobody is named.
    assert build(fresh_settings).get("/api/me").json() == {"email": None}


def test_health_answers_head_and_names_one_operation(fresh_settings):
    c = build(fresh_settings)
    assert c.head("/health").status_code == 200
    with warnings.catch_warnings():
        warnings.simplefilter("error")       # FastAPI warns on a duplicate operation id
        schema = c.app.openapi()
    assert list(schema["paths"]["/health"]) == ["get"]


def test_the_schema_printer_prints_the_routes_the_front_end_calls():
    out = subprocess.run([sys.executable, "-m", "server.api.openapi"], cwd=ROOT, capture_output=True,
                         text=True, check=True, timeout=60)
    schema = json.loads(out.stdout)
    assert {"/api/me", "/api/jobs/{job_id}", "/health"} <= set(schema["paths"])
    assert schema["components"]["schemas"]["Me"]["required"] == ["email"]
