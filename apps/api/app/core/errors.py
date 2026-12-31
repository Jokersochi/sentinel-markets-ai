"""Structured API error handling."""

from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.status import HTTP_405_METHOD_NOT_ALLOWED

from app.core.analytics import Analytics
from app.schemas.system import ErrorEnvelope, ErrorPayload

logger = structlog.get_logger(__name__)


def _request_route_template(request: Request) -> str:
    """Return the matched route template without exporting concrete path parameters."""

    route = request.scope.get("route")
    route_path = getattr(route, "path", None)
    return route_path if isinstance(route_path, str) else "unmatched"


def register_exception_handlers(app: FastAPI) -> None:
    """Register structured JSON error handlers."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        if exc.status_code == HTTP_405_METHOD_NOT_ALLOWED:
            return error_response(
                status_code=HTTPStatus.METHOD_NOT_ALLOWED,
                code="method_not_allowed",
                message=exc.detail if isinstance(exc.detail, str) else "Method Not Allowed",
            )
        message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return error_response(
            status_code=exc.status_code,
            code=http_error_code(exc.status_code),
            message=message,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return error_response(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed",
            detail=exc.errors(),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled_exception",
            request_method=request.method,
            request_path=_request_route_template(request),
        )
        analytics = getattr(request.app.state, "analytics", None)
        if isinstance(analytics, Analytics):
            analytics.capture_exception(
                exc,
                properties={
                    "request_method": request.method,
                    "request_path": _request_route_template(request),
                },
            )
        return error_response(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            code="internal_server_error",
            message="Internal Server Error",
        )


def http_error_code(status_code: int) -> str:
    """Map HTTP status codes to stable API error codes."""

    if status_code == HTTPStatus.NOT_FOUND:
        return "not_found"
    if status_code == HTTPStatus.METHOD_NOT_ALLOWED:
        return "method_not_allowed"
    return "http_error"


def error_response(
    *,
    status_code: int | HTTPStatus,
    code: str,
    message: str,
    detail: Any | None = None,
) -> JSONResponse:
    """Build a structured JSON error response."""

    body = ErrorEnvelope(error=ErrorPayload(code=code, message=message, detail=detail))
    return JSONResponse(
        status_code=int(status_code),
        content=jsonable_encoder(body.model_dump()),
    )
