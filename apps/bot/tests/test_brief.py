from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

from aiogram.types import Message
from bot.config import BotSettings
from bot.handlers.brief import _authorize_owner
from bot.main import create_dispatcher


def build_settings(**kwargs: Any) -> BotSettings:
    settings_type = cast(Any, BotSettings)
    return cast(BotSettings, settings_type(_env_file=None, **kwargs))


def test_create_dispatcher_keeps_bot_settings() -> None:
    settings = build_settings(telegram_bot_token="token")

    dispatcher = create_dispatcher(settings)

    assert dispatcher.workflow_data["settings"] is settings


async def test_owner_only_command_rejects_another_telegram_user() -> None:
    answer = AsyncMock()
    message = cast(
        Message,
        SimpleNamespace(from_user=SimpleNamespace(id=99), answer=answer),
    )
    settings = build_settings(telegram_owner_id=42)

    allowed = await _authorize_owner(message, settings)

    assert allowed is False
    answer.assert_awaited_once()


async def test_owner_only_command_accepts_configured_owner() -> None:
    answer = AsyncMock()
    message = cast(
        Message,
        SimpleNamespace(from_user=SimpleNamespace(id=42), answer=answer),
    )
    settings = build_settings(telegram_owner_id=42)

    allowed = await _authorize_owner(message, settings)

    assert allowed is True
    answer.assert_not_awaited()
