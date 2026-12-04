"""The server calls only https hosts on the list, redirects included."""

from __future__ import annotations

import httpx2
import pytest

from server.api.core.outbound import OutboundRefused, client, is_allowed

HOSTS = {"api.example.org"}


def test_only_https_to_a_listed_host_exactly():
    assert is_allowed("https://api.example.org/v1", HOSTS)
    assert is_allowed("https://API.example.org/v1", HOSTS)
    for url in ("http://api.example.org/v1", "https://evil.api.example.org/",
                "https://api.example.org.evil.com/", "https://api.example.org:8443/",
                "https://user:pw@api.example.org/", "https://169.254.169.254/latest"):
        assert not is_allowed(url, HOSTS), url


def test_an_empty_list_allows_nothing():
    assert not is_allowed("https://api.example.org/", set())


def test_a_listed_host_is_called():
    seen = []
    mock = httpx2.MockTransport(lambda request: seen.append(str(request.url)) or httpx2.Response(200, text="ok"))
    with client(HOSTS, transport=mock) as http:
        assert http.get("https://api.example.org/v1").text == "ok"
    assert seen == ["https://api.example.org/v1"]


def test_a_redirect_off_the_list_is_refused_before_it_is_followed():
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx2.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    with client(HOSTS, transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(OutboundRefused):
            http.get("https://api.example.org/v1")
    assert seen == ["api.example.org"]


def test_by_default_the_list_comes_from_the_settings(fresh_settings):
    fresh_settings.setenv("APP_OUTBOUND_HOSTS", "")
    with client(transport=httpx2.MockTransport(lambda r: httpx2.Response(200))) as http:
        with pytest.raises(OutboundRefused):
            http.get("https://api.example.org/")
