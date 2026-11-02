"""Integration tests for API endpoints."""

from datetime import timedelta
from unittest.mock import patch

import httpx
from app.core.config import Settings
from app.core.security import create_access_token
from app.main import create_app
from fastapi.testclient import TestClient


def test_health_endpoint() -> None:
    """Test that health endpoint returns correct structure."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert "service" in data
    assert "environment" in data
    assert "version" in data


def test_health_db_endpoint() -> None:
    """Test database health check endpoint."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/api/v1/health/db")
    # Should return either ok or error, but not 500
    assert response.status_code in (200, 503)


def test_health_redis_endpoint() -> None:
    """Test Redis health check endpoint."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/api/v1/health/redis")
    # Should return either ok or error, but not 500
    assert response.status_code in (200, 503)


def test_brief_endpoint() -> None:
    """Test market brief endpoint returns demo data."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/api/v1/brief")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "demo"
    assert "watchlist" in data
    assert "macro" in data


def test_analyze_endpoint() -> None:
    """Test symbol analysis endpoint."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/api/v1/analyze/BTC")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "BTC"
    assert "quote" in data


def test_price_endpoint() -> None:
    """Test price endpoint (may fail without API key)."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/api/v1/price/BTC")
    # 200 if successful, 404 if symbol not found, 503 if service unavailable
    assert response.status_code in (200, 404, 503)


def test_security_headers() -> None:
    """Test security headers are added."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/health")
    # Security headers should be present
    assert "x-content-type-options" in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"


def test_auth_me_without_token() -> None:
    """Test auth endpoint requires token."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401  # Unauthorized without token


def test_auth_me_with_valid_token() -> None:
    """Test auth endpoint returns token payload for a valid JWT."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    token = create_access_token({"sub": "user-123", "role": "subscriber"}, timedelta(minutes=5))

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "user": {
            "sub": "user-123",
            "role": "subscriber",
        }
    }


def test_auth_me_invalid_token() -> None:
    """Test auth endpoint rejects a malformed/random token."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer some-random-garbage-token"},
    )
    assert response.status_code == 401


def test_auth_me_expired_token() -> None:
    """Test auth endpoint rejects an expired token."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    token = create_access_token(
        {"sub": "user-123", "role": "subscriber"},
        timedelta(minutes=-30),
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401


def test_method_not_allowed() -> None:
    """Test that PUT to a GET-only endpoint returns 405."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.put("/api/v1/brief")
    assert response.status_code == 405
    data = response.json()
    assert data["error"]["code"] == "method_not_allowed"


def test_validation_error() -> None:
    """Test that an authenticated admin POST without required params returns 422."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    token = create_access_token({"sub": "owner@localhost", "role": "owner"}, timedelta(minutes=5))

    response = client.post(
        "/api/v1/subscription",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422
    data = response.json()
    assert data["error"]["code"] == "validation_error"


def test_subscription_endpoint_not_found() -> None:
    """POST to a non-existent subscription path returns 404."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.post("/api/v1/subscription/nonexistent/deep")
    assert response.status_code == 404
    data = response.json()
    assert data["error"]["code"] == "not_found"


def test_internal_server_error() -> None:
    """Trigger an authenticated unhandled error and verify 500 error envelope."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app, raise_server_exceptions=False)
    token = create_access_token({"sub": "owner@localhost", "role": "owner"}, timedelta(minutes=5))

    response = client.post(
        "/api/v1/subscription",
        params={"plan": "premium", "user_id": 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 500
    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "internal_server_error"


def test_cors_headers() -> None:
    """Test that CORS headers are present on responses."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.get(
        "/health",
        headers={"Origin": "https://sentinelmarkets.ai"},
    )
    assert "access-control-allow-origin" in response.headers
    assert response.headers["access-control-allow-origin"] == "https://sentinelmarkets.ai"


def test_cors_production_origin() -> None:
    """Test that in non-debug mode, CORS only allows sentinelmarkets.ai."""
    app = create_app(
        Settings(
            environment="production",
            debug=False,
            secret_key="test-production-secret-that-is-not-used-outside-tests",
            owner_password_hash="test-only-configured-hash",
            pilot_internal_token="test-only-worker-token",
        )
    )
    client = TestClient(app)

    allowed = client.get("/health", headers={"Origin": "https://sentinelmarkets.ai"})
    assert allowed.headers.get("access-control-allow-origin") == "https://sentinelmarkets.ai"

    blocked = client.get("/health", headers={"Origin": "https://evil.com"})
    assert "access-control-allow-origin" not in blocked.headers


def test_price_endpoint_503() -> None:
    """Test that price endpoint returns 503 with proper error structure when API call fails."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)

    async def failing_get(*args: object, **kwargs: object) -> httpx.Response:
        msg = "Connection error"
        raise httpx.ConnectError(msg, request=httpx.Request("GET", "https://api.coingecko.com"))

    with patch("httpx.AsyncClient.get", failing_get):
        response = client.get("/api/v1/price/BTC")

    assert response.status_code == 503
    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "http_error"
    assert data["error"]["message"] == "Price service unavailable"
