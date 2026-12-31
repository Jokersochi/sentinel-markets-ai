"""Telegram command handlers."""

from html import escape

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
    build_owner_api_auth_message,
    build_owner_only_message,
    build_paper_message,
    build_pilot_message,
    build_risk_message,
    build_start_message,
    build_stats_message,
    build_unknown_symbol_message,
    normalize_symbol,
)
from bot.services.api_client import (
    MarketApiClient,
    MarketApiError,
    MarketApiUnauthorizedError,
    SymbolNotFoundError,
)

router = Router(name="sentinel-market-commands")


async def _authorize_owner(message: Message, settings: BotSettings) -> bool:
    """Reject owner-only commands before making an API request."""

    sender = message.from_user
    if settings.telegram_owner_id is None or sender is None:
        await message.answer(build_owner_only_message())
        return False
    if sender.id != settings.telegram_owner_id:
        await message.answer(build_owner_only_message())
        return False
    return True


async def _answer_owner_api_error(message: Message, error: MarketApiError) -> None:
    if isinstance(error, MarketApiUnauthorizedError):
        await message.answer(build_owner_api_auth_message())
    else:
        await message.answer(build_api_unavailable_message())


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
        await message.answer("Usage: /price BTC (supported: BTC, ETH, SOL)")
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

    safe_symbol = escape(symbol)
    price = data.get("price")
    if price is None:
        await message.answer(f"Price not available for {safe_symbol}.")
        return
    try:
        numeric_price = float(price)
    except (TypeError, ValueError):
        await message.answer(f"Price not available for {safe_symbol}.")
        return
    await message.answer(f"Price: {safe_symbol} = ${numeric_price:,.2f}")


@router.message(Command("paper"))
async def paper_command(message: Message, settings: BotSettings) -> None:
    """Show the owner a read-only paper-account summary."""

    if not await _authorize_owner(message, settings):
        return
    try:
        async with MarketApiClient.from_settings(settings) as client:
            account = await client.fetch_paper_account()
            statistics = await client.fetch_paper_statistics()
            positions = await client.fetch_paper_positions()
    except MarketApiError as exc:
        await _answer_owner_api_error(message, exc)
        return
    await message.answer(build_paper_message(account, statistics, positions))


@router.message(Command("risk"))
async def risk_command(message: Message, settings: BotSettings) -> None:
    """Show the owner server-enforced paper risk limits."""

    if not await _authorize_owner(message, settings):
        return
    try:
        async with MarketApiClient.from_settings(settings) as client:
            risk = await client.fetch_paper_risk()
    except MarketApiError as exc:
        await _answer_owner_api_error(message, exc)
        return
    await message.answer(build_risk_message(risk))


@router.message(Command("pilot"))
async def pilot_command(message: Message, settings: BotSettings) -> None:
    """Show the owner paper-pilot validation progress."""

    if not await _authorize_owner(message, settings):
        return
    try:
        async with MarketApiClient.from_settings(settings) as client:
            pilot = await client.fetch_pilot()
    except MarketApiError as exc:
        await _answer_owner_api_error(message, exc)
        return
    await message.answer(build_pilot_message(pilot))


@router.message(Command("stats"))
async def stats_command(message: Message, settings: BotSettings) -> None:
    """Show the owner fill-derived paper statistics and reconciliation."""

    if not await _authorize_owner(message, settings):
        return
    try:
        async with MarketApiClient.from_settings(settings) as client:
            statistics = await client.fetch_paper_statistics()
            reconciliation = await client.fetch_reconciliation()
    except MarketApiError as exc:
        await _answer_owner_api_error(message, exc)
        return
    await message.answer(build_stats_message(statistics, reconciliation))
