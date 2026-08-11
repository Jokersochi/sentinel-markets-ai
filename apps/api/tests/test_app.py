import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app


def test_create_app_uses_injected_settings() -> None:
    settings = Settings(
        name="Test Sentinel",
        environment="test",
        debug=True,
        version="1.2.3",
    )

    app = create_app(settings)

    assert app.title == "Test Sentinel"
    assert app.version == "1.2.3"
    assert app.debug is True
    assert app.state.settings is settings


def test_healthcheck_returns_service_metadata() -> None:
    settings = Settings(environment="test")
    client = TestClient(create_app(settings))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Sentinel Markets AI",
        "environment": "test",
        "version": "0.1.0",
    }


def test_versioned_healthcheck_returns_service_metadata() -> None:
    settings = Settings(environment="test")
    client = TestClient(create_app(settings))

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_not_found_uses_structured_error_shape() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/missing")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Not Found",
            "detail": None,
        }
    }


def test_brief_returns_demo_market_context() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/brief")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert body["macro"]["source"] == "mock"
    assert len(body["watchlist"]) >= 3
    assert "not individual investment advice" in body["disclaimer"]


def test_analyze_symbol_returns_demo_analysis() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/analyze/BTC")

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "demo"
    assert body["symbol"] == "BTC"
    assert body["quote"]["source"] == "mock"
    assert body["risk_score"] > 0


def test_analyze_unknown_symbol_returns_structured_404() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/analyze/UNKNOWN")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_price_endpoint_returns_json() -> None:
    """Test that /price endpoint works (may fail without API key)."""
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/price/BTC")
    # 200 if coingecko works, 404 if symbol not found, 503 if service unavailable
    assert response.status_code in (200, 404, 503)


def test_health_db_endpoint() -> None:
    """Test that /health/db endpoint exists."""
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/health/db")
    assert response.status_code in (200, 503)  # depends on DB availability


def test_health_redis_endpoint() -> None:
    """Test that /health/redis endpoint exists."""
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/api/v1/health/redis")
    assert response.status_code in (200, 503)  # depends on Redis availability


def test_security_headers_included_in_response() -> None:
    """Test that security headers are present in all responses."""
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == "default-src 'self'"


def test_cors_preflight_allows_configured_origin() -> None:
    origin = "https://dashboard.example.test"
    settings = Settings(environment="test", cors_origins=[origin])
    client = TestClient(create_app(settings))

    response = client.options(
        "/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_preflight_rejects_unconfigured_origin() -> None:
    settings = Settings(environment="test", cors_origins=["https://dashboard.example.test"])
    client = TestClient(create_app(settings))

    response = client.options(
        "/health",
        headers={
            "Origin": "https://untrusted.example.test",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 400


def test_cors_configuration_rejects_wildcard_with_credentials() -> None:
    with pytest.raises(ValidationError, match="must not contain a wildcard"):
        Settings(cors_origins=["*"])
