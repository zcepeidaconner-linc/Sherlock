"""Connection strings: shown without the password, refused without quoting
them, and given TLS whenever the database is not on this machine."""

from __future__ import annotations

import pytest

from server.data import db

SECRET = "s3cr3t-pa55"


def test_describe_never_shows_the_password(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"postgresql://app_server.ref:{SECRET}@pooler.example.com:5432/postgres")
    assert db.describe() == "pooler.example.com:5432/postgres as app_server.ref"


def test_a_malformed_string_is_refused_without_being_quoted(monkeypatch):
    # An unencoded @ in the password moves the rest of it into the host.
    url = f"postgresql://app_server:{SECRET}@x@pooler.example.com:5432/postgres"
    with pytest.raises(db.MalformedConnectionString) as caught:
        db.check_connection_string(url)
    assert SECRET not in str(caught.value)
    monkeypatch.setenv("DATABASE_URL", url)
    assert SECRET not in (db.describe() or "")


def test_tls_is_required_for_any_database_off_this_machine():
    remote = db.conninfo_with_defaults("postgresql://u:p@pooler.example.com:5432/postgres")
    assert "sslmode=require" in remote
    local = db.conninfo_with_defaults("postgresql://u:p@127.0.0.1:54402/postgres")
    assert "sslmode" not in local
    chosen = db.conninfo_with_defaults("postgresql://u:p@pooler.example.com/postgres?sslmode=verify-full")
    assert "sslmode=verify-full" in chosen


def test_on_this_machine_means_a_socket_or_loopback():
    assert db.on_this_machine("postgresql://u:p@127.0.0.1:54402/postgres")
    assert db.on_this_machine("postgresql://u:p@localhost/postgres")
    assert db.on_this_machine("postgresql:///postgres?host=/var/run/postgresql")
    assert not db.on_this_machine("postgresql://u:p@pooler.example.com/postgres")
    assert not db.on_this_machine("postgresql://u:p@127.0.0.1,pooler.example.com/postgres")


def test_without_a_database_url_connecting_says_what_to_set(monkeypatch):
    for key in ("DATABASE_URL", "APP_DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)
    db.close_pool()
    with pytest.raises(db.DatabaseError, match="DATABASE_URL is not set"):
        with db.connect():
            pass


def test_as_user_needs_a_user():
    with pytest.raises(ValueError, match="sub"):
        with db.as_user({"email": "someone@example.org"}):
            pass
