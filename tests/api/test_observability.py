"""Sentry for the API: unexpected errors reported with the email and nothing
else; expected errors not reported at all."""

from __future__ import annotations

import pytest
import sentry_sdk
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from server.api.core import errors
from server.api.core.config import Settings
from server.api.core.observability import capture_job_failure, init_sentry, set_user

FAKE_DSN = "https://public@example.ingest.us.sentry.io/1"


class CaptureTransport(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.envelopes = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope)


def _events(transport: CaptureTransport) -> list[dict]:
    sentry_sdk.flush()
    return [item.payload.json for env in transport.envelopes
            for item in env.items if item.type == "event"]


@pytest.fixture
def captured():
    # Settings built from arguments, never from the environment: sentry_sdk.init
    # falls back to the SENTRY_DSN variable, so a DSN left there would switch
    # reporting on for every test that runs after these.
    transport = CaptureTransport()
    assert init_sentry(Settings(_env_file=None, SENTRY_DSN=FAKE_DSN, env="test"), transport=transport)
    yield transport
    sentry_sdk.get_client().close()
    sentry_sdk.init(dsn="")


def _app() -> FastAPI:
    app = FastAPI()
    errors.install(app)

    @app.post("/boom")
    async def boom(request: Request):
        set_user("someone@example.org")
        await request.body()
        raise RuntimeError("the database went away")

    @app.get("/expected")
    def expected():
        raise HTTPException(status_code=404, detail="No such note.")

    return app


def test_off_without_a_dsn():
    assert init_sentry(Settings(_env_file=None, env="test")) is False


def test_an_unexpected_error_is_reported_with_the_email_and_no_secrets(captured):
    r = TestClient(_app(), raise_server_exceptions=False).post(
        "/boom", content=b'{"amount": 1234567}',
        headers={"Authorization": "Bearer secret-token", "Cookie": "session=abc",
                 "Cf-Access-Jwt-Assertion": "access-token", "Cf-Connecting-Ip": "203.0.113.9"})
    assert r.status_code == 500
    [event] = [e for e in _events(captured) if e.get("exception")]
    assert event["event_id"] == r.json()["error_id"]
    assert event["user"] == {"email": "someone@example.org"}
    request = event.get("request", {})
    assert "data" not in request and "cookies" not in request
    headers = {k.lower() for k in request.get("headers", {})}
    assert not headers & {"authorization", "cookie", "cf-access-jwt-assertion", "cf-connecting-ip"}
    frames = event["exception"]["values"][-1]["stacktrace"]["frames"]
    assert all("vars" not in frame for frame in frames)


def test_an_expected_error_is_not_reported(captured):
    TestClient(_app()).get("/expected")
    assert [e for e in _events(captured) if e.get("exception")] == []


def test_a_failed_job_is_reported_with_its_id_and_kind(captured):
    try:
        raise ValueError("job blew up")
    except ValueError:
        event_id = capture_job_failure("ab" * 16, "export")
    [event] = _events(captured)
    assert event["event_id"] == event_id
    assert event["tags"]["job_id"] == "ab" * 16
    assert event["tags"]["job_kind"] == "export"
