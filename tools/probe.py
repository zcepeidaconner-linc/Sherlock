"""Probe the live project from outside (spec section 2), with only what anyone
can see: the project's URL and its publishable key.

    python3 tools/probe.py      # PROBE_SUPABASE_URL and PROBE_PUBLISHABLE_KEY set
    make probe                  # the same, against the local stack

.github/workflows/probe.yml runs it every day. It fails when

  * the anonymous role can read a table: the REST API's schema lists one to it,
    or it reads a table the migrations create (supabase/migrations);
  * GraphQL answers: /graphql/v1 should be gone with its extension;
  * sign-ups are on: the project's public auth settings allow them, or a
    sign-up for an address at probe.invalid (a domain that can never receive
    mail) is accepted. The setting is read first because the sign-up hook
    refuses probe.invalid whether sign-ups are on or not.

Each of those is a setting a person changes in the dashboard, which no test in
the repository can see. Standard library only: it runs before anything is
installed.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"
_TABLE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?api\.(\w+)", re.IGNORECASE)


def api_tables(migrations: Path = MIGRATIONS) -> list[str]:
    """The tables the migrations create in api, in the order they appear."""
    found: list[str] = []
    for path in sorted(migrations.glob("*.sql")):
        for name in _TABLE.findall(path.read_text(encoding="utf-8")):
            if name not in found:
                found.append(name)
    return found


class Probe:
    def __init__(self, url: str, key: str, tables: list[str]) -> None:
        # A project's URL, never a file or another scheme urllib would open.
        if urllib.parse.urlsplit(url).scheme not in ("https", "http"):
            raise ValueError(f"not a project URL: {url!r}")
        self.url, self.key, self.tables = url.rstrip("/"), key, tables

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, str]:
        request = urllib.request.Request(  # noqa: S310 - the scheme is checked in __init__
            self.url + path, method=method, data=json.dumps(body).encode() if body is not None else None,
            headers={"apikey": self.key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 - as above
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as answer:
            return answer.code, answer.read().decode("utf-8", "replace")

    def anon_reads_no_table(self) -> str | None:
        status, text = self.call("GET", "/rest/v1/")
        if status == 200:
            listed = sorted(p for p in json.loads(text).get("paths", {}) if p != "/")
            if listed:
                return f"the REST API lists tables to the anonymous role: {', '.join(listed)}"
        for table in self.tables:
            status, _ = self.call("GET", f"/rest/v1/{table}?select=*&limit=1")
            if status == 200:
                return f"the anonymous role can read api.{table}"
        return None

    def graphql_is_off(self) -> str | None:
        status, _ = self.call("POST", "/graphql/v1", {"query": "{ __typename }"})
        return "GraphQL answers at /graphql/v1" if status == 200 else None

    def signup_is_refused(self) -> str | None:
        status, text = self.call("GET", "/auth/v1/settings")
        if status != 200:
            return f"could not read the auth settings (HTTP {status})"
        if json.loads(text).get("disable_signup") is not True:
            return "sign-ups are switched on: turn them off (Authentication -> Sign In / Providers)"
        email = f"probe-{secrets.token_hex(6)}@probe.invalid"
        status, _ = self.call("POST", "/auth/v1/signup", {"email": email, "password": secrets.token_urlsafe(24)})
        if status == 200:
            return (f"a sign-up was accepted: turn sign-ups off (Authentication -> Sign In / Providers), "
                    f"then delete the user {email}")
        return None

    def run(self, out=sys.stdout) -> bool:
        checks: list[tuple[str, Callable[[], str | None]]] = [
            ("the anonymous role reads no table", self.anon_reads_no_table),
            ("GraphQL is off", self.graphql_is_off),
            ("sign-ups are refused", self.signup_is_refused),
        ]
        passed = True
        for name, check in checks:
            try:
                problem = check()
            except (OSError, ValueError) as exc:
                problem = f"could not check: {exc}"
            print(f"ok    {name}" if problem is None else f"FAIL  {name}: {problem}", file=out)
            passed = passed and problem is None
        return passed


def main() -> int:
    url, key = os.environ.get("PROBE_SUPABASE_URL", ""), os.environ.get("PROBE_PUBLISHABLE_KEY", "")
    if not url or not key:
        print("Set PROBE_SUPABASE_URL and PROBE_PUBLISHABLE_KEY: the project's URL and publishable key.",
              file=sys.stderr)
        return 2
    try:
        probe = Probe(url, key, api_tables())
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0 if probe.run() else 1


if __name__ == "__main__":
    sys.exit(main())
