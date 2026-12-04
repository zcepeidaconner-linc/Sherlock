"""GET /api/me: who the API takes the caller to be.

The front end asks this after every sign-in (web/src/auth/useSession.ts). The
login answers before the route does: 401 LOGIN_REQUIRED, 403
ACCOUNT_NOT_ALLOWED or 403 MFA_REQUIRED tell the page what to show, and a 200
means the session may see the app.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ..core.login import who

router = APIRouter(prefix="/api", tags=["account"])


class Me(BaseModel):
    email: str | None


@router.get("/me")
def me(request: Request) -> Me:
    return Me(email=who(request))
