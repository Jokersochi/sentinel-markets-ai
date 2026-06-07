"""Telegram command handlers."""

from aiogram import Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import Message

from bot.config import BotSettings
from bot.messages import (
    build_analyze_message,
    build_analyze_usage_message,
    build_api_unavailable_message,
    build_brief_message,
    build_help_message,
    build_start_message,
    build_unknown_symbol_message,
    normalize_symbol,
)
from bot.services.api_client import MarketApiClient, MarketApiError, SymbolNotFoundError

router = Router(name="sentinel-market-commands")


@router.message(CommandStart())
async def start_command(message: Message) -> None:
    """Handle `/start`."""

    await message.answer(build_start_message())


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    """Handle `/help`."""

    await message.answer(build_help_message())


@router.message(Command("brief"))
async def brief_command(message: Message, settings: BotSettings) -> None:
    """Handle `/brief`."""

    try:
        async with MarketApiClient.from_settings(settings) as client:
            brief = await client.fetch_brief()
    except MarketApiError:
        await message.answer(build_api_unavailable_message())
        return

    await message.answer(build_brief_message(brief))


@router.message(Command("analyze"))
async def analyze_command(
    message: Message,
    command: CommandObject,
    settings: BotSettings,
) -> None:
    """Handle `/analyze <symbol>`."""

    symbol = normalize_symbol(command.args)
    if not symbol:
        await message.answer(build_analyze_usage_message())
        return

    try:
        async with MarketApiClient.from_settings(settings) as client:
            analysis = await client.analyze_symbol(symbol)
    except SymbolNotFoundError as exc:
        await message.answer(build_unknown_symbol_message(exc.symbol))
        return
    except MarketApiError:
        await message.answer(build_api_unavailable_message())
        return

    await message.answer(build_analyze_message(analysis))


@router.message(Command("price"))
async def price_command(
    message: Message,
    command: CommandObject,
    settings: BotSettings,
) -> None:
    """Handle `/price <symbol>`."""
    symbol = normalize_symbol(command.args)
    if not symbol:
        await message.answer("Usage: /price BTCUSDT")
        return

    try:
        async with MarketApiClient.from_settings(settings) as client:
            data = await client.fetch_price(symbol)
    except SymbolNotFoundError as exc:
        await message.answer(build_unknown_symbol_message(exc.symbol))
        return
    except MarketApiError:
        await message.answer(build_api_unavailable_message())
        return

    price = data.get("price")
    if price is None:
        await message.answer(f"Price not available for {symbol}.")
        return
    await message.answer(f"Price: {symbol} = ${float(price):,.2f}")
