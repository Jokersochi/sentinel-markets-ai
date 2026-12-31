"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.metrics import router as metrics_router
from app.api.v1.router import api_router
from app.core.analytics import Analytics
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging

setup_logging()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""

    resolved_settings = settings or get_settings()
    analytics = Analytics.from_settings(resolved_settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        analytics.capture("api started")
        try:
            yield
        finally:
            analytics.capture("api stopped")
            await asyncio.to_thread(analytics.shutdown)

    app = FastAPI(
        title=resolved_settings.name,
        version=resolved_settings.version,
        debug=resolved_settings.debug,
        description="Backend foundation for Sentinel Markets AI.",
        contact={
            "name": "Sentinel Markets",
            "url": "https://sentinelmarkets.ai",
        },
        license_info={
            "name": "MIT",
            "url": "https://opensource.org/licenses/MIT",
        },
        servers=[
            {"url": "https://sentinelmarkets.ai", "description": "Production"},
            {"url": "http://localhost:8000", "description": "Local development"},
        ],
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.analytics = analytics

    from app.core.middleware import (
        CorrelationIdMiddleware,
        RequestLoggingMiddleware,
        RequestSizeLimitMiddleware,
        SecurityHeadersMiddleware,
    )
    from app.core.rate_limit import RateLimitMiddleware

    # Starlette executes middleware in LIFO order (last added runs outermost).
    app.add_middleware(
        RateLimitMiddleware,
        limits={
            "/api/v1/auth/login": (10, 60),
            "/auth/login": (10, 60),
            "/api/v1/auth/me": (10, 60),
            "/auth/me": (10, 60),
        },
        trusted_proxy_cidrs=resolved_settings.trusted_proxy_cidrs,
    )
    app.add_middleware(RequestSizeLimitMiddleware, max_size=10_000_000)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(metrics_router)
    app.include_router(api_router, prefix="/api/v1")
    app.include_router(api_router)

    return app


app = create_app()
