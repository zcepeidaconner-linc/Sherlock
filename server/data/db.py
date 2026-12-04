"""The one place the server gets a database connection (spec section 3).

DATABASE_URL names the database, from the environment or from .env at the
repo root. In production it is app_server's Supabase session-pooler URI; on a
laptop and in the tests it is app_server on the local stack (.env.example).

Three ways in, each one transaction that commits on a clean exit and rolls
back on an exception:

    with db.as_user(claims) as conn:   work done for a signed-in user. The
                                       transaction runs as `authenticated` with
                                       that user's verified claims, so every
                                       access rule applies exactly as it does to
                                       the browser.
    with db.as_system() as conn:       work with no user behind it, as app_server
                                       itself: it can read the membership rules
                                       and write app.jobs, and nothing in api.
    with db.connect() as conn:         the plain connection both are built on.

A connection string is never logged or shown: describe() gives host, port,
database and user, and a string that does not parse is refused with fixed text,
because libpq's own parse errors can quote the password.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg import conninfo as _conninfo
from psycopg_pool import ConnectionPool, PoolTimeout

_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_URL_KEYS = ("DATABASE_URL", "APP_DATABASE_URL")
POOL_MAX = int(os.environ.get("APP_DB_POOL_MAX", "4"))
POOL_TIMEOUT = float(os.environ.get("APP_DB_POOL_TIMEOUT", "15"))
# How long the pool keeps retrying one failed attempt to connect. psycopg's
# default is 300 s, which leaves every request timing out long after a network
# blip is over; a short one is abandoned and the next request starts afresh.
POOL_RECONNECT = float(os.environ.get("APP_DB_POOL_RECONNECT", "30"))

#: The error a UNIQUE, FOREIGN KEY or CHECK constraint raises, and the one a
#: row-level security rule or a missing grant raises. Re-exported so callers
#: catch names from here rather than importing the driver.
IntegrityError = psycopg.errors.IntegrityError
InsufficientPrivilege = psycopg.errors.InsufficientPrivilege


class DatabaseError(Exception):
    """The database cannot be reached, or is not configured."""


class MalformedConnectionString(DatabaseError):
    """A connection string that does not parse into a host, port and database.
    Its message never quotes the string."""


_MALFORMED = ("the database connection string does not parse into a host, port and database "
              "name. In a URI, @ / % and spaces in the password must be percent-encoded "
              "(%40, %2F, %25 and %20).")
_HOST = re.compile(r"(/.*|[A-Za-z0-9_.:\[\]-]*)")     # a socket folder, a name, or an address
_PORT = re.compile(r"[0-9]*")
_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _read_dotenv(path: Path = _ENV_FILE) -> dict[str, str]:
    """KEY=VALUE lines from .env, quotes stripped. A missing file is {}."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def database_url() -> str | None:
    """The configured connection string, or None. The environment wins over .env."""
    for key in _URL_KEYS:
        if os.environ.get(key):
            return os.environ[key].strip()
    dotenv = _read_dotenv()
    for key in _URL_KEYS:
        if dotenv.get(key):
            return dotenv[key]
    return None


def configured() -> bool:
    return database_url() is not None


def check_connection_string(url: str) -> None:
    """Raise MalformedConnectionString unless url parses into a plausible host,
    port and database name. Checked before the string is used or shown."""
    try:
        parts = _conninfo.conninfo_to_dict(url)
    except Exception:  # noqa: BLE001 - libpq's message can quote the password
        raise MalformedConnectionString(_MALFORMED) from None
    hosts = str(parts.get("host") or "").split(",")
    ports = str(parts.get("port") or "").split(",")
    if (not all(_HOST.fullmatch(h) for h in hosts) or not all(_PORT.fullmatch(p) for p in ports)
            or "@" in str(parts.get("dbname") or "")):
        raise MalformedConnectionString(_MALFORMED)


def describe() -> str | None:
    """host:port/dbname as user - never the password. For /health and logs."""
    url = database_url()
    if not url:
        return None
    try:
        check_connection_string(url)
    except MalformedConnectionString:
        return "(DATABASE_URL does not parse; see the logs)"
    parts = _conninfo.conninfo_to_dict(url)
    return (f"{parts.get('host', '?')}:{parts.get('port', '5432')}/{parts.get('dbname', '?')} "
            f"as {parts.get('user', '?')}")


def on_this_machine(url: str | None = None) -> bool:
    """Is the database on this machine (a Unix socket or a loopback host)? The
    local stack is; production's Supabase is shared with other servers. False
    when nothing is configured or the string does not parse."""
    url = database_url() if url is None else url
    if not url:
        return False
    try:
        check_connection_string(url)
    except MalformedConnectionString:
        return False
    hosts = str(_conninfo.conninfo_to_dict(url).get("host") or "").split(",")
    return all(not h or h.startswith("/") or h.strip("[]").lower() in _LOOPBACK for h in hosts)


def conninfo_with_defaults(url: str) -> str:
    """What a hosted Postgres needs and a URL usually leaves out: TLS for
    anything not on this machine (a choice already in the URL is kept), the
    application's name, and a connect timeout so a dead network is an error
    rather than a hung request."""
    check_connection_string(url)
    parts = _conninfo.conninfo_to_dict(url)
    if not on_this_machine(url) and "sslmode" not in parts:
        parts["sslmode"] = "require"
    parts.setdefault("application_name", "server")
    parts.setdefault("connect_timeout", "10")
    return _conninfo.make_conninfo(**parts)


# ---------------------------------------------------------------------------
# The pool
# ---------------------------------------------------------------------------
_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()


def _get_pool() -> ConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            url = database_url()
            if not url:
                raise DatabaseError("DATABASE_URL is not set. Put app_server's connection string "
                                    "in the environment or in .env (see .env.example).")
            _pool = ConnectionPool(
                conninfo=conninfo_with_defaults(url),
                min_size=0, max_size=POOL_MAX, open=True, timeout=POOL_TIMEOUT,
                max_idle=300, reconnect_timeout=POOL_RECONNECT,
                # Supavisor does not keep server-side prepared statements
                # between transactions; psycopg would start preparing after
                # the fifth run of a query and then fail.
                kwargs={"prepare_threshold": None},
                check=ConnectionPool.check_connection,
                name="server",
            )
        return _pool


def close_pool() -> None:
    """Drop every pooled connection: at shutdown, and in tests that change DATABASE_URL."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            try:
                _pool.close()
            finally:
                _pool = None


@contextmanager
def connect(timeout: float = POOL_TIMEOUT) -> Iterator[psycopg.Connection]:
    """A pooled connection holding one transaction: committed on a clean exit,
    rolled back on an exception, and returned to the pool either way."""
    pool = _get_pool()
    try:
        conn = pool.getconn(timeout=timeout)
    except PoolTimeout as exc:
        raise DatabaseError(f"no database connection to {describe()} within {timeout:g} s") from exc
    try:
        yield conn
        conn.commit()
    except BaseException:
        if not conn.closed:
            conn.rollback()
        raise
    finally:
        pool.putconn(conn)


@contextmanager
def as_user(claims: Mapping[str, Any]) -> Iterator[psycopg.Connection]:
    """A transaction as `authenticated`, carrying these verified claims, the way
    the REST API runs the browser's requests: auth.uid(), auth.jwt() and every
    access rule see this user. The settings are local to the transaction, so the
    connection goes back to the pool as app_server again."""
    sub = str(claims.get("sub") or "")
    if not sub:
        raise ValueError("as_user needs a signed-in user's verified claims, with a sub")
    with connect() as conn:
        conn.execute("select set_config('role', 'authenticated', true), "
                     "set_config('request.jwt.claims', %s, true), "
                     "set_config('request.jwt.claim.sub', %s, true)",
                     (json.dumps(dict(claims)), sub))
        yield conn


@contextmanager
def as_system() -> Iterator[psycopg.Connection]:
    """A transaction as app_server itself, for work with no user behind it. It
    may read the membership rules and write app.jobs, and nothing in api: a
    system job never writes a user's rows (app.stamp() would refuse them, having
    no user to stamp)."""
    with connect() as conn:
        yield conn


def ping() -> float:
    """One round trip, in milliseconds. Raises DatabaseError or psycopg's error."""
    started = time.perf_counter()
    with connect() as conn:
        conn.execute("select 1")
    return (time.perf_counter() - started) * 1000
