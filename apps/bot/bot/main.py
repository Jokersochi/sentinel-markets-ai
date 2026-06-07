"""Telegram bot entrypoint.

Run the bot in polling mode after the API is available.
"""

import asyncio
import contextlib
import signal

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
    """Run the Telegram bot in polling mode with graceful shutdown."""

    resolved_settings = settings or get_bot_settings()
    bot = Bot(
        token=resolved_settings.require_telegram_token(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = create_dispatcher(resolved_settings)

    stop_event = asyncio.Event()

    def _signal_handler() -> None:
        stop_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, _signal_handler)

    polling_task = asyncio.create_task(dispatcher.start_polling(bot))
    try:
        await stop_event.wait()
    finally:
        polling_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, TimeoutError):
            await asyncio.wait_for(polling_task, timeout=5.0)
        await bot.session.close()


def main() -> None:
    """Start the Telegram bot."""

    asyncio.run(run_polling())


if __name__ == "__main__":
    main()
