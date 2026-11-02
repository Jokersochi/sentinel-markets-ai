from decimal import Decimal

from app.core.config import Settings
from pydantic import ValidationError
from pytest import MonkeyPatch, raises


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


def test_paper_aggressive_1000_defaults() -> None:
    settings = Settings(environment="test")

    assert settings.trading_mode == "paper"
    assert settings.paper_profile == "PAPER_AGGRESSIVE_1000"
    assert settings.paper_initial_capital_usd == Decimal("1000")
    assert settings.paper_daily_stop_usd == Decimal("100")
    assert settings.paper_max_drawdown_usd == Decimal("150")
    assert settings.paper_max_position_percent == Decimal("20")
    assert settings.paper_max_open_positions == 3


def test_non_paper_trading_mode_is_rejected() -> None:
    with raises(ValidationError):
        Settings.model_validate({"environment": "test", "trading_mode": "live"})


def test_inconsistent_paper_limits_are_rejected() -> None:
    with raises(ValidationError, match="daily stop cannot exceed maximum drawdown"):
        Settings(
            environment="test",
            paper_daily_stop_usd=Decimal("200"),
            paper_max_drawdown_usd=Decimal("150"),
        )


def test_production_requires_owner_secrets() -> None:
    with raises(ValidationError, match="SECRET_KEY must be configured"):
        Settings(environment="production")


def test_posthog_is_disabled_by_default() -> None:
    settings = Settings(environment="test")

    assert settings.posthog_enabled is False
    assert settings.posthog_project_api_key is None


def test_enabled_posthog_requires_https_host() -> None:
    with raises(ValueError, match="POSTHOG_HOST must use HTTPS"):
        Settings(
            environment="test",
            posthog_enabled=True,
            posthog_project_api_key="phc_test_key",
            posthog_host="http://posthog.internal",
        )
