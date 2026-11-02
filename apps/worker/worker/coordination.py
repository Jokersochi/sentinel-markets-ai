"""Redis coordination, completion markers, and worker heartbeat."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Any, Protocol, cast

from redis.asyncio import Redis


class WorkerCoordinator(Protocol):
    """Coordination port kept small for deterministic tests."""

    async def acquire(self, key: str, token: str, ttl_seconds: int) -> bool:
        """Acquire an expiring single-run lock."""

    async def release(self, key: str, token: str) -> None:
        """Release a lock only when it is still owned by this process."""

    async def is_completed(self, key: str) -> bool:
        """Return whether a daily session already completed successfully."""

    async def mark_completed(self, key: str, value: str) -> None:
        """Persist a bounded daily completion marker."""

    async def heartbeat(self, payload: dict[str, str], ttl_seconds: int) -> None:
        """Publish the worker readiness heartbeat."""

    async def close(self) -> None:
        """Release coordinator resources."""


class RedisWorkerCoordinator:
    """Redis implementation with compare-and-delete lock release."""

    _RELEASE_SCRIPT = """
    if redis.call('get', KEYS[1]) == ARGV[1] then
      return redis.call('del', KEYS[1])
    end
    return 0
    """
    _COMPLETION_TTL_SECONDS = 3 * 24 * 60 * 60
    HEARTBEAT_KEY = "sentinel:paper-worker:heartbeat"

    def __init__(self, redis_url: str) -> None:
        self._redis: Redis = Redis.from_url(redis_url, decode_responses=True)

    async def acquire(self, key: str, token: str, ttl_seconds: int) -> bool:
        """Acquire an NX lock with a short crash-recovery TTL."""

        result = await self._redis.set(key, token, ex=ttl_seconds, nx=True)
        return bool(result)

    async def release(self, key: str, token: str) -> None:
        """Atomically release a lock without deleting another worker's lock."""

        await cast(Awaitable[object], self._redis.eval(self._RELEASE_SCRIPT, 1, key, token))

    async def is_completed(self, key: str) -> bool:
        """Check the daily completion marker."""

        return bool(await self._redis.exists(key))

    async def mark_completed(self, key: str, value: str) -> None:
        """Retain enough history to survive restarts around a day boundary."""

        await self._redis.set(key, value, ex=self._COMPLETION_TTL_SECONDS)

    async def heartbeat(self, payload: dict[str, str], ttl_seconds: int) -> None:
        """Write the readiness record as a Redis hash with expiry."""

        record = {**payload, "checked_at": datetime.now(UTC).isoformat()}
        pipeline = self._redis.pipeline(transaction=True)
        for field, value in record.items():
            pipeline.hset(self.HEARTBEAT_KEY, field, value)
        pipeline.expire(self.HEARTBEAT_KEY, ttl_seconds)
        await pipeline.execute()

    async def close(self) -> None:
        """Close the Redis connection pool."""

        await self._redis.aclose()


def heartbeat_is_ready(
    payload: dict[str, Any] | None,
    *,
    now: datetime,
    maximum_age_seconds: int,
) -> bool:
    """Evaluate a heartbeat record for an API readiness check."""

    if not payload or payload.get("state") != "ready":
        return False
    checked_at_value = payload.get("checked_at")
    if not isinstance(checked_at_value, str):
        return False
    try:
        checked_at = datetime.fromisoformat(checked_at_value)
    except ValueError:
        return False
    if checked_at.tzinfo is None or now.tzinfo is None:
        return False
    age_seconds = (now.astimezone(UTC) - checked_at.astimezone(UTC)).total_seconds()
    return 0 <= age_seconds <= maximum_age_seconds
