"""A body over the limit answers 413, declared or streamed."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from server.api.core import errors
from server.api.core.limits import BodySizeLimitMiddleware


def _client(limit: int = 100) -> TestClient:
    app = FastAPI()
    errors.install(app)

    @app.post("/api/echo")
    async def echo(request: Request):
        return {"size": len(await request.body())}

    app.add_middleware(BodySizeLimitMiddleware, max_bytes=limit)
    return TestClient(app)


def test_a_body_within_the_limit_passes():
    assert _client().post("/api/echo", content=b"x" * 100).json() == {"size": 100}


def test_a_declared_body_over_the_limit_is_refused_before_the_route_runs():
    r = _client().post("/api/echo", content=b"x" * 101)
    assert (r.status_code, r.json()) == (413, {"detail": "The request is too large."})


def test_a_streamed_body_that_runs_past_the_limit_is_refused():
    def chunks():
        for _ in range(5):
            yield b"x" * 40          # no Content-Length: sent chunked

    r = _client().post("/api/echo", content=chunks())
    assert r.status_code == 413
