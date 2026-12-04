"""The only way the server calls another site (spec section 3).

https only, to a host on APP_OUTBOUND_HOSTS exactly (no subdomains, no other
port), with no user name or password in the URL, and redirects followed only
while they stay on that list: every request a redirect makes goes through the
same check. The list is empty by default, so a new project calls nothing until
someone adds a host on purpose.

    with outbound.client() as http:
        r = http.get("https://api.example.org/v1/things")
"""

from __future__ import annotations

from collections.abc import Iterable

import httpx2

from .config import get_settings

TIMEOUT_S = 10.0
MAX_REDIRECTS = 5


class OutboundRefused(Exception):
    """A request to a URL the server may not call."""


def is_allowed(url: httpx2.URL | str, hosts: Iterable[str]) -> bool:
    url = httpx2.URL(str(url))
    return (url.scheme == "https"
            and not url.userinfo
            and url.port in (None, 443)
            and (url.host or "").lower() in {h.lower() for h in hosts})


class _Guard(httpx2.BaseTransport):
    def __init__(self, inner: httpx2.BaseTransport, hosts: frozenset[str]) -> None:
        self._inner, self._hosts = inner, hosts

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if not is_allowed(request.url, self._hosts):
            raise OutboundRefused(f"{request.url.scheme}://{request.url.host} is not on "
                                  "APP_OUTBOUND_HOSTS")
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


def client(hosts: Iterable[str] | None = None,
           transport: httpx2.BaseTransport | None = None) -> httpx2.Client:
    """An HTTP client held to the allowlist (APP_OUTBOUND_HOSTS unless given)."""
    allowed = frozenset(h.lower() for h in (get_settings().allowed_outbound_hosts
                                            if hosts is None else hosts))
    return httpx2.Client(transport=_Guard(transport or httpx2.HTTPTransport(), allowed),
                         follow_redirects=True, max_redirects=MAX_REDIRECTS, timeout=TIMEOUT_S)
