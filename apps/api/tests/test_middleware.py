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


def test_rate_limit_is_scoped_to_client_identity() -> None:
    client = TestClient(create_app(Settings(environment="test")), raise_server_exceptions=False)
    limited_client = {"X-Real-IP": "198.51.100.10"}

    for _ in range(60):
        assert client.get("/health", headers=limited_client).status_code == 200

    assert client.get("/health", headers=limited_client).status_code == 429
    assert client.get("/health", headers={"X-Real-IP": "198.51.100.11"}).status_code == 200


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
    assert response.headers.get("x-xss-protection") == "1; mode=block"
    hsts = "max-age=31536000; includeSubDomains"
    assert response.headers.get("strict-transport-security") == hsts
    assert response.headers.get("content-security-policy") == "default-src 'self'"
