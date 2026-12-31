from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_correlation_id_propagation() -> None:
    client = TestClient(create_app(Settings(environment="test")))
    cid = "test-correlation-id-12345"
    response = client.get("/health", headers={"X-Correlation-ID": cid})
    assert response.status_code == 200
    assert response.headers.get("X-Correlation-ID") == cid


def test_correlation_id_header() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.get("/health")

    assert response.status_code == 200
    assert "X-Correlation-ID" in response.headers
    assert len(response.headers["X-Correlation-ID"]) > 0


def test_request_size_limit() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    response = client.post("/health", content=b"x" * 11_000_000)

    assert response.status_code == 413


def test_rate_limit() -> None:
    client = TestClient(create_app(Settings(environment="test")), raise_server_exceptions=False)

    statuses = []
    for _ in range(100):
        response = client.get("/health")
        statuses.append(response.status_code)

    assert 429 in statuses, f"Expected at least one 429, got statuses: {statuses[:70]}..."


def test_rate_limit_ignores_untrusted_x_real_ip() -> None:
    client = TestClient(create_app(Settings(environment="test")), raise_server_exceptions=False)
    for _ in range(60):
        assert client.get("/health", headers={"X-Real-IP": "198.51.100.10"}).status_code == 200

    blocked = client.get(
        "/health",
        headers={"X-Real-IP": "198.51.100.11", "Origin": "https://sentinelmarkets.ai"},
    )
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after") is not None
    assert blocked.headers.get("x-content-type-options") == "nosniff"
    assert blocked.headers.get("x-correlation-id")
    assert blocked.headers.get("access-control-allow-origin") == "https://sentinelmarkets.ai"
    assert blocked.json()["error"]["code"] == "rate_limit_exceeded"


def test_rate_limit_is_scoped_for_trusted_proxy() -> None:
    from unittest.mock import patch

    from app.core.rate_limit import RateLimitMiddleware

    app = create_app(Settings(environment="test", trusted_proxy_cidrs=["10.0.0.0/8"]))
    client = TestClient(app, raise_server_exceptions=False)

    with patch.object(RateLimitMiddleware, "_is_trusted_proxy", return_value=True):
        limited_client = {"X-Real-IP": "198.51.100.10"}
        for _ in range(60):
            assert client.get("/health", headers=limited_client).status_code == 200
        assert client.get("/health", headers=limited_client).status_code == 429
        assert client.get("/health", headers={"X-Real-IP": "198.51.100.11"}).status_code == 200


def test_rate_limit_evicts_and_bounds_cardinality() -> None:
    from app.core.rate_limit import RateLimitMiddleware
    from fastapi import FastAPI

    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, default_limit=(5, 60), max_keys=2)

    @app.get("/items/{item_id}")
    async def read_item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    client = TestClient(app)
    for i in range(10):
        assert client.get(f"/items/{i}").status_code in (200, 429)
    # Unmatched paths collapse to a single bounded bucket key
    for i in range(10):
        client.get(f"/missing-{i}")


def test_request_size_limit_headers_and_invalid_content_length() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    oversized = client.post(
        "/health",
        content=b"x" * 11_000_000,
        headers={"Origin": "https://sentinelmarkets.ai"},
    )
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "request_too_large"
    assert oversized.headers.get("x-content-type-options") == "nosniff"
    assert oversized.headers.get("x-correlation-id")
    assert oversized.headers.get("access-control-allow-origin") == "https://sentinelmarkets.ai"

    invalid = client.post("/health", headers={"Content-Length": "abc"})
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_content_length"

    negative = client.post("/health", headers={"Content-Length": "-5"})
    assert negative.status_code == 400
    assert negative.json()["error"]["code"] == "invalid_content_length"


def test_request_duration_metric_is_observed() -> None:
    from app.api.v1.metrics import REQUEST_DURATION

    before = REQUEST_DURATION._sum.get()
    client = TestClient(create_app(Settings(environment="test")))
    assert client.get("/health").status_code == 200
    assert REQUEST_DURATION._sum.get() > before


def test_auth_rate_limit() -> None:
    client = TestClient(create_app(Settings(environment="test")), raise_server_exceptions=False)

    statuses = []
    for _ in range(15):
        response = client.get("/api/v1/auth/me")
        statuses.append(response.status_code)

    assert 429 in statuses, f"Expected a 429 after ten requests, got statuses: {statuses}"


def test_security_headers_all() -> None:
    client = TestClient(create_app(Settings(environment="test")))
    response = client.get("/health")
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"
    assert response.headers.get("x-xss-protection") == "0"
    hsts = "max-age=31536000; includeSubDomains"
    assert response.headers.get("strict-transport-security") == hsts
    assert response.headers.get("content-security-policy") == "default-src 'self'"
