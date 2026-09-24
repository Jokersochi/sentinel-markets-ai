"""System health endpoints."""

from collections.abc import Callable
from typing import Protocol, cast

from fastapi import APIRouter, Request
from sqlalchemy import text

from app.core.config import Settings
from app.db.session import async_session
from app.schemas.health import HealthDetailResponse, HealthResponse

router = APIRouter(tags=["system"])


class RedisHealthClient(Protocol):
    """Small cross-version contract for the async Redis health probe."""

    async def ping(self) -> object: ...

    async def aclose(self) -> None: ...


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


@router.get("/health/db", response_model=HealthDetailResponse)
async def health_db() -> HealthDetailResponse:
    """Check database connectivity."""
    try:
        async with async_session() as session:
            await session.execute(text("SELECT 1"))
        return HealthDetailResponse(status="ok", detail="database connection successful")
    except Exception as exc:
        return HealthDetailResponse(status="error", detail=str(exc))


@router.get("/health/redis", response_model=HealthDetailResponse)
async def health_redis(request: Request) -> HealthDetailResponse:
    """Check Redis connectivity."""
    import redis.asyncio as aioredis

    from app.core.config import get_settings

    settings = get_settings()
    try:
        create_client = cast(Callable[..., RedisHealthClient], aioredis.from_url)
        client = create_client(url=settings.redis_url)
        await client.ping()
        await client.aclose()
        return HealthDetailResponse(status="ok", detail="redis connection successful")
    except Exception as exc:
        return HealthDetailResponse(status="error", detail=str(exc))
