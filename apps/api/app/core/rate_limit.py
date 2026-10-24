"""Custom in-memory rate limiter for API endpoints."""

import time
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint


class _SlidingWindowCounter:
    """Sliding window counter for rate limiting one key."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.timestamps: list[float] = []

    def allow(self) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        self.timestamps = [t for t in self.timestamps if t > cutoff]
        if len(self.timestamps) < self.max_requests:
            self.timestamps.append(now)
            return True
        return False


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware that enforces per-endpoint rate limits using an in-memory counter."""

    def __init__(
        self,
        app: Any,
        limits: dict[str, tuple[int, int]] | None = None,
        default_limit: tuple[int, int] = (60, 60),
    ) -> None:
        super().__init__(app)
        self._counters: dict[str, _SlidingWindowCounter] = {}
        self._limits: dict[str, tuple[int, int]] = limits or {}
        self._default_limit = default_limit

    def _get_counter(self, key: str, limit_key: str) -> _SlidingWindowCounter:
        if key not in self._counters:
            max_req, window = self._limits.get(limit_key, self._default_limit)
            self._counters[key] = _SlidingWindowCounter(max_req, window)
        return self._counters[key]

    @staticmethod
    def _client_identity(request: Request) -> str:
        forwarded_address = request.headers.get("X-Real-IP")
        if forwarded_address:
            return forwarded_address.strip()
        if request.client is not None:
            return request.client.host
        return "unknown"

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        route_path = request.url.path
        route_key = f"{route_path}:{self._client_identity(request)}"
        counter = self._get_counter(route_key, route_path)
        if not counter.allow():
            return Response(status_code=429, content="Rate limit exceeded")
        return await call_next(request)
