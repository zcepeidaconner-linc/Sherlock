"""db.as_user and db.as_system against the local stack (spec section 2, Tests).

A table that exists only for these tests, written the way README.md's "Adding
a table" says, proves that app_server reads nothing in api on its own, and that
acting for a user applies exactly that user's rules.
"""

from __future__ import annotations

import pytest

from server.data import db
from tests.conftest import admin

ALICE = {"sub": "00000000-0000-0000-0000-0000000000a1", "email": "alice@members.test",
         "role": "authenticated", "aal": "aal2", "is_anonymous": False}
BOB = {**ALICE, "sub": "00000000-0000-0000-0000-0000000000b0", "email": "bob@members.test"}
MALLORY = {**ALICE, "sub": "00000000-0000-0000-0000-0000000000c0", "email": "mallory@outsider.invalid"}


@pytest.fixture(scope="module")
def probe_table():
    admin("""
        insert into app.allowed_email_domains (domain) values ('members.test') on conflict do nothing;
        create table api.server_probe (
            id          bigint generated always as identity primary key,
            title       text not null,
            created_by  uuid not null,
            created_at  timestamptz not null,
            updated_by  uuid not null,
            updated_at  timestamptz not null
        );
        alter table api.server_probe enable row level security;
        alter table api.server_probe force row level security;
        create policy server_probe_select on api.server_probe for select to authenticated
          using ((select app.is_member()));
        create policy server_probe_insert on api.server_probe for insert to authenticated
          with check ((select app.is_member()));
        grant select, insert on api.server_probe to authenticated;
        create trigger server_probe_stamp before insert or update on api.server_probe
          for each row execute function app.stamp();
    """)
    mfa = admin("select mfa_required from app.membership")[0][0]
    admin("update app.membership set mfa_required = true")
    yield
    admin("update app.membership set mfa_required = %s", (mfa,))
    admin("drop table api.server_probe; delete from app.allowed_email_domains where domain = 'members.test'")


@pytest.fixture
def stack(local_database, probe_table):
    admin("truncate api.server_probe")
    yield


def test_app_server_on_its_own_reads_nothing_in_api(stack):
    with pytest.raises(db.InsufficientPrivilege):
        with db.as_system() as conn:
            conn.execute("select count(*) from api.server_probe")


def test_as_system_is_app_server(stack):
    with db.as_system() as conn:
        assert conn.execute("select current_user").fetchone()[0] == "app_server"


def test_acting_for_a_member_applies_their_rules_and_stamps_their_rows(stack):
    with db.as_user(ALICE) as conn:
        conn.execute("insert into api.server_probe (title, created_by) values ('x', %s)", (BOB["sub"],))
    with db.as_user(BOB) as conn:
        rows = conn.execute("select title, created_by::text from api.server_probe").fetchall()
    assert rows == [("x", ALICE["sub"])]


def test_acting_for_an_outsider_reads_nothing_and_writes_nothing(stack):
    with db.as_user(ALICE) as conn:
        conn.execute("insert into api.server_probe (title) values ('seen?')")
    with db.as_user(MALLORY) as conn:
        assert conn.execute("select count(*) from api.server_probe").fetchone()[0] == 0
    with pytest.raises(db.InsufficientPrivilege):
        with db.as_user(MALLORY) as conn:
            conn.execute("insert into api.server_probe (title) values ('planted')")


def test_acting_for_a_member_without_mfa_reads_nothing(stack):
    with db.as_user(ALICE) as conn:
        conn.execute("insert into api.server_probe (title) values ('seen?')")
    with db.as_user({**ALICE, "aal": "aal1"}) as conn:
        assert conn.execute("select count(*) from api.server_probe").fetchone()[0] == 0


def test_the_connection_goes_back_to_the_pool_as_app_server(stack):
    # Review Focus: the role and the claims are local to the transaction, so the
    # next borrower of the same pooled connection is not the previous user.
    with db.as_user(ALICE) as conn:
        assert conn.execute("select current_user").fetchone()[0] == "authenticated"
    with db.as_system() as conn:
        assert conn.execute("select current_user, coalesce(current_setting('request.jwt.claims', true), '')").fetchone() == ("app_server", "")


def test_a_failed_transaction_rolls_back(stack):
    with pytest.raises(RuntimeError):
        with db.as_user(ALICE) as conn:
            conn.execute("insert into api.server_probe (title) values ('kept?')")
            raise RuntimeError("the route failed after writing")
    assert admin("select count(*) from api.server_probe")[0][0] == 0
