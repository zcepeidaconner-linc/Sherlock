"""GET /api/notes/export with real tokens from the local Supabase Auth: the
login's refusals, and a member's export holding exactly the notes the rules
allow, recorded in the audit log."""

from __future__ import annotations

import csv
import io

import httpx2
import pytest
from fastapi.testclient import TestClient

from server.api import main
from tests.conftest import admin

EXPORT = "/api/notes/export"


def export(token: str | None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return TestClient(main.create_app()).get(EXPORT, headers=headers)


@pytest.fixture
def write_note(local_auth):
    """write_note(token, title, body) -> id, through the REST API as that member,
    as the browser writes; the notes go away afterwards."""
    made: list[int] = []

    def write(token: str, title: str, body: str = "") -> int:
        r = httpx2.post(f"{local_auth['url']}/rest/v1/notes",
                        headers={"apikey": local_auth["publishable"], "Authorization": f"Bearer {token}",
                                 "Prefer": "return=representation"},
                        json={"title": title, "body": body})
        assert r.status_code == 201, r.text
        made.append(r.json()[0]["id"])
        return made[-1]

    yield write
    if made:
        admin("delete from api.notes where id = any(%s)", (made,))


def test_without_a_token_the_export_is_refused(signed_in):
    r = export(None)
    assert (r.status_code, r.json()["code"]) == (401, "LOGIN_REQUIRED")


def test_an_outside_domain_is_refused(signed_in):
    admin("update app.membership set mfa_required = false")
    r = export(signed_in("live@outsider.invalid"))
    assert (r.status_code, r.json()["code"]) == (403, "ACCOUNT_NOT_ALLOWED")


def test_a_member_without_mfa_is_asked_for_it(signed_in):
    admin("update app.membership set mfa_required = true")
    r = export(signed_in("live@members.test"))
    assert (r.status_code, r.json()["code"]) == (403, "MFA_REQUIRED")


def test_a_member_exports_exactly_the_notes_the_rules_allow(signed_in, write_note):
    admin("update app.membership set mfa_required = false")
    alice, bob = signed_in("alice@members.test"), signed_in("bob@members.test")
    write_note(alice, "Alice's", "first")
    write_note(bob, "=1+1", "bob's, which alice may read")

    r = export(alice)
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"].startswith('attachment; filename="notes-')
    assert r.headers["cache-control"] == "no-store"
    table = list(csv.reader(io.StringIO(r.text.removeprefix("﻿"))))
    allowed = admin("select id::text, title from api.notes order by created_at desc, id desc")
    assert [(row[0], row[1].removeprefix("'")) for row in table[1:]] == allowed
    assert "'=1+1" in [row[1] for row in table[1:]]

    logged = admin("select actor_email, subject_id from app.audit_log "
                   "where action = 'notes_exported' order by id desc limit 1")
    assert logged == [("alice@members.test", f"{len(allowed)} notes")]
