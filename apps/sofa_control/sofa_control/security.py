"""Localhost hardening: Host check on every request, token + Origin on every POST.

Without it any web page open in the browser could POST to 127.0.0.1:8790 and start
a rebuild (plan section 1, "Bezpieczeństwo localhost").
"""

from __future__ import annotations

import hmac

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp

from .config import Settings

TOKEN_COOKIE = "sofa_token"
TOKEN_HEADER = "x-sofa-token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class LocalGuard(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, settings: Settings, token: str) -> None:
        super().__init__(app)
        self.settings = settings
        self.token = token

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        host = request.headers.get("host", "")
        if host not in self.settings.allowed_hosts:
            return PlainTextResponse("Zły nagłówek Host (ochrona przed DNS rebinding).", status_code=403)
        if request.method in UNSAFE_METHODS:
            refusal = self.refusal(request)
            if refusal:
                return PlainTextResponse(refusal, status_code=403)
        response = await call_next(request)
        if request.cookies.get(TOKEN_COOKIE) != self.token:
            response.set_cookie(
                TOKEN_COOKIE, self.token, httponly=False, samesite="strict", secure=False, path="/"
            )
        return response

    def refusal(self, request: Request) -> str | None:
        origin = request.headers.get("origin")
        if origin not in self.settings.allowed_origins:
            return "Odmowa: brak albo obcy nagłówek Origin."
        cookie = request.cookies.get(TOKEN_COOKIE, "")
        header = request.headers.get(TOKEN_HEADER, "")
        if not (hmac.compare_digest(cookie, self.token) and hmac.compare_digest(header, self.token)):
            return "Odmowa: brak tokenu panelu."
        return None
