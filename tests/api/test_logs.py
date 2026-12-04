"""One JSON line per request: the route template, never the path, and never a
header, body or token."""

from __future__ import annotations

import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.api.core.logs import RequestLogMiddleware


def _client() -> TestClient:
    app = FastAPI()

    @app.post("/api/things/{thing_id}")
    def thing(thing_id: str):
        return {"ok": True}

    app.add_middleware(RequestLogMiddleware)
    return TestClient(app)


def _lines(caplog) -> list[dict]:
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == "server.requests"]


def test_a_request_is_one_line_with_the_route_template(caplog):
    caplog.set_level(logging.INFO, logger="server.requests")
    r = _client().post("/api/things/secret-thing-42", json={"password": "hunter2"},
                       headers={"Authorization": "Bearer token-abc"})
    [line] = _lines(caplog)
    assert line["route"] == "/api/things/{thing_id}"
    assert (line["method"], line["status"]) == ("POST", 200)
    assert line["request_id"] == r.headers["x-request-id"]
    assert isinstance(line["duration_ms"], float)
    text = caplog.text
    for secret in ("secret-thing-42", "hunter2", "token-abc"):
        assert secret not in text


def test_a_plain_incoming_request_id_is_kept_and_anything_else_replaced(caplog):
    caplog.set_level(logging.INFO, logger="server.requests")
    c = _client()
    assert c.post("/api/things/1", headers={"X-Request-ID": "abc-123-def-456"}).headers["x-request-id"] == "abc-123-def-456"
    injected = c.post("/api/things/1", headers={"X-Request-ID": "bad\nline"}).headers["x-request-id"]
    assert injected != "bad\nline" and len(injected) == 32


def test_an_unmatched_path_is_logged_without_the_path(caplog):
    caplog.set_level(logging.INFO, logger="server.requests")
    _client().get("/nothing/here/secret-path")
    [line] = _lines(caplog)
    assert (line["route"], line["status"]) == ("(unmatched)", 404)
    assert "secret-path" not in caplog.text
