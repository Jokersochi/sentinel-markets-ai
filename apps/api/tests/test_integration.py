"""Integration tests for API endpoints."""

from datetime import timedelta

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
    """Test that POST without required params returns 422."""
    app = create_app(Settings(environment="test"))
    client = TestClient(app)
    response = client.post("/api/v1/subscription")
    assert response.status_code == 422
    data = response.json()
    assert data["error"]["code"] == "validation_error"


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
