"""Custom in-memory rate limiter for API endpoints."""

import ipaddress
import math
import time
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.routing import Match

from app.core.errors import error_response

_IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


class _SlidingWindowCounter:
    """Sliding window counter for rate limiting one key."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.timestamps: list[float] = []

    def prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        self.timestamps = [t for t in self.timestamps if t > cutoff]

    def is_expired(self, now: float) -> bool:
        self.prune(now)
        return not self.timestamps

    def allow(self, now: float | None = None) -> tuple[bool, int]:
        current = time.monotonic() if now is None else now
        self.prune(current)
        if len(self.timestamps) < self.max_requests:
            self.timestamps.append(current)
            return True, 0
        oldest = self.timestamps[0]
        retry_after = max(1, math.ceil((oldest + self.window_seconds) - current))
        return False, retry_after


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware that enforces per-endpoint rate limits using a bounded in-memory counter."""

    def __init__(
        self,
        app: Any,
        limits: dict[str, tuple[int, int]] | None = None,
        default_limit: tuple[int, int] = (60, 60),
        trusted_proxy_cidrs: Sequence[str] | None = None,
        max_keys: int = 10_000,
    ) -> None:
        super().__init__(app)
        self._counters: OrderedDict[str, _SlidingWindowCounter] = OrderedDict()
        self._limits: dict[str, tuple[int, int]] = limits or {}
        self._default_limit = default_limit
        self._max_keys = max(1, max_keys)
        self._trusted_proxy_networks: tuple[_IPNetwork, ...] = tuple(
            ipaddress.ip_network(cidr, strict=False) for cidr in (trusted_proxy_cidrs or ())
        )

    def _evict_expired(self, now: float) -> None:
        expired = [key for key, counter in self._counters.items() if counter.is_expired(now)]
        for key in expired:
            self._counters.pop(key, None)

    def _get_counter(self, key: str, limit_key: str, now: float) -> _SlidingWindowCounter:
        counter = self._counters.get(key)
        if counter is not None:
            self._counters.move_to_end(key)
            return counter
        if len(self._counters) >= self._max_keys:
            self._evict_expired(now)
            while len(self._counters) >= self._max_keys:
                self._counters.popitem(last=False)
        max_req, window = self._limits.get(limit_key, self._default_limit)
        counter = _SlidingWindowCounter(max_req, window)
        self._counters[key] = counter
        return counter

    def _is_trusted_proxy(self, host: str) -> bool:
        if not self._trusted_proxy_networks:
            return False
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return False
        return any(addr in network for network in self._trusted_proxy_networks)

    def _client_identity(self, request: Request) -> str:
        peer_host = request.client.host if request.client is not None else "unknown"
        if self._is_trusted_proxy(peer_host):
            forwarded_address = request.headers.get("X-Real-IP")
            if forwarded_address:
                candidate = forwarded_address.strip()
                try:
                    ipaddress.ip_address(candidate)
                except ValueError:
                    return peer_host
                return candidate
        return peer_host

    def _resolve_limit_key(self, request: Request) -> str:
        raw_path = request.url.path
        if raw_path in self._limits:
            return raw_path
        route = request.scope.get("route")
        route_path = getattr(route, "path", None)
        if isinstance(route_path, str):
            return route_path
        app = request.scope.get("app")
        router = getattr(app, "router", None)
        routes = getattr(router, "routes", ())
        partial_path: str | None = None
        for candidate in routes:
            match, _child_scope = candidate.matches(request.scope)
            candidate_path = getattr(candidate, "path", None)
            if not isinstance(candidate_path, str):
                continue
            if match is Match.FULL:
                return candidate_path
            if match is Match.PARTIAL and partial_path is None:
                partial_path = candidate_path
        if partial_path is not None:
            return partial_path
        return "unmatched"

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        now = time.monotonic()
        limit_key = self._resolve_limit_key(request)
        route_key = f"{limit_key}:{self._client_identity(request)}"
        counter = self._get_counter(route_key, limit_key, now)
        allowed, retry_after = counter.allow(now)
        if not allowed:
            response = error_response(
                status_code=429,
                code="rate_limit_exceeded",
                message="Rate limit exceeded",
            )
            response.headers["Retry-After"] = str(retry_after)
            return response
        return await call_next(request)
