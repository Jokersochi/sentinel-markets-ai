from typing import Any, cast

from bot.config import BotSettings
from bot.main import create_dispatcher


def build_settings(**kwargs: Any) -> BotSettings:
    settings_type = cast(Any, BotSettings)
    return cast(BotSettings, settings_type(_env_file=None, **kwargs))


def test_create_dispatcher_keeps_bot_settings() -> None:
    settings = build_settings(telegram_bot_token="token")

    dispatcher = create_dispatcher(settings)

    assert dispatcher.workflow_data["settings"] is settings
