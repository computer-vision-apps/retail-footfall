"""One error shape for every failure: {"error": {"code", "message", "correlationId"}}. Never a trace or an echo."""

import logging
from collections.abc import Callable
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from footfall.api.limits import RateLimitedError
from footfall.catalog import CatalogError
from footfall.service.cameras import CamerasDisabledError
from footfall.service.sessions import ModelUnavailableError
from footfall.service.uploads import UploadLimitError
from footfall.store.db import StoreError
from footfall.store.repo import ConflictError, LimitError, NotFoundError
from footfall.vision.decode import DecodeError

log = logging.getLogger("footfall.api")
_MAX_MESSAGE = 200
_MAX_VALIDATION_ISSUES = 5
_HTTP_CODES: dict[int, str] = {HTTPStatus.NOT_FOUND: "not_found", HTTPStatus.METHOD_NOT_ALLOWED: "method_not_allowed"}

# exception -> (status, stable code, whether its own message is safe to show: it was written by this app)
_MAPPED: tuple[tuple[type[Exception], int, str, bool], ...] = (
    (NotFoundError, HTTPStatus.NOT_FOUND, "not_found", True),
    (ModelUnavailableError, HTTPStatus.CONFLICT, "model_unavailable", True),
    (ConflictError, HTTPStatus.CONFLICT, "conflict", True),
    (LimitError, HTTPStatus.TOO_MANY_REQUESTS, "limit_reached", True),
    (CatalogError, HTTPStatus.UNPROCESSABLE_ENTITY, "unknown_sample", True),
    (DecodeError, HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_media", False),
    (UploadLimitError, HTTPStatus.CONFLICT, "upload_limit", True),
    (CamerasDisabledError, HTTPStatus.FORBIDDEN, "cameras_disabled", True),
    (StoreError, HTTPStatus.SERVICE_UNAVAILABLE, "storage_unavailable", False),
)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def correlation_id(request: Request) -> str:
    return str(request.scope.get("state", {}).get("correlation_id", ""))


_RETRY_SECONDS = 30  # a run takes about this long to free a slot


def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "correlationId": correlation_id(request)}}
    headers = {"Retry-After": str(_RETRY_SECONDS)} if status == HTTPStatus.TOO_MANY_REQUESTS else None
    return JSONResponse(body, status_code=status, headers=headers)


def _validation_message(error: RequestValidationError) -> str:
    parts = []
    for item in error.errors()[:_MAX_VALIDATION_ISSUES]:
        where = ".".join(str(p) for p in item.get("loc", ()) if p != "body")
        message = str(item.get("msg", "invalid")).removeprefix("Value error, ")
        parts.append(f"{where}: {message}" if where else message)  # the submitted value is never included
    return "; ".join(parts)


def register_handlers(app: FastAPI) -> None:
    def api(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, ApiError)
        return error_response(request, error.status, error.code, error.message)

    def validation(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, RequestValidationError)
        message = _validation_message(error)
        return error_response(request, HTTPStatus.UNPROCESSABLE_ENTITY, "validation_failed", message)

    def http(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, StarletteHTTPException)
        code = _HTTP_CODES.get(error.status_code, "http_error")
        message = "no such resource" if error.status_code == HTTPStatus.NOT_FOUND else "not allowed"
        return error_response(request, error.status_code, code, message)

    def limited(request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, RateLimitedError)
        response = error_response(request, HTTPStatus.TOO_MANY_REQUESTS, "rate_limited", str(error))
        response.headers["Retry-After"] = str(error.retry_after)
        return response

    app.add_exception_handler(ApiError, api)
    app.add_exception_handler(RateLimitedError, limited)
    app.add_exception_handler(RequestValidationError, validation)
    app.add_exception_handler(StarletteHTTPException, http)
    for exception_type, status, code, expose in _MAPPED:
        app.add_exception_handler(exception_type, _mapped(status, code, expose=expose))
    # Anything else is caught by the guard middleware, which adds the security headers to the 500 as well.


def _mapped(status: int, code: str, *, expose: bool) -> Callable[[Request, Exception], JSONResponse]:
    def handler(request: Request, error: Exception) -> JSONResponse:
        if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            log.error("storage failure: %s", type(error).__name__)
        message = str(error)[:_MAX_MESSAGE] if expose else code.replace("_", " ")
        return error_response(request, status, code, message)

    return handler
