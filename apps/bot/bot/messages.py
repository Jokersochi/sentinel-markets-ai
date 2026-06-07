"""Telegram HTML message builders."""

from html import escape

from bot.services.api_client import AnalyzePayload, BriefPayload

SYMBOL_EXAMPLES = "BTC, ETH, SOL, SPY, QQQ"
MAX_MESSAGE_LENGTH = 4000
MAX_HEADLINES = 5
MAX_WATCHLIST = 10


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


def _truncate_items(
    items: list[str], max_items: int, label_singular: str, label_plural: str
) -> list[str]:
    if len(items) <= max_items:
        return items
    remaining = len(items) - max_items
    truncated = items[:max_items]
    truncated.append(f"<i>... and {remaining} more {label_plural}</i>")
    return truncated


def build_brief_message(brief: BriefPayload) -> str:
    """Build the Telegram response for a market brief."""

    watchlist_items = [
        (
            f"- <b>{escape(item.symbol)}</b>: {_format_price(item.price)} "
            f"({_format_percent(item.change_percent_24h)})"
        )
        for item in brief.watchlist
    ]
    watchlist_items = _truncate_items(watchlist_items, MAX_WATCHLIST, "entry", "entries")
    watchlist = "\n".join(watchlist_items)

    headline_items = [f"- {escape(item.title)}" for item in brief.headlines]
    headline_items = _truncate_items(headline_items, MAX_HEADLINES, "headline", "headlines")
    headlines = "\n".join(headline_items)

    msg = (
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
    return msg[:MAX_MESSAGE_LENGTH]


def build_analyze_message(analysis: AnalyzePayload) -> str:
    """Build the Telegram response for one-symbol analysis."""

    factors = "\n".join(f"- {escape(factor)}" for factor in analysis.factors)
    msg = (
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
    return msg[:MAX_MESSAGE_LENGTH]


def build_analyze_usage_message() -> str:
    """Build usage help for `/analyze` without a symbol."""

    return "Specify a symbol, e.g.: <code>/analyze BTC</code>."


def build_unknown_symbol_message(symbol: str) -> str:
    """Build a response for an unknown symbol."""

    return f"Symbol not found: <b>{escape(symbol)}</b>.\nExamples: {SYMBOL_EXAMPLES}."


def build_api_unavailable_message() -> str:
    """Build a response for temporary API failures."""

    return "Market API is temporarily unavailable. Start the API and try again."


def normalize_symbol(symbol: str | None) -> str:
    """Normalize a command symbol argument."""

    return symbol.strip().upper() if symbol else ""


def _format_price(value: float) -> str:
    return f"{value:,.2f}"


def _format_percent(value: float) -> str:
    return f"{value:+.1f}%"
