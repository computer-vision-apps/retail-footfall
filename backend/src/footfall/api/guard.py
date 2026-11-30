"""Loopback request guard (pure ASGI, so streaming responses are untouched).

Because the app binds to loopback and has no login, the protection against a hostile web page in the user's
browser is: an allowlisted Host header (DNS rebinding), Origin and Fetch-Metadata checks (CSRF), JSON-only
writes, a hard body bound, and security headers on every response. The one exception to JSON-only writes is the
upload path, which takes a video body (video/mp4 or video/webm) under its own, larger bound.
"""

import logging
import re
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from dataclasses import dataclass
from typing import Any, NamedTuple

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

log = logging.getLogger("footfall.guard")

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_SAME_SITE = frozenset({"same-origin", "none"})
MAX_BODY_BYTES = 65_536
_VIDEO_TYPES = ("video/mp4", "video/webm")
_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
_SECURITY_HEADERS = {
    "content-security-policy": _CSP,
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
}


class Problem(NamedTuple):
    status: int
    code: str
    message: str


_TOO_LARGE = Problem(413, "payload_too_large", "request body is too large")
_INTERNAL = Problem(500, "internal_error", "something went wrong; quote the correlation ID")


class _TooLargeError(Exception):
    """Raised from the wrapped receive when a streamed body passes the bound."""


def _content_length(headers: Headers) -> int | None:
    raw = headers.get("content-length")
    if raw is None:
        return 0
    return int(raw) if raw.isascii() and raw.isdigit() else None


async def _reject(problem: Problem, cid: str, *, scope: Scope, receive: Receive, send: Send) -> None:
    body = {"error": {"code": problem.code, "message": problem.message, "correlationId": cid}}
    await JSONResponse(body, status_code=problem.status)(scope, receive, send)


class _Responder:
    """Adds the security headers and correlation ID to whichever response is sent, and remembers if it started."""

    def __init__(self, send: Send, cid: str, *, no_store: bool, extra: dict[str, str]) -> None:
        self._send = send
        self._extra = {**_SECURITY_HEADERS, **extra, "x-correlation-id": cid}
        if no_store:
            self._extra["cache-control"] = "no-store"
        self.started = False

    async def send(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.started = True
            out = list(message.get("headers", []))
            present = {name.decode().lower() for name, _ in out}
            out += [(k.encode(), v.encode()) for k, v in self._extra.items() if k not in present]
            message = {**message, "headers": out}
        await self._send(message)


def _bounded(receive: Receive, limit: int) -> Receive:
    received = 0

    async def limited() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _TooLargeError
        return message

    return limited


@dataclass(frozen=True, slots=True)
class Uploads:
    """The one path that takes a video body instead of JSON, and its own size bound."""

    paths: frozenset[str] = frozenset()
    max_bytes: int = 0
    https_only: bool = False  # served behind HTTPS (public demo): browsers must never come back over plain HTTP


class GuardMiddleware:
    def __init__(
        self,
        app: App,
        *,
        allowed_hosts: frozenset[str],
        allowed_origins: frozenset[str],
        max_body: int = MAX_BODY_BYTES,
        uploads: Uploads = Uploads(),  # ruff: ignore[function-call-in-default-argument] - an immutable default
    ) -> None:
        self._app, self._hosts, self._origins, self._max = app, allowed_hosts, allowed_origins, max_body
        self._uploads, self._max_upload = uploads.paths, uploads.max_bytes
        self._headers = {"strict-transport-security": "max-age=31536000"} if uploads.https_only else {}

    def _limit(self, scope: Scope) -> int:
        is_upload = scope["method"] == "POST" and scope["path"] in self._uploads
        return self._max_upload if is_upload else self._max

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        raw = headers.get("x-correlation-id", "")
        cid = raw if _SAFE_ID.match(raw) else uuid.uuid4().hex
        scope.setdefault("state", {})["correlation_id"] = cid
        responder = _Responder(send, cid, no_store=scope["path"].startswith(("/api", "/health")), extra=self._headers)
        problem = self._check(scope, headers)
        if problem is not None:
            await _reject(problem, cid, scope=scope, receive=receive, send=responder.send)
            return
        try:
            await self._app(scope, _bounded(receive, self._limit(scope)), responder.send)
        except _TooLargeError:
            if not responder.started:
                await _reject(_TOO_LARGE, cid, scope=scope, receive=receive, send=responder.send)
        except Exception:
            # Handled here, inside the guard, so the 500 also carries the security headers and correlation ID
            # (Starlette's outermost error layer would send it without them). Only the exception type is logged.
            log.exception("unhandled error", extra={"correlationId": cid, "path": scope["path"]})
            if responder.started:
                raise
            await _reject(_INTERNAL, cid, scope=scope, receive=receive, send=responder.send)

    def _check(self, scope: Scope, headers: Headers) -> Problem | None:
        for check in (self._check_host, self._check_origin, self._check_body):
            problem = check(scope, headers)
            if problem is not None:
                return problem
        return None

    def _check_host(self, _scope: Scope, headers: Headers) -> Problem | None:
        if headers.get("host", "").lower() in self._hosts:
            return None
        return Problem(403, "host_not_allowed", "this host name is not allowed")

    def _check_origin(self, scope: Scope, headers: Headers) -> Problem | None:
        site, origin = headers.get("sec-fetch-site"), headers.get("origin")
        foreign_origin = origin is not None and origin not in self._origins
        if scope["method"] in _UNSAFE:
            if foreign_origin:
                return Problem(403, "origin_not_allowed", "cross-origin requests are not allowed")
            if origin is None and site is not None and site not in _SAME_SITE:
                return Problem(403, "origin_not_allowed", "cross-site requests are not allowed")
        elif scope["path"].startswith("/api") and (site == "cross-site" or foreign_origin):
            return Problem(403, "cross_site_blocked", "cross-site reads are not allowed")
        return None

    def _check_body(self, scope: Scope, headers: Headers) -> Problem | None:
        length = _content_length(headers)
        if length is None:
            return Problem(400, "invalid_content_length", "Content-Length must be a number")
        has_body = length > 0 or "transfer-encoding" in headers
        content_type = headers.get("content-type", "").lower()
        upload = scope["method"] == "POST" and scope["path"] in self._uploads
        expected = _VIDEO_TYPES if upload else ("application/json",)
        if scope["method"] in _UNSAFE and has_body and not content_type.startswith(expected):
            return Problem(415, "unsupported_media_type", "send a video" if upload else "send application/json")
        return _TOO_LARGE if length > self._limit(scope) else None
