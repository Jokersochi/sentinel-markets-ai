"""FastAPI application factory."""

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from sentinel_markets_ai.config import Settings, get_settings
from sentinel_markets_ai.schemas import ErrorEnvelope, ErrorPayload, HealthResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""

    resolved_settings = settings or get_settings()
    app = FastAPI(
        title=resolved_settings.name,
        version=resolved_settings.version,
        debug=resolved_settings.debug,
        description="Backend foundation for Sentinel Markets AI.",
        responses={
            404: {"model": ErrorEnvelope, "description": "Not found"},
            422: {"model": ErrorEnvelope, "description": "Validation error"},
            500: {"model": ErrorEnvelope, "description": "Internal server error"},
        },
    )
    app.state.settings = resolved_settings

    register_exception_handlers(app)

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(
            service=resolved_settings.name,
            environment=resolved_settings.environment,
            version=resolved_settings.version,
        )

    return app


def register_exception_handlers(app: FastAPI) -> None:
    """Register structured JSON error handlers."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return _error_response(
            status_code=exc.status_code,
            code=_http_error_code(exc.status_code),
            message=message,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return _error_response(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed",
            detail=exc.errors(),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            code="internal_server_error",
            message="Internal Server Error",
        )


def _http_error_code(status_code: int) -> str:
    if status_code == HTTPStatus.NOT_FOUND:
        return "not_found"
    if status_code == HTTPStatus.METHOD_NOT_ALLOWED:
        return "method_not_allowed"
    return "http_error"


def _error_response(
    *,
    status_code: int | HTTPStatus,
    code: str,
    message: str,
    detail: Any | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(error=ErrorPayload(code=code, message=message, detail=detail))
    return JSONResponse(
        status_code=int(status_code),
        content=jsonable_encoder(body.model_dump()),
    )


app = create_app()
