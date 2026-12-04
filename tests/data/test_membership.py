"""The API reads the same membership rules app.is_member() does."""

from __future__ import annotations

from server.api.core.membership import from_database
from tests.conftest import admin


def test_the_rules_come_from_the_database(local_database):
    admin("insert into app.allowed_email_domains (domain) values ('members.test') on conflict do nothing")
    try:
        rules = from_database()
        assert "members.test" in rules.domains
        assert rules.mfa_required == admin("select mfa_required from app.membership")[0][0]
    finally:
        admin("delete from app.allowed_email_domains where domain = 'members.test'")
