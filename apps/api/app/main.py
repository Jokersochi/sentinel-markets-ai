"""FastAPI application factory."""

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""

    resolved_settings = settings or get_settings()
    app = FastAPI(
        title=resolved_settings.name,
        version=resolved_settings.version,
        debug=resolved_settings.debug,
        description="Backend foundation for Sentinel Markets AI.",
    )
    app.state.settings = resolved_settings

    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")
    app.include_router(api_router)

    return app


app = create_app()
