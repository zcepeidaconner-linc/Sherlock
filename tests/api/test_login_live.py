"""The login with real tokens from the local Supabase Auth: its keys, its
issuer and its claims, as production's project signs them."""

from __future__ import annotations

from fastapi.testclient import TestClient

from server.api import main
from tests.conftest import admin

JOB = "/api/jobs/" + "a" * 32


def call(token: str):
    return TestClient(main.create_app()).get(JOB, headers={"Authorization": f"Bearer {token}"})


def test_a_member_s_real_token_passes(signed_in):
    admin("update app.membership set mfa_required = false")
    assert call(signed_in("live@members.test")).status_code == 404     # through the login: no such job


def test_a_real_token_without_mfa_is_asked_for_it(signed_in):
    admin("update app.membership set mfa_required = true")
    r = call(signed_in("live@members.test"))
    assert (r.status_code, r.json()["code"]) == (403, "MFA_REQUIRED")


def test_a_real_token_for_an_outside_domain_is_refused(signed_in):
    # An administrator can create such an account (the sign-up hook does not
    # run for them); the API refuses it all the same.
    admin("update app.membership set mfa_required = false")
    r = call(signed_in("live@outsider.invalid"))
    assert (r.status_code, r.json()["code"]) == (403, "ACCOUNT_NOT_ALLOWED")


def test_me_names_the_member_a_real_token_belongs_to(signed_in):
    admin("update app.membership set mfa_required = false")
    token = signed_in("live@members.test")
    r = TestClient(main.create_app()).get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert r.json() == {"email": "live@members.test"}
