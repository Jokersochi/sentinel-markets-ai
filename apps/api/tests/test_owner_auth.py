from app.api.v1.auth import password_context
from app.core.config import Settings
from app.core.security import create_access_token, decode_token
from app.main import create_app
from fastapi.testclient import TestClient


def test_owner_login_requires_configured_password_hash() -> None:
    client = TestClient(create_app(Settings(environment="test", owner_password_hash=None)))

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@localhost", "password": "paper-password"},
    )

    assert response.status_code == 503


def test_owner_login_issues_owner_only_token() -> None:
    password_hash = password_context.hash("paper-password")
    client = TestClient(
        create_app(
            Settings(
                environment="test",
                owner_email="owner@example.test",
                paper_owner_id="owner@example.test",
                owner_password_hash=password_hash,
            )
        )
    )

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.test", "password": "paper-password"},
    )

    assert response.status_code == 200
    payload = decode_token(response.json()["access_token"])
    assert payload is not None
    assert payload["sub"] == "owner@example.test"
    assert payload["role"] == "owner"


def test_owner_login_rejects_invalid_credentials() -> None:
    password_hash = password_context.hash("paper-password")
    client = TestClient(create_app(Settings(environment="test", owner_password_hash=password_hash)))

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@localhost", "password": "wrong-password"},
    )

    assert response.status_code == 401


def test_owner_rbac_rejects_token_for_another_subject() -> None:
    settings = Settings(environment="test", paper_owner_id="configured-owner")
    client = TestClient(create_app(settings))
    forged_owner = create_access_token({"sub": "another-owner", "role": "owner"})

    response = client.get(
        "/api/v1/system/status",
        headers={"Authorization": f"Bearer {forged_owner}"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["message"] == "Token does not belong to the configured owner"
