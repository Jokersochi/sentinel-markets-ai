from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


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
