"""The app's own login, as the API enforces it.

No network: the project's signing key is replaced by one generated here and
the membership rules are given directly, so these pin the RULE - a token
signed by this project, for a member, not expired, past MFA when required -
without a Supabase project in the loop. tests/api/test_app.py pins the wiring
in the real application.
"""

from __future__ import annotations

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from server.api.core.login import (ACCOUNT_NOT_ALLOWED, LOGIN_REQUIRED, MFA_REQUIRED,
                                   SupabaseLoginMiddleware, claims_of, who)
from server.api.core.membership import CachedRules, MembershipRules

URL = "https://example-project.supabase.co"
ISS = f"{URL}/auth/v1"


class FakeJwks:
    def __init__(self, public, error: Exception | None = None) -> None:
        self.public, self.error = public, error

    def get_signing_key_from_jwt(self, token):
        if self.error:
            raise self.error

        class Key:
            key = self.public
        return Key()


@pytest.fixture(scope="module")
def keypair():
    private = ec.generate_private_key(ec.SECP256R1())
    return private, private.public_key()


def make_app(public, *, mfa_required=True, rules=None, jwks=None, url=URL) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def index():
        return {"page": "the sign-in screen has to load"}

    @app.get("/api/whoami")
    def whoami(request: Request):
        return {"email": who(request), "sub": claims_of(request)["sub"]}

    app.add_middleware(
        SupabaseLoginMiddleware, supabase_url=url, guarded=frozenset({"api"}),
        rules=rules or (lambda: MembershipRules(frozenset({"members.test"}), mfa_required)),
        jwks=jwks or FakeJwks(public))
    return app


def token(private, alg="ES256", **overrides) -> str:
    claims = {"aud": "authenticated", "iss": ISS, "sub": "user-1", "email": "someone@members.test",
              "role": "authenticated", "aal": "aal2", "is_anonymous": False,
              "iat": int(time.time()), "exp": int(time.time()) + 600}
    claims.update(overrides)
    return jwt.encode(claims, private, algorithm=alg)


def auth(value: str) -> dict:
    return {"Authorization": f"Bearer {value}"}


@pytest.fixture
def client(keypair):
    private, public = keypair
    return TestClient(make_app(public)), private


def test_the_app_shell_and_health_stay_open(client):
    c, _ = client
    assert c.get("/health").status_code == 200
    assert c.get("/").status_code == 200


def test_no_token_is_refused_as_login_required(client):
    c, _ = client
    r = c.get("/api/whoami")
    assert r.status_code == 401
    assert r.json()["code"] == LOGIN_REQUIRED
    assert r.headers["www-authenticate"] == "Bearer"


def test_a_member_passes_and_the_token_names_them(client):
    c, private = client
    r = c.get("/api/whoami", headers=auth(token(private)))
    assert r.status_code == 200, r.text
    assert r.json() == {"email": "someone@members.test", "sub": "user-1"}


def test_an_outside_domain_is_refused_as_not_allowed(client):
    c, private = client
    r = c.get("/api/whoami", headers=auth(token(private, email="someone@elsewhere.com")))
    assert (r.status_code, r.json()["code"]) == (403, ACCOUNT_NOT_ALLOWED)


def test_lookalike_domains_are_refused(client):
    c, private = client
    for email in ("a@mail.members.test", "a@members.test.evil.com", "members.test@evil.com",
                  "a@notmembers.test"):
        r = c.get("/api/whoami", headers=auth(token(private, email=email)))
        assert r.status_code == 403, email


def test_the_domain_is_compared_in_lower_case(client):
    c, private = client
    r = c.get("/api/whoami", headers=auth(token(private, email="Someone@Members.TEST")))
    assert r.status_code == 200


def test_a_member_without_mfa_is_asked_for_it(client):
    c, private = client
    r = c.get("/api/whoami", headers=auth(token(private, aal="aal1")))
    assert (r.status_code, r.json()["code"]) == (403, MFA_REQUIRED)


def test_mfa_is_not_asked_for_when_not_required(keypair):
    private, public = keypair
    c = TestClient(make_app(public, mfa_required=False))
    assert c.get("/api/whoami", headers=auth(token(private, aal="aal1"))).status_code == 200


def test_an_anonymous_session_is_not_an_account_that_may_use_the_app(client):
    c, private = client
    r = c.get("/api/whoami", headers=auth(token(private, is_anonymous=True)))
    assert (r.status_code, r.json()["code"]) == (403, ACCOUNT_NOT_ALLOWED)


def test_a_mailless_or_userless_token_is_refused(client):
    c, private = client
    for bad in (token(private, email=""), token(private, sub="")):
        assert c.get("/api/whoami", headers=auth(bad)).status_code == 401


def test_a_token_issued_a_moment_ahead_of_this_clock_passes(client):
    # This server's clock and Supabase's can differ by a second or two.
    c, private = client
    r = c.get("/api/whoami", headers=auth(token(private, iat=int(time.time()) + 5)))
    assert r.status_code == 200, r.text


def test_wrong_audience_issuer_expiry_and_key_are_refused(client):
    c, private = client
    bad = [token(private, aud="anon"),
           token(private, iss="https://another-project.supabase.co/auth/v1"),
           token(private, exp=int(time.time()) - 120),
           token(ec.generate_private_key(ec.SECP256R1()))]
    for value in bad:
        r = c.get("/api/whoami", headers=auth(value))
        assert (r.status_code, r.json()["code"]) == (401, LOGIN_REQUIRED), r.text
    assert "expired" in c.get("/api/whoami", headers=auth(bad[2])).json()["detail"]


def test_a_token_signed_with_a_shared_secret_is_refused(client):
    c, _ = client
    forged = jwt.encode({"aud": "authenticated", "iss": ISS, "sub": "user-1",
                         "email": "someone@members.test", "aal": "aal2",
                         "exp": int(time.time()) + 600}, "x" * 40, algorithm="HS256")
    assert c.get("/api/whoami", headers=auth(forged)).status_code == 401


def test_garbage_is_refused_not_a_500(client):
    c, _ = client
    for value in ("Bearer not-a-jwt", "Bearer ", "Basic abc", "Bearer a.b.c"):
        assert c.get("/api/whoami", headers={"Authorization": value}).status_code == 401, value


def test_the_cors_preflight_is_not_asked_for_a_token(client):
    c, _ = client
    assert c.options("/api/whoami").status_code != 401


def test_unconfigured_fails_closed(keypair):
    private, public = keypair
    c = TestClient(make_app(public, url=""))
    r = c.get("/api/whoami", headers=auth(token(private)))
    assert r.status_code == 503
    assert "not set" in r.json()["detail"]


def test_unreachable_keys_or_rules_answer_503_not_open(keypair):
    private, public = keypair
    no_keys = TestClient(make_app(public, jwks=FakeJwks(public, jwt.PyJWKClientConnectionError("down"))))
    assert no_keys.get("/api/whoami", headers=auth(token(private))).status_code == 503

    def broken():
        raise RuntimeError("the database went away")

    no_rules = TestClient(make_app(public, rules=broken))
    assert no_rules.get("/api/whoami", headers=auth(token(private))).status_code == 503


def test_the_rules_are_kept_for_a_minute():
    loads, now = [], [0.0]

    def load():
        loads.append(1)
        return MembershipRules(frozenset({"members.test"}), True)

    rules = CachedRules(load, ttl_s=60, clock=lambda: now[0])
    rules(); now[0] = 59; rules()
    assert len(loads) == 1
    now[0] = 60; rules()
    assert len(loads) == 2


def test_a_login_that_cannot_check_names_no_refusal(keypair):
    # Spec section 3 gives codes to 401 and 403 only. A 503 says the login could
    # not check, which says nothing about the session: the page must not sign
    # anyone out for it.
    private, public = keypair

    def broken():
        raise RuntimeError("the database went away")

    for app in (make_app(public, url=""), make_app(public, rules=broken),
                make_app(public, jwks=FakeJwks(public, jwt.PyJWKClientConnectionError("down")))):
        r = TestClient(app).get("/api/whoami", headers=auth(token(private)))
        assert r.status_code == 503
        assert "code" not in r.json()
