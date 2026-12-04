"""The built front end, served from /."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server.api import main


@pytest.fixture
def site(fresh_settings, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>app</title>")
    (dist / "assets" / "index-abc123.js").write_text("console.log('app')")
    (dist / "robots.txt").write_text("User-agent: *")
    (tmp_path / "secret.txt").write_text("outside dist")
    fresh_settings.setenv("APP_FRONTEND_DIST", str(dist))
    return TestClient(main.create_app())


def test_the_page_its_assets_and_its_files_are_served(site):
    assert "<title>app</title>" in site.get("/").text
    asset = site.get("/assets/index-abc123.js")
    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert site.get("/robots.txt").text == "User-agent: *"


def test_any_other_path_gets_the_page_so_a_refresh_works(site):
    r = site.get("/notes/42/edit")
    assert r.status_code == 200 and "<title>app</title>" in r.text


def test_a_path_cannot_walk_out_of_dist(site):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        assert "outside dist" not in site.get(path).text, path


def test_an_unknown_api_path_is_a_json_404_not_the_page(site):
    for path in ("/api/nope", "/health/nope"):
        r = site.get(path)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), path


def test_head_is_answered_for_probes(site):
    assert site.head("/").status_code == 200


def test_the_page_is_never_cached_wherever_it_is_served_from(site):
    for path in ("/", "/index.html", "/notes/42/edit"):
        assert site.get(path).headers["cache-control"] == "no-cache", path


def test_a_hostile_path_gets_the_page_not_an_error(site):
    for path in ("/%00", "/" + "a" * 5000):
        r = site.get(path)
        assert r.status_code == 200 and "<title>app</title>" in r.text, path[:20]
