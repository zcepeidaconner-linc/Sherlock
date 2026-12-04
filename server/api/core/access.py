"""Cloudflare Access, checked again at the origin (spec section 3).

In front of the app, Cloudflare's WAF admits only the office networks and an
Access application admits only the allowed email domain. But the container
answers whatever reaches it, and the hosting platform's own edge is another way
in. So the origin verifies what Access attests: every request Cloudflare
forwards carries a JWT for this application (the Cf-Access-Jwt-Assertion
header, also the CF_Authorization cookie), signed by the team's keys and naming
the application's audience. No valid token, no answer. /health and /health/db
are exempt: the platform calls them from inside, where there is no Cloudflare.

Off unless APP_CF_ACCESS_TEAM_DOMAIN and APP_CF_ACCESS_AUD are both set; in
production the app refuses to start without them (api/main.py).
"""

from __future__ import annotations

import logging
from typing import Any

import anyio
import jwt
from jwt import PyJWKClient
from starlette.responses import JSONResponse

from .login import LEEWAY_S
from .observability import set_user
from .paths import route_path

log = logging.getLogger("server.access")

HEADER = b"cf-access-jwt-assertion"
COOKIE = "CF_Authorization"
EXEMPT_PATHS = frozenset({"/health", "/health/db"})


def _header(scope: dict, name: bytes) -> str | None:
    for key, value in scope.get("headers") or ():
        if key == name:
            return value.decode("latin-1")
    return None


def _cookie(scope: dict, name: str) -> str | None:
    raw = _header(scope, b"cookie")
    if not raw:
        return None
    for part in raw.split(";"):
        key, _, value = part.strip().partition("=")
        if key == name and value:
            return value
    return None


class CloudflareAccessMiddleware:
    """Pure ASGI: no request-body buffering, streaming responses untouched."""

    def __init__(self, app: Any, *, team_domain: str, aud: str, jwks: Any = None,
                 exempt: frozenset[str] = EXEMPT_PATHS) -> None:
        self.app = app
        self.issuer = f"https://{team_domain.strip().rstrip('/')}"
        self.aud = aud.strip()
        self.exempt = exempt
        # The team's public keys, fetched once and cached; a key id the cache
        # does not know triggers a refetch, which is how rotation is handled.
        self.jwks = jwks or PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs",
                                        cache_keys=True, lifespan=3600)

    def _verify(self, token: str) -> dict:
        key = self.jwks.get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256"], audience=self.aud, issuer=self.issuer,
                          leeway=LEEWAY_S)

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or route_path(scope) in self.exempt:
            await self.app(scope, receive, send)
            return
        token = _header(scope, HEADER) or _cookie(scope, COOKIE)
        if not token:
            await self._refuse(scope, receive, send, "no Cloudflare Access token on the request")
            return
        try:
            claims = await anyio.to_thread.run_sync(self._verify, token)
        except jwt.PyJWKClientConnectionError:
            log.error("could not fetch the Cloudflare Access keys", exc_info=True)
            await self._refuse(scope, receive, send,
                               "could not verify the Cloudflare Access token", 503)
            return
        except jwt.PyJWTError as exc:
            log.warning("access token refused: %s", type(exc).__name__)
            await self._refuse(scope, receive, send,
                               f"Cloudflare Access token refused: {type(exc).__name__}")
            return
        state = scope.setdefault("state", {})
        state["access_email"] = claims.get("email")
        set_user(claims.get("email"))
        await self.app(scope, receive, send)

    @staticmethod
    async def _refuse(scope: dict, receive: Any, send: Any, detail: str,
                      status: int = 401) -> None:
        await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)
