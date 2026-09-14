import pytest
from pytest import MonkeyPatch

from app.core.config import Settings


def test_settings_load_from_environment(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "Env Sentinel")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("APP_VERSION", "9.9.9")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6380/1")
    monkeypatch.setenv("POSTHOG_ENABLED", "true")
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", "phc_test_key")
    monkeypatch.setenv("POSTHOG_HOST", "https://us.i.posthog.com")

    settings = Settings()

    assert settings.name == "Env Sentinel"
    assert settings.environment == "test"
    assert settings.debug is True
    assert settings.version == "9.9.9"
    assert settings.database_url == "postgresql://test:test@localhost:5432/test"
    assert settings.redis_url == "redis://localhost:6380/1"
    assert settings.posthog_enabled is True
    assert settings.posthog_project_api_key == "phc_test_key"
    assert settings.posthog_host == "https://us.i.posthog.com"


def test_settings_can_be_constructed_by_field_name() -> None:
    settings = Settings(
        name="Injected Sentinel",
        environment="test",
        debug=True,
        version="1.2.3",
    )

    assert settings.name == "Injected Sentinel"
    assert settings.environment == "test"
    assert settings.debug is True
    assert settings.version == "1.2.3"


def test_settings_redis_url_default() -> None:
    settings = Settings(environment="test")
    assert settings.redis_url == "redis://localhost:6379/0"


def test_settings_database_url_default() -> None:
    settings = Settings(environment="test")
    assert settings.database_url == "postgresql://sentinel:sentinel@localhost:5432/sentinel_markets"


def test_settings_debug_default() -> None:
    settings = Settings(environment="test")
    assert settings.debug is False


def test_posthog_is_disabled_by_default() -> None:
    settings = Settings(environment="test")

    assert settings.posthog_enabled is False
    assert settings.posthog_project_api_key is None


def test_enabled_posthog_requires_https_host() -> None:
    with pytest.raises(ValueError, match="POSTHOG_HOST must use HTTPS"):
        Settings(
            environment="test",
            posthog_enabled=True,
            posthog_project_api_key="phc_test_key",
            posthog_host="http://posthog.internal",
        )
