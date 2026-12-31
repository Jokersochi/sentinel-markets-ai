"""Regression tests for M1 Telegram bot /price and /help hardening."""

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch

from aiogram.types import Message
from bot.config import BotSettings
from bot.handlers.brief import price_command
from bot.messages import build_help_body


def _settings() -> BotSettings:
    settings_type = cast(Any, BotSettings)
    return cast(BotSettings, settings_type(_env_file=None, telegram_bot_token="token"))


def _message() -> tuple[Message, AsyncMock]:
    answer = AsyncMock()
    return cast(Message, SimpleNamespace(answer=answer)), answer


def test_help_lists_price_command() -> None:
    assert "/price" in build_help_body()


async def test_price_usage_mentions_btc_not_btcusdt() -> None:
    message, answer = _message()
    command = cast(Any, SimpleNamespace(args=None))
    await price_command(message, command, _settings())
    assert answer.await_args is not None
    text = answer.await_args.args[0]
    assert "BTC" in text
    assert "BTCUSDT" not in text


async def test_price_escapes_html_in_symbol_and_guards_invalid_price() -> None:
    message, answer = _message()
    command = cast(Any, SimpleNamespace(args="<b>BTC</b>"))

    fake_client = AsyncMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.fetch_price = AsyncMock(return_value={"price": "not-a-number"})

    with patch("bot.handlers.brief.MarketApiClient.from_settings", return_value=fake_client):
        await price_command(message, command, _settings())

    assert answer.await_args is not None
    text = answer.await_args.args[0]
    assert "<b>" not in text
    assert "&lt;B&gt;BTC&lt;/B&gt;" in text
    assert "not available" in text
