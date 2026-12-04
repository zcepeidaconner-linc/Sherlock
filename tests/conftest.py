"""Fixtures every test may use: settings that start fresh, the local Supabase
stack as the app sees it, and members signed in to it with real tokens.

The local stack's port comes from supabase/config.toml, and app_server's local
password from supabase/seed.sql, so `make db-start` is the only setup. A test
that needs the stack fails, rather than skips, when it is not running: CI must
never pass by skipping the database.
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import Path

import httpx2
import psycopg
import pytest

from server.api.core.config import Settings, get_settings
from server.data import db

ROOT = Path(__file__).resolve().parents[1]
_PORT = tomllib.loads((ROOT / "supabase" / "config.toml").read_text())["db"]["port"]
APP_SERVER_URL = f"postgresql://app_server:app-server-local-only@127.0.0.1:{_PORT}/postgres"
ADMIN_URL = f"postgresql://postgres:postgres@127.0.0.1:{_PORT}/postgres"


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    """Tests read only the environment they set, never a developer's .env."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setattr(db, "_read_dotenv", lambda path=None: {})
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fresh_settings(monkeypatch):
    """Settings read afresh from the environment this test sets."""
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


@pytest.fixture
def local_database(monkeypatch):
    """DATABASE_URL is app_server on the local stack, with a pool of its own."""
    try:
        psycopg.connect(ADMIN_URL, connect_timeout=5).close()
    except psycopg.OperationalError:
        pytest.fail(f"The local Supabase stack is not answering on port {_PORT}: run make db-start")
    monkeypatch.setenv("DATABASE_URL", APP_SERVER_URL)
    db.close_pool()
    yield
    db.close_pool()


@pytest.fixture(scope="session")
def local_auth() -> dict:
    """The local stack's API URL and keys, from `supabase status` (the Makefile's
    pinned CLI), for tests that sign real users in."""
    try:
        out = subprocess.run(["npx", "--yes", "supabase@2.120.0", "status", "-o", "json"],
                             cwd=ROOT, capture_output=True, text=True, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError):
        pytest.fail("Could not read the local stack's keys: run make db-start")
    status = json.loads(out.stdout[out.stdout.index("{"):])
    return {"url": status["API_URL"], "publishable": status["PUBLISHABLE_KEY"],
            "secret": status["SECRET_KEY"]}


def admin(sql: str, params: tuple = ()) -> list[tuple]:
    """Run SQL as postgres on the local stack, for setting up and checking tests."""
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


PASSWORD = "Correct-Horse-9-local"


@pytest.fixture
def signed_in(local_auth, local_database, fresh_settings):
    """sign_in(email) -> a real access token from the local Supabase Auth, with the
    login on and members.test an allowed domain; the users go away afterwards."""
    url, secret = local_auth["url"], local_auth["secret"]
    admin_headers = {"apikey": secret, "Authorization": f"Bearer {secret}"}
    made: list[str] = []
    admin("insert into app.allowed_email_domains (domain) values ('members.test') on conflict do nothing")
    mfa = admin("select mfa_required from app.membership")[0][0]

    def sign_in(email: str) -> str:
        r = httpx2.post(f"{url}/auth/v1/admin/users", headers=admin_headers,
                        json={"email": email, "password": PASSWORD, "email_confirm": True})
        assert r.status_code == 200, r.text
        made.append(r.json()["id"])
        r = httpx2.post(f"{url}/auth/v1/token?grant_type=password",
                        headers={"apikey": local_auth["publishable"]},
                        json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return r.json()["access_token"]

    fresh_settings.setenv("APP_REQUIRE_LOGIN", "1")
    fresh_settings.setenv("VITE_SUPABASE_URL", url)
    yield sign_in
    for user_id in made:
        httpx2.delete(f"{url}/auth/v1/admin/users/{user_id}", headers=admin_headers)
    admin("update app.membership set mfa_required = %s", (mfa,))
    admin("delete from app.allowed_email_domains where domain = 'members.test'")
