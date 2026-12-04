"""Cloudflare Access, verified again at the origin."""

from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from server.api.core.access import CloudflareAccessMiddleware
from server.api.core.login import who
from tests.api.test_login import FakeJwks

TEAM = "example.cloudflareaccess.com"
AUD = "aud-tag-for-this-app"


@pytest.fixture(scope="module")
def keypair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


def make_app(public, jwks=None) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/whoami")
    def whoami(request: Request):
        return {"email": who(request)}

    app.add_middleware(CloudflareAccessMiddleware, team_domain=TEAM, aud=AUD,
                       jwks=jwks or FakeJwks(public))
    return app


def access_token(private, **overrides) -> str:
    claims = {"aud": [AUD], "iss": f"https://{TEAM}", "email": "someone@members.test",
              "iat": int(time.time()), "exp": int(time.time()) + 600}
    claims.update(overrides)
    return jwt.encode(claims, private, algorithm="RS256")


def test_health_is_exempt(keypair):
    _, public = keypair
    assert TestClient(make_app(public)).get("/health").status_code == 200


def test_no_access_token_is_refused(keypair):
    _, public = keypair
    assert TestClient(make_app(public)).get("/api/whoami").status_code == 401


def test_a_valid_token_passes_by_header_or_cookie_and_names_the_person(keypair):
    private, public = keypair
    c = TestClient(make_app(public))
    r = c.get("/api/whoami", headers={"Cf-Access-Jwt-Assertion": access_token(private)})
    assert r.json() == {"email": "someone@members.test"}
    c.cookies.set("CF_Authorization", access_token(private))
    assert c.get("/api/whoami").status_code == 200


def test_another_application_issuer_or_an_expired_token_is_refused(keypair):
    private, public = keypair
    c = TestClient(make_app(public))
    for bad in (access_token(private, aud=["another-app"]),
                access_token(private, iss="https://other.cloudflareaccess.com"),
                access_token(private, exp=int(time.time()) - 120)):
        assert c.get("/api/whoami", headers={"Cf-Access-Jwt-Assertion": bad}).status_code == 401


def test_unreachable_keys_answer_503(keypair):
    private, public = keypair
    c = TestClient(make_app(public, FakeJwks(public, jwt.PyJWKClientConnectionError("down"))))
    r = c.get("/api/whoami", headers={"Cf-Access-Jwt-Assertion": access_token(private)})
    assert r.status_code == 503


def test_an_access_token_issued_a_moment_ahead_of_this_clock_passes(keypair):
    private, public = keypair
    r = TestClient(make_app(public)).get(
        "/api/whoami", headers={"Cf-Access-Jwt-Assertion": access_token(private, iat=int(time.time()) + 5)})
    assert r.status_code == 200, r.text
