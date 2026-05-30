"""Telegram bot entrypoint.

Run the bot in polling mode after the API is available.
"""

import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from bot.config import BotSettings, get_bot_settings
from bot.handlers.brief import router as command_router


def create_dispatcher(settings: BotSettings) -> Dispatcher:
    """Create the aiogram dispatcher with project command handlers."""

    dispatcher = Dispatcher(settings=settings)
    dispatcher.include_router(command_router)
    return dispatcher


async def run_polling(settings: BotSettings | None = None) -> None:
    """Run the Telegram bot in polling mode."""

    resolved_settings = settings or get_bot_settings()
    bot = Bot(
        token=resolved_settings.require_telegram_token(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = create_dispatcher(resolved_settings)
    await dispatcher.start_polling(bot)


def main() -> None:
    """Start the Telegram bot."""

    asyncio.run(run_polling())


if __name__ == "__main__":
    main()
