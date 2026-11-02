"""Owner-only paper system status endpoint."""

from datetime import UTC, datetime
from typing import Any, Literal

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Request

from app.api.v1.auth import get_current_owner
from app.core.config import Settings
from app.schemas.operations import PaperLimitStatus, SystemStatusResponse, WorkerStatus

router = APIRouter(tags=["system"])
owner_dependency = Depends(get_current_owner)


def _decode_heartbeat(raw: dict[Any, Any]) -> dict[str, str]:
    decoded: dict[str, str] = {}
    for key, value in raw.items():
        decoded_key = key.decode() if isinstance(key, bytes) else str(key)
        decoded_value = value.decode() if isinstance(value, bytes) else str(value)
        decoded[decoded_key] = decoded_value
    return decoded


def _worker_status(
    payload: dict[str, str], *, now: datetime, maximum_age_seconds: int = 180
) -> WorkerStatus:
    checked_at_raw = payload.get("checked_at")
    try:
        checked_at = datetime.fromisoformat(checked_at_raw) if checked_at_raw else None
    except ValueError:
        checked_at = None
    if checked_at is not None and checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=UTC)
    age_seconds = (now - checked_at).total_seconds() if checked_at else None
    source_state = payload.get("state")
    state: Literal["ready", "degraded", "offline"]
    if age_seconds is None or age_seconds > maximum_age_seconds:
        state = "offline"
    elif source_state == "ready":
        state = "ready"
    else:
        state = "degraded"
    return WorkerStatus(
        state=state,
        checked_at=checked_at,
        last_outcome=payload.get("last_outcome"),
        last_successful_run=payload.get("last_successful_run"),
    )


@router.get("/system/status", response_model=SystemStatusResponse)
async def system_status(
    request: Request,
    _owner: dict[str, Any] = owner_dependency,
) -> SystemStatusResponse:
    """Return paper lock, configured limits and worker liveness."""
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        settings = Settings()
    heartbeat: dict[str, str] = {}
    client = aioredis.Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
    try:
        heartbeat = _decode_heartbeat(await client.hgetall("sentinel:paper-worker:heartbeat"))
    except Exception:
        heartbeat = {}
    finally:
        await client.aclose()
    return SystemStatusResponse(
        service=settings.name,
        version=settings.version,
        environment=settings.environment,
        trading_mode="paper",
        worker=_worker_status(
            heartbeat,
            now=datetime.now(UTC),
            maximum_age_seconds=settings.pilot_heartbeat_ttl_seconds,
        ),
        limits=PaperLimitStatus(
            profile=settings.paper_profile,
            initial_capital_usd=float(settings.paper_initial_capital_usd),
            daily_stop_usd=float(settings.paper_daily_stop_usd),
            max_drawdown_usd=float(settings.paper_max_drawdown_usd),
            max_position_percent=float(settings.paper_max_position_percent),
            max_open_positions=settings.paper_max_open_positions,
        ),
    )
