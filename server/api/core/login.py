"""The app's own login, checked on every /api request (spec section 3).

The browser signs in against Supabase Auth and sends the access token it gets
back on every call: `Authorization: Bearer <token>`. A sign-in screen on its own
blocks nothing, so the API is where access is actually refused. A request to a
guarded path needs a token that

    was signed by THIS Supabase project    the signature is checked against the
                                           project's public keys (its JWKS), so
                                           no secret lives on this server
    is for a signed-in user                audience "authenticated", this
                                           project as issuer, not expired, a
                                           user id, not anonymous
    belongs to a member                    the email's domain is one of
                                           app.allowed_email_domains, and the
                                           session passed MFA (aal2) when
                                           app.membership requires it

and is refused otherwise with a code the browser acts on:

    401 LOGIN_REQUIRED       no token, or one that is invalid or expired
    403 ACCOUNT_NOT_ALLOWED  an email outside the allowed domains, or an
                             anonymous session
    403 MFA_REQUIRED         a member who has not passed MFA this session

A 503 means the login could not check (the keys or the rules out of reach, or
no Supabase project configured). That says nothing about the session, so it
carries no code, and the browser keeps everyone signed in.

Only asymmetric keys (ES256, RS256) are accepted; a token signed with a shared
secret is refused. Supabase projects sign asymmetrically, and the key cache
fetches the keys again when it meets an unknown key id, which is how a rotation
is picked up.

What stays open: /health, and the built front end itself, since the sign-in
screen has to load before anyone can sign in. The guarded prefixes are given by
api/main.py from its own list, so a router added there cannot be left outside
the login by forgetting to add it here. Required but not configured fails
CLOSED: every guarded route answers 503 rather than running open.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import anyio
import jwt
from jwt import PyJWKClient
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from .membership import MembershipRules
from .observability import set_user
from .paths import route_path

log = logging.getLogger("server.login")

LOGIN_REQUIRED = "LOGIN_REQUIRED"
ACCOUNT_NOT_ALLOWED = "ACCOUNT_NOT_ALLOWED"
MFA_REQUIRED = "MFA_REQUIRED"
_ALGORITHMS = ["ES256", "RS256"]
# Seconds of clock difference allowed between this server and Supabase Auth,
# which issues a token at its own "now" for the browser to use at once.
LEEWAY_S = 30


class LoginRefused(Exception):
    """A request the login turns away. A 401 is LOGIN_REQUIRED unless it says
    otherwise; a 503 carries no code (see the module's docstring)."""

    def __init__(self, detail: str, status: int = 401, code: str | None = None) -> None:
        super().__init__(detail)
        self.detail, self.status = detail, status
        self.code = code or (LOGIN_REQUIRED if status == 401 else None)


def _bearer(scope: dict) -> str | None:
    for key, value in scope.get("headers") or ():
        if key == b"authorization":
            text = value.decode("latin-1").strip()
            if text[:7].lower() == "bearer " and text[7:].strip():
                return text[7:].strip()
            return None
    return None


def email_domain(email: str) -> str:
    """The part after the last @, in lower case: app.email_domain() in Python."""
    return email.rsplit("@", 1)[1].strip().lower() if "@" in email else ""


class SupabaseLoginMiddleware:
    """Pure ASGI, like the Access middleware: streaming passes through."""

    def __init__(self, app: Any, *, supabase_url: str | None,
                 rules: Callable[[], MembershipRules], guarded: frozenset[str],
                 jwks: Any = None) -> None:
        self.app = app
        self.url = (supabase_url or "").strip().rstrip("/")
        self.issuer = f"{self.url}/auth/v1" if self.url else ""
        self.rules = rules
        self.guarded = guarded
        # The project's public signing keys, fetched once and cached. Injectable
        # so the tests need no network.
        self.jwks = jwks or (PyJWKClient(f"{self.issuer}/.well-known/jwks.json",
                                         cache_keys=True, lifespan=600) if self.url else None)

    # -- verification -------------------------------------------------------
    def _verify(self, token: str) -> dict:
        try:
            alg = jwt.get_unverified_header(token).get("alg")
        except jwt.PyJWTError as exc:
            raise LoginRefused("that is not a sign-in token") from exc
        if alg not in _ALGORITHMS:
            raise LoginRefused("that sign-in token is not signed by this project's keys")
        try:
            key = self.jwks.get_signing_key_from_jwt(token).key
            return jwt.decode(token, key, algorithms=_ALGORITHMS, audience="authenticated",
                              issuer=self.issuer, leeway=LEEWAY_S,
                              options={"require": ["exp", "sub"]})
        except jwt.ExpiredSignatureError as exc:
            raise LoginRefused("your session has expired - sign in again") from exc
        except jwt.PyJWKClientConnectionError as exc:
            raise LoginRefused("could not reach Supabase to check the sign-in", status=503) from exc
        except jwt.PyJWTError as exc:
            raise LoginRefused(f"sign-in token refused: {type(exc).__name__}") from exc

    def _authorize(self, claims: dict) -> str:
        email = str(claims.get("email") or "").strip().lower()
        if claims.get("is_anonymous"):
            raise LoginRefused("an anonymous session cannot use this app; sign in with your account",
                               status=403, code=ACCOUNT_NOT_ALLOWED)
        if not claims.get("sub") or "@" not in email:
            raise LoginRefused("sign in with your account")
        rules = self.rules()
        if email_domain(email) not in rules.domains:
            raise LoginRefused(f"{email} is not an account that may use this app",
                               status=403, code=ACCOUNT_NOT_ALLOWED)
        if rules.mfa_required and claims.get("aal") != "aal2":
            raise LoginRefused("enter the code from your authenticator app to continue",
                               status=403, code=MFA_REQUIRED)
        return email

    # -- ASGI ---------------------------------------------------------------
    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        head = route_path(scope).lstrip("/").split("/", 1)[0]
        # OPTIONS is the browser's CORS preflight: it carries no token by design
        # and changes nothing, and the CORS layer answers it.
        if head not in self.guarded or scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if not self.url:
            await self._refuse(scope, receive, send, LoginRefused(
                "login is required but the server does not know its Supabase project "
                "(APP_SUPABASE_URL or VITE_SUPABASE_URL is not set)", status=503))
            return
        token = _bearer(scope)
        if not token:
            await self._refuse(scope, receive, send, LoginRefused("sign in to use this app"))
            return
        try:
            claims = await anyio.to_thread.run_sync(self._verify, token)
            email = await anyio.to_thread.run_sync(self._authorize, claims)
        except LoginRefused as exc:
            if exc.status != 401:
                log.warning("login refused (%s): %s", exc.code, exc.detail)
            await self._refuse(scope, receive, send, exc)
            return
        except Exception:  # noqa: BLE001 - the rules' query, the network
            log.error("login verification failed", exc_info=True)
            await self._refuse(scope, receive, send, LoginRefused(
                "could not verify the sign-in right now", status=503))
            return
        state = scope.setdefault("state", {})
        state["user_email"] = email
        state["user_claims"] = claims
        set_user(email)
        await self.app(scope, receive, send)

    @staticmethod
    async def _refuse(scope: dict, receive: Any, send: Any, exc: LoginRefused) -> None:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
        body = {"detail": exc.detail, **({"code": exc.code} if exc.code else {})}
        response = JSONResponse(body, status_code=exc.status, headers=headers)
        await response(scope, receive, send)


def who(request: Request) -> str | None:
    """The signed-in email: the app's own login first, else Cloudflare Access's.
    Nothing the browser sends names the user."""
    return (getattr(request.state, "user_email", None)
            or getattr(request.state, "access_email", None))


def claims_of(request: Request) -> dict:
    """The verified claims of the signed-in user, for db.as_user(). A route under
    the login always has them; anywhere else this refuses."""
    claims = getattr(request.state, "user_claims", None)
    if not claims:
        raise HTTPException(status_code=401, detail="sign in to use this app")
    return claims
