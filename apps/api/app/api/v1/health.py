"""System health endpoints."""

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.schemas.system import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """Return service health metadata."""

    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        settings = Settings()

    return HealthResponse(
        service=settings.name,
        environment=settings.environment,
        version=settings.version,
    )
