"""Settings: what production turns on by itself, and the lists read from text."""

from __future__ import annotations

from server.api.core.config import get_settings, release


def test_login_is_required_in_production_and_optional_elsewhere(fresh_settings):
    fresh_settings.setenv("APP_ENV", "production")
    assert get_settings().login_required is True
    get_settings.cache_clear()
    fresh_settings.setenv("APP_ENV", "dev")
    assert get_settings().login_required is False
    get_settings.cache_clear()
    fresh_settings.setenv("APP_REQUIRE_LOGIN", "1")
    assert get_settings().login_required is True


def test_the_supabase_url_is_read_under_the_browser_s_name_too(fresh_settings):
    fresh_settings.setenv("VITE_SUPABASE_URL", "https://abc.supabase.co")
    assert get_settings().supabase_url == "https://abc.supabase.co"


def test_access_counts_as_configured_only_with_both_values(fresh_settings):
    fresh_settings.setenv("APP_CF_ACCESS_TEAM_DOMAIN", "team.cloudflareaccess.com")
    assert get_settings().access_configured is False
    get_settings.cache_clear()
    fresh_settings.setenv("APP_CF_ACCESS_AUD", "aud")
    assert get_settings().access_configured is True


def test_outbound_hosts_are_a_clean_lower_case_set(fresh_settings):
    fresh_settings.setenv("APP_OUTBOUND_HOSTS", " API.example.org, ,files.example.org ")
    assert get_settings().allowed_outbound_hosts == frozenset({"api.example.org", "files.example.org"})
    get_settings.cache_clear()
    fresh_settings.setenv("APP_OUTBOUND_HOSTS", "")
    assert get_settings().allowed_outbound_hosts == frozenset()


def test_the_release_comes_from_the_deployment(monkeypatch):
    release.cache_clear()
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "f" * 40)
    try:
        assert release() == "f" * 40
    finally:
        release.cache_clear()
