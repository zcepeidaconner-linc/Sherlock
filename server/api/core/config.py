"""Application settings (spec section 3).

Every setting is an environment variable prefixed APP_, or a line in .env at
the repo root. A few are also read under the names the browser build uses
(VITE_...), so that one pair of values serves both halves: the Supabase
project's URL, and whether the browser reports to Sentry and PostHog, which
decides what the Content-Security-Policy lets the page connect to.

The database is not configured here: server/data/db.py reads DATABASE_URL
itself, because the data layer imports nothing from the api layer.
"""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# config.py -> core -> api -> server -> repo root
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=REPO_ROOT / ".env",
                                      extra="ignore")

    # "production" in the container (the Dockerfile sets it). It turns the
    # login on, and makes the Cloudflare Access settings required.
    env: str = "dev"

    # The built front end (web/dist). When it is there, the API serves it at /.
    frontend_dist: Path = REPO_ROOT / "web" / "dist"

    # --- Cloudflare Access, checked again at the origin (core/access.py) ------
    # The account's <team>.cloudflareaccess.com and the application's audience
    # tag. Production refuses to start without both.
    cf_access_team_domain: str | None = None
    cf_access_aud: str | None = None

    # --- the app's own login (core/login.py) ----------------------------------
    # The Supabase project that signs people in. Public by design: it ships in
    # the browser bundle as VITE_SUPABASE_URL.
    supabase_url: str | None = Field(default=None, validation_alias=AliasChoices(
        "APP_SUPABASE_URL", "SUPABASE_URL", "VITE_SUPABASE_URL"))
    # Must every /api request carry a signed-in member's token? None means
    # "in production, yes"; tests and a laptop stay open unless they ask.
    require_login: bool | None = None

    # --- Sentry and PostHog ----------------------------------------------------
    # Off unless set. The DSN identifies the project and grants no access.
    sentry_dsn: str | None = Field(default=None, validation_alias=AliasChoices(
        "APP_SENTRY_DSN", "SENTRY_DSN"))
    sentry_traces_sample_rate: float = 0.2
    # The browser's keys, read only to decide what the page may connect to.
    browser_sentry_dsn: str | None = Field(default=None, validation_alias=AliasChoices(
        "APP_BROWSER_SENTRY_DSN", "VITE_SENTRY_DSN"))
    posthog_key: str | None = Field(default=None, validation_alias=AliasChoices(
        "APP_POSTHOG_KEY", "VITE_POSTHOG_KEY"))

    # --- limits ------------------------------------------------------------------
    # Hosts the server may call, comma-separated (core/outbound.py). Empty: none.
    outbound_hosts: str = ""
    # Requests with a bigger body answer 413. Uploads go straight to Storage.
    max_body_bytes: int = 1_048_576
    # Background jobs run on this many threads (api/jobs/queue.py).
    job_max_workers: int = 2

    @property
    def login_required(self) -> bool:
        if self.require_login is not None:
            return self.require_login
        return self.is_production

    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() == "production"

    @property
    def access_configured(self) -> bool:
        return bool(self.cf_access_team_domain and self.cf_access_aud)

    @property
    def allowed_outbound_hosts(self) -> frozenset[str]:
        return frozenset(h.strip().lower() for h in self.outbound_hosts.split(",") if h.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def release() -> str | None:
    """Which build is running, for Sentry and /health: APP_RELEASE, or the
    commit Railway deploys (RAILWAY_GIT_COMMIT_SHA), or git on a laptop."""
    for key in ("APP_RELEASE", "RAILWAY_GIT_COMMIT_SHA"):
        value = os.environ.get(key, "").strip()
        if value:
            return value[:40]
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,  # noqa: S607
                             text=True, timeout=10, cwd=str(REPO_ROOT), check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()[:40] or None
