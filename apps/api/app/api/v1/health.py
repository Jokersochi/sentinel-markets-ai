"""System health endpoints."""

import redis.asyncio as aioredis
import structlog
from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from app.core.config import Settings
from app.db.session import async_session
from app.schemas.health import HealthDetailResponse, HealthReadinessResponse, HealthResponse

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["system"])


@router.get("/health/ready", response_model=HealthReadinessResponse)
async def health_ready(request: Request, response: Response) -> HealthReadinessResponse:
    """Fail closed when persistence, coordination or the production worker is unavailable."""
    settings = request.app.state.settings
    database_status = "ready"
    redis_status = "ready"
    worker_status = "offline"
    try:
        async with async_session() as session:
            await session.execute(text("SELECT 1"))
    except Exception:
        database_status = "unavailable"

    client: aioredis.Redis | None = None
    try:
        client = aioredis.Redis.from_url(
            settings.redis_url, socket_connect_timeout=1, socket_timeout=1
        )
        await client.ping()
        worker_status = (
            "ready" if await client.exists("sentinel:paper-worker:heartbeat") else "offline"
        )
    except Exception:
        redis_status = "unavailable"
    finally:
        if client is not None:
            await client.aclose()

    worker_required = settings.environment in {"staging", "production"}
    ready = (
        database_status == "ready"
        and redis_status == "ready"
        and (not worker_required or worker_status == "ready")
    )
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthReadinessResponse(
        status="ready" if ready else "not_ready",
        database=database_status,
        redis=redis_status,
        worker=worker_status,
    )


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
async def health_db(response: Response) -> HealthDetailResponse:
    """Check database connectivity."""
    try:
        async with async_session() as session:
            await session.execute(text("SELECT 1"))
        return HealthDetailResponse(status="ok", detail="database connection successful")
    except Exception:
        logger.exception("health_db_check_failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthDetailResponse(status="error", detail="database unavailable")


@router.get("/health/redis", response_model=HealthDetailResponse)
async def health_redis(request: Request, response: Response) -> HealthDetailResponse:
    """Check Redis connectivity."""
    settings = request.app.state.settings
    client: aioredis.Redis | None = None
    try:
        client = aioredis.Redis.from_url(
            settings.redis_url, socket_connect_timeout=1, socket_timeout=1
        )
        await client.ping()
        return HealthDetailResponse(status="ok", detail="redis connection successful")
    except Exception:
        logger.exception("health_redis_check_failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthDetailResponse(status="error", detail="redis unavailable")
    finally:
        if client is not None:
            await client.aclose()
