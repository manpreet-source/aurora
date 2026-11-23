"""Error model. Every non-2xx JSON response is {"error": {code, message, details, request_id}}."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("aurora.errors")


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str | None = None, *, details: dict[str, Any] | None = None,
                 code: str | None = None, headers: dict[str, str] | None = None) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code.replace("_", " ")
        self.details = details
        if code:
            self.code = code
        self.headers = headers


class BadRequest(AppError):
    status_code, code = 400, "bad_request"


class Unauthorized(AppError):
    status_code, code = 401, "unauthorized"


class Forbidden(AppError):
    status_code, code = 403, "forbidden"


class NotFound(AppError):
    status_code, code = 404, "not_found"


class Conflict(AppError):
    status_code, code = 409, "conflict"


class PayloadTooLarge(AppError):
    status_code, code = 413, "payload_too_large"


class UnsupportedMedia(AppError):
    status_code, code = 415, "unsupported_media_type"


class ValidationFailed(AppError):
    status_code, code = 422, "validation_error"


class RateLimited(AppError):
    status_code, code = 429, "rate_limited"


class PolicyDenied(AppError):
    status_code, code = 403, "policy_denied"


class ApprovalRequired(AppError):
    """Action is allowed only after a human approval; details carry approval_id."""

    status_code, code = 409, "approval_required"


class BudgetExceeded(AppError):
    status_code, code = 429, "budget_exceeded"


class SystemStopped(AppError):
    """Global STOP is active."""

    status_code, code = 423, "system_stopped"


class InjectionBlocked(AppError):
    status_code, code = 422, "injection_blocked"


class Unavailable(AppError):
    status_code, code = 503, "unavailable"


class UpstreamError(AppError):
    status_code, code = 502, "upstream_error"


class IdempotencyConflict(AppError):
    status_code, code = 409, "idempotency_key_reuse"


def request_id_of(request: Request) -> str | None:
    return getattr(request.state, "request_id", None) or request.headers.get("x-request-id")


def error_payload(code: str, message: str, request_id: str | None, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details, "request_id": request_id}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            log.error("app_error code=%s msg=%s", exc.code, exc.message)
        return JSONResponse(error_payload(exc.code, exc.message, request_id_of(request), exc.details),
                            status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errs = [{"loc": [str(x) for x in e.get("loc", ())], "msg": e.get("msg"), "type": e.get("type")}
                for e in exc.errors()]
        return JSONResponse(error_payload("validation_error", "Request validation failed",
                                          request_id_of(request), {"errors": errs}), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                 405: "method_not_allowed", 409: "conflict", 413: "payload_too_large", 429: "rate_limited"}
        return JSONResponse(error_payload(codes.get(exc.status_code, "http_error"), str(exc.detail),
                                          request_id_of(request)),
                            status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_exception path=%s", request.url.path)
        return JSONResponse(error_payload("internal_error", "Internal server error", request_id_of(request)),
                            status_code=500)
