"""Telegram HTML message builders."""

from html import escape

from bot.services.api_client import (
    AnalyzePayload,
    BriefPayload,
    PaperAccountPayload,
    PaperPositionPayload,
    PaperRiskPayload,
    PaperStatisticsPayload,
    PilotPayload,
    ReconciliationPayload,
)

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
        "/price BTC - current crypto price (BTC, ETH, SOL)\n"
        "/analyze BTC - symbol analysis\n"
        "/paper - paper-account and positions (owner only)\n"
        "/risk - paper risk limits (owner only)\n"
        "/pilot - validation progress (owner only)\n"
        "/stats - verified paper statistics (owner only)\n"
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


def build_owner_only_message() -> str:
    """Build a response for an unauthorized Telegram user."""

    return "Эта команда доступна только владельцу Sentinel Markets AI."


def build_owner_api_auth_message() -> str:
    """Build a response for a missing or rejected owner API token."""

    return "Owner API не авторизован. Проверьте <code>OWNER_API_TOKEN</code>."


def build_paper_message(
    account: PaperAccountPayload,
    statistics: PaperStatisticsPayload,
    positions: list[PaperPositionPayload],
) -> str:
    """Build the owner paper-account status message."""

    position_lines = [
        (
            f"- <b>{escape(position.symbol)}</b>: {position.quantity:g} · "
            f"{_format_usd(position.market_value_usd)} · "
            f"P&amp;L {_format_signed_usd(position.unrealized_pnl_usd)}"
        )
        for position in positions[:MAX_WATCHLIST]
    ]
    if len(positions) > MAX_WATCHLIST:
        position_lines.append(f"<i>… и ещё {len(positions) - MAX_WATCHLIST}</i>")
    positions_text = "\n".join(position_lines) or "Открытых paper-позиций нет."
    msg = (
        "<b>🛡 PAPER ONLY</b>\n"
        "Реальные деньги и брокерские заявки отключены.\n\n"
        f"Профиль: <code>{escape(account.profile)}</code>\n"
        f"Стартовый капитал: {_format_usd(account.initial_capital_usd)}\n"
        f"Equity: <b>{_format_usd(account.equity_usd)}</b>\n"
        f"Cash: {_format_usd(account.cash_balance_usd)}\n"
        f"Market value: {_format_usd(account.market_value_usd)}\n"
        f"Net P&amp;L: <b>{_format_signed_usd(statistics.net_pnl_usd)}</b>\n\n"
        "<b>Позиции</b>\n"
        f"{positions_text}"
    )
    return msg[:MAX_MESSAGE_LENGTH]


def build_risk_message(risk: PaperRiskPayload) -> str:
    """Build the server-side paper risk status message."""

    status = "REDUCE ONLY" if risk.daily_stop_active or risk.drawdown_kill_switch else "В НОРМЕ"
    real_lock = "ОТКЛЮЧЕНЫ" if not risk.real_trading_allowed else "ОШИБКА КОНФИГУРАЦИИ"
    msg = (
        "<b>Paper risk</b>\n"
        f"Статус: <b>{status}</b>\n"
        f"Дневной убыток: {_format_usd(risk.daily_loss_usd)} / "
        f"{_format_usd(risk.daily_stop_usd)}\n"
        f"Просадка: {_format_usd(risk.drawdown_usd)} / "
        f"{_format_usd(risk.max_drawdown_usd)}\n"
        f"Максимум позиции: {_format_usd(risk.max_position_usd)}\n"
        f"Открытых позиций: не более {risk.max_open_positions}\n"
        f"Daily stop: {_active_label(risk.daily_stop_active)}\n"
        f"Drawdown kill switch: {_active_label(risk.drawdown_kill_switch)}\n"
        f"Реальные заявки: <b>{real_lock}</b>"
    )
    return msg[:MAX_MESSAGE_LENGTH]


def build_pilot_message(pilot: PilotPayload) -> str:
    """Build daily paper pilot progress."""

    observations = pilot.observation_sessions or sum(
        run.kind == "OBSERVATION_ONLY" for run in pilot.runs
    )
    status = pilot.status
    if status == "NOT_STARTED" and pilot.total_attempts:
        status = "ACTIVE"
    return (
        "<b>Paper pilot</b>\n"
        f"Статус: <b>{escape(status)}</b>\n"
        f"Корректные сессии: {pilot.valid_sessions} / {pilot.required_sessions}\n"
        f"Всего попыток: {pilot.total_attempts}\n"
        f"Наблюдения вне окна: {observations}\n"
        f"Следующий запуск: {escape(pilot.next_run_at or 'не запланирован')}\n"
        f"Последнее решение: {escape(pilot.last_decision or 'решений пока нет')}\n\n"
        "Положительный P&amp;L не включает реальные заявки автоматически."
    )[:MAX_MESSAGE_LENGTH]


def build_stats_message(
    statistics: PaperStatisticsPayload,
    reconciliation: ReconciliationPayload,
) -> str:
    """Build verified fill-derived statistics and reconciliation state."""

    win_rate = (
        f"{statistics.win_rate:.2f}%" if statistics.win_rate is not None else "недостаточно данных"
    )
    profit_factor = (
        f"{statistics.profit_factor:.2f}"
        if statistics.profit_factor is not None
        else "недостаточно данных"
    )
    expectancy = (
        _format_signed_usd(statistics.expectancy_usd)
        if statistics.expectancy_usd is not None
        else "недостаточно данных"
    )
    reconciliation_ok = reconciliation.ok is True or reconciliation.status.upper() == "OK"
    reconciliation_label = "OK" if reconciliation_ok else "ТРЕБУЕТ ПРОВЕРКИ"
    msg = (
        "<b>Подтверждённая paper-статистика</b>\n"
        f"Net P&amp;L: <b>{_format_signed_usd(statistics.net_pnl_usd)}</b>\n"
        f"Realized: {_format_signed_usd(statistics.realized_pnl_usd)}\n"
        f"Unrealized: {_format_signed_usd(statistics.unrealized_pnl_usd)}\n"
        f"Комиссии: {_format_usd(statistics.commissions_usd)}\n"
        f"Проскальзывание: {_format_usd(statistics.slippage_usd)}\n"
        f"Закрытые сделки: {statistics.closed_trades}\n"
        f"Win rate: {win_rate}\n"
        f"Profit factor: {profit_factor}\n"
        f"Expectancy: {expectancy}\n\n"
        f"Reconciliation: <b>{reconciliation_label}</b>\n"
        f"Расхождение: {_format_usd(_reconciliation_discrepancy(reconciliation))}"
    )
    return msg[:MAX_MESSAGE_LENGTH]


def normalize_symbol(symbol: str | None) -> str:
    """Normalize a command symbol argument."""

    return symbol.strip().upper() if symbol else ""


def _format_price(value: float) -> str:
    return f"{value:,.2f}"


def _format_percent(value: float) -> str:
    return f"{value:+.1f}%"


def _format_usd(value: float) -> str:
    return f"${value:,.2f}"


def _format_signed_usd(value: float) -> str:
    return f"{value:+,.2f} USD"


def _active_label(active: bool) -> str:
    return "АКТИВЕН" if active else "не активен"


def _reconciliation_discrepancy(reconciliation: ReconciliationPayload) -> float:
    if reconciliation.discrepancy_usd:
        return abs(reconciliation.discrepancy_usd)
    return abs(reconciliation.expected_cash_usd - reconciliation.actual_cash_usd)
