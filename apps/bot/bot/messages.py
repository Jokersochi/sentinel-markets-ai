"""Telegram HTML message builders."""

from html import escape

from bot.services.api_client import AnalyzePayload, BriefPayload

SYMBOL_EXAMPLES = "BTC, ETH, SOL, SPY, QQQ"


def build_start_message() -> str:
    """Build the `/start` response."""

    return (
        "<b>Sentinel Markets AI</b>\n"
        "Telegram-first market intelligence MVP.\n\n"
        f"{build_help_body()}\n\n"
        "Information is not investment advice."
    )


def build_help_message() -> str:
    """Build the `/help` response."""

    return f"{build_help_body()}\n\nInformation is not investment advice."


def build_help_body() -> str:
    """Build reusable command help text."""

    return (
        "<b>Commands</b>\n"
        "/brief - daily market brief\n"
        "/analyze BTC - symbol analysis\n"
        "/help - command list"
    )


def build_brief_message(brief: BriefPayload) -> str:
    """Build the Telegram response for a market brief."""

    headlines = "\n".join(f"- {escape(item.title)}" for item in brief.headlines)
    watchlist = "\n".join(
        (
            f"- <b>{escape(item.symbol)}</b>: {_format_price(item.price)} "
            f"({_format_percent(item.change_percent_24h)})"
        )
        for item in brief.watchlist
    )

    return (
        "<b>Market brief</b>\n"
        f"{escape(brief.summary)}\n\n"
        "<b>Macro</b>\n"
        f"DXY: {brief.macro.dxy:.2f} | US10Y: {brief.macro.us10y:.2f}% | "
        f"VIX: {brief.macro.vix:.2f}\n\n"
        "<b>Watchlist</b>\n"
        f"{watchlist}\n\n"
        "<b>Headlines</b>\n"
        f"{headlines}\n\n"
        f"{escape(brief.disclaimer)}"
    )


def build_analyze_message(analysis: AnalyzePayload) -> str:
    """Build the Telegram response for one-symbol analysis."""

    factors = "\n".join(f"- {escape(factor)}" for factor in analysis.factors)
    return (
        f"<b>{escape(analysis.symbol)}</b>\n"
        f"Price: {_format_price(analysis.quote.price)}\n"
        f"24h: {_format_percent(analysis.quote.change_percent_24h)}\n"
        f"Stance: {escape(analysis.stance)}\n"
        f"Risk score: {analysis.risk_score}/100\n"
        f"Confidence: {analysis.confidence:.0%}\n\n"
        "<b>Factors</b>\n"
        f"{factors}\n\n"
        f"{escape(analysis.disclaimer)}"
    )


def build_analyze_usage_message() -> str:
    """Build usage help for `/analyze` without a symbol."""

    return "Укажи символ, например: <code>/analyze BTC</code>."


def build_unknown_symbol_message(symbol: str) -> str:
    """Build a response for an unknown symbol."""

    return f"Символ не найден: <b>{escape(symbol)}</b>.\nПримеры: {SYMBOL_EXAMPLES}."


def build_api_unavailable_message() -> str:
    """Build a response for temporary API failures."""

    return "Market API временно недоступен. Запусти API и попробуй снова."


def normalize_symbol(symbol: str | None) -> str:
    """Normalize a command symbol argument."""

    return symbol.strip().upper() if symbol else ""


def _format_price(value: float) -> str:
    return f"{value:,.2f}"


def _format_percent(value: float) -> str:
    return f"{value:+.1f}%"
