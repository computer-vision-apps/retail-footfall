"""Who is asking, as an owner id the rest of the API scopes everything by.

A local install has one operator, so every request belongs to ``LOCAL_OWNER`` and no cookie is used. A public demo
has no accounts: the first API request from a browser gets a random 256-bit token in an HttpOnly cookie, and the
owner id is a hash of that token. The token is the only thing that proves a visitor owns their uploads, sources and
runs. Clearing cookies abandons them (they are deleted within the demo's time limit anyway).

Pure ASGI, like the guard, so streaming responses are untouched. It sits inside the guard: host, origin and
fetch-metadata checks have already run when a cookie is minted.
"""

import hashlib
import re
import secrets
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from starlette.responses import JSONResponse

from footfall.store.repo import LOCAL_OWNER

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]

COOKIE_NAME = "footfall_visitor"
SECURE_COOKIE_NAME = "__Host-footfall_visitor"  # the prefix makes browsers refuse a copy set by a sibling site
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")  # secrets.token_urlsafe(32)
_TOKEN_BYTES = 32


def owner_of_token(token: str) -> str:
    """The stored owner id: a hash, so a copy of the database holds nothing a browser could send back."""
    return "v" + hashlib.sha256(token.encode("ascii")).hexdigest()[:32]


def _cookie_values(scope: Scope, name: str) -> list[str]:
    found: list[str] = []
    for key, value in scope["headers"]:
        if key == b"cookie":
            for part in value.decode("latin-1").split(";"):
                cookie_name, _, cookie_value = part.strip().partition("=")
                if cookie_name == name:
                    found.append(cookie_value)
    return found


class VisitorMiddleware:
    def __init__(self, app: App, *, per_browser: bool, secure: bool, max_age_seconds: int) -> None:
        self._app = app
        self._per_browser = per_browser
        self._secure = secure
        self._name = SECURE_COOKIE_NAME if secure else COOKIE_NAME
        self._max_age = max_age_seconds

    def _set_cookie(self, token: str) -> bytes:
        attributes = f"{self._name}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={self._max_age}"
        return (attributes + ("; Secure" if self._secure else "")).encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api"):
            await self._app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        if not self._per_browser:
            state["owner"] = LOCAL_OWNER
            await self._app(scope, receive, send)
            return
        values = _cookie_values(scope, self._name)
        if len(values) > 1:  # two cookies of this name: which one a server sees differs between browsers
            body = {"error": {"code": "invalid_visitor", "message": "send one visitor cookie, not several",
                              "correlationId": str(state.get("correlation_id", ""))}}  # fmt: skip
            await JSONResponse(body, status_code=400)(scope, receive, send)
            return
        token = values[0] if values and _TOKEN.match(values[0]) else None
        minted = token is None
        if token is None:
            token = secrets.token_urlsafe(_TOKEN_BYTES)
        state["owner"] = owner_of_token(token)

        async def send_with_cookie(message: Message) -> None:
            if minted and message["type"] == "http.response.start":
                headers = [*message.get("headers", []), (b"set-cookie", self._set_cookie(token))]
                message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, send_with_cookie)
