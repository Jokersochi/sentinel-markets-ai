from typing import Any, cast

import pytest
from bot.config import BotSettings, MissingTelegramTokenError
from pydantic import ValidationError


def build_settings(**kwargs: Any) -> BotSettings:
    settings_type = cast(Any, BotSettings)
    return cast(BotSettings, settings_type(_env_file=None, **kwargs))


def test_bot_settings_defaults_do_not_require_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("API_BASE_URL", raising=False)
    monkeypatch.delenv("BOT_API_TIMEOUT_SECONDS", raising=False)

    settings = build_settings()

    assert settings.telegram_bot_token is None
    assert settings.api_base_url == "http://localhost:8000"
    assert settings.request_timeout_seconds == 10.0


def test_bot_settings_require_token_only_at_polling_start() -> None:
    settings = build_settings(telegram_bot_token=None)

    with pytest.raises(MissingTelegramTokenError):
        settings.require_telegram_token()


def test_bot_settings_normalize_api_base_url_and_token() -> None:
    settings = build_settings(
        telegram_bot_token=" token ",
        api_base_url=" http://localhost:8000/ ",
        telegram_owner_id=123456,
        owner_api_token="owner-jwt",
    )

    assert settings.api_base_url == "http://localhost:8000"
    assert settings.require_telegram_token() == "token"
    assert settings.telegram_owner_id == 123456
    assert settings.owner_api_token == "owner-jwt"


def test_bot_settings_reject_empty_api_base_url() -> None:
    with pytest.raises(ValidationError):
        build_settings(api_base_url=" / ")


def test_config_bot_token_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    settings = build_settings()
    with pytest.raises(MissingTelegramTokenError, match="TELEGRAM_BOT_TOKEN is required"):
        settings.require_telegram_token()


def test_config_api_base_url_ends_without_trailing_slash() -> None:
    settings = build_settings(api_base_url="http://localhost:8000/")
    assert not settings.api_base_url.endswith("/")
    assert settings.api_base_url == "http://localhost:8000"
