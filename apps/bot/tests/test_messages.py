from bot.keyboards.watchlist import watchlist_actions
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
    build_stats_message,
    build_unknown_symbol_message,
    normalize_symbol,
)
from bot.services.api_client import (
    AnalyzePayload,
    BriefPayload,
    MacroSnapshotPayload,
    NewsItemPayload,
    PaperAccountPayload,
    PaperPositionPayload,
    PaperRiskPayload,
    PaperStatisticsPayload,
    PilotPayload,
    QuotePayload,
    ReconciliationPayload,
)


def test_help_message_includes_commands_and_disclaimer() -> None:
    message = build_help_message()

    assert "/brief" in message
    assert "/analyze BTC" in message
    assert "/paper" in message
    assert "/risk" in message
    assert "/pilot" in message
    assert "/stats" in message
    assert "not investment advice" in message


def test_brief_message_escapes_html_and_includes_disclaimer() -> None:
    brief = BriefPayload(
        mode="demo",
        summary="Risk <mixed>",
        macro=MacroSnapshotPayload(dxy=104.2, us10y=4.38, vix=16.4, source="mock"),
        headlines=[NewsItemPayload(title="A < B", source="mock")],
        watchlist=[
            QuotePayload(symbol="BTC<USD>", price=100000.0, source="mock", change_percent_24h=1.8)
        ],
        disclaimer="Information is not individual investment advice <verify>.",
    )

    message = build_brief_message(brief)

    assert "Risk &lt;mixed&gt;" in message
    assert "BTC&lt;USD&gt;" in message
    assert "A &lt; B" in message
    assert "not individual investment advice" in message
    assert "<verify>" not in message


def test_analyze_message_escapes_html_and_includes_risk_context() -> None:
    analysis = AnalyzePayload(
        mode="demo",
        symbol="BTC<USD>",
        quote=QuotePayload(symbol="BTC", price=100000.0, source="mock", change_percent_24h=1.8),
        stance="constructive <risk>",
        risk_score=74,
        confidence=0.62,
        factors=["Macro <risk> should be checked."],
        disclaimer="Information is not individual investment advice.",
    )

    message = build_analyze_message(analysis)

    assert "BTC&lt;USD&gt;" in message
    assert "constructive &lt;risk&gt;" in message
    assert "Macro &lt;risk&gt;" in message
    assert "Risk score: 74/100" in message
    assert "Confidence: 62%" in message


def test_analyze_usage_message_shows_example() -> None:
    assert "/analyze BTC" in build_analyze_usage_message()


def test_unknown_symbol_message_escapes_symbol_and_shows_examples() -> None:
    message = build_unknown_symbol_message("BAD<SYMBOL>")

    assert "BAD&lt;SYMBOL&gt;" in message
    assert "BTC, ETH, SOL, SPY, QQQ" in message


def test_normalize_symbol_strips_and_uppercases() -> None:
    assert normalize_symbol(" btc ") == "BTC"
    assert normalize_symbol(None) == ""


def test_format_brief() -> None:
    brief = BriefPayload(
        mode="demo",
        summary="Markets are mixed",
        macro=MacroSnapshotPayload(dxy=104.2, us10y=4.38, vix=16.4, source="mock"),
        headlines=[NewsItemPayload(title="Stocks rally", source="mock")],
        watchlist=[
            QuotePayload(symbol="BTC", price=100000.0, source="mock", change_percent_24h=1.8)
        ],
        disclaimer="Not advice.",
    )
    message = build_brief_message(brief)
    assert "Market brief" in message
    assert "Watchlist" in message
    assert "Headlines" in message
    assert "BTC" in message


def test_format_error() -> None:
    message = build_api_unavailable_message()
    assert isinstance(message, str)
    assert len(message) > 0


def test_watchlist_actions_returns_expected_actions() -> None:
    actions = watchlist_actions()

    assert "add" in actions
    assert "remove" in actions
    assert "list" in actions


def test_error_message_formatting() -> None:
    message = build_api_unavailable_message()

    assert isinstance(message, str)
    assert len(message) > 0


def test_keyboard_module_import() -> None:
    from bot.keyboards import watchlist as wl_mod

    actions = wl_mod.watchlist_actions()
    assert isinstance(actions, list)
    assert all(isinstance(a, str) for a in actions)


def test_brief_message_truncates_large_watchlist() -> None:
    brief = BriefPayload(
        mode="demo",
        summary="Markets are mixed",
        macro=MacroSnapshotPayload(dxy=104.2, us10y=4.38, vix=16.4, source="mock"),
        headlines=[NewsItemPayload(title="Stocks rally", source="mock")],
        watchlist=[
            QuotePayload(symbol=f"ASSET{i}", price=100.0, source="mock", change_percent_24h=0.0)
            for i in range(15)
        ],
        disclaimer="Not advice.",
    )
    message = build_brief_message(brief)

    assert "... and 5 more entries" in message
    assert "ASSET0" in message
    assert "ASSET9" in message
    assert "ASSET10" not in message


def test_brief_message_truncates_large_headlines() -> None:
    brief = BriefPayload(
        mode="demo",
        summary="Markets are mixed",
        macro=MacroSnapshotPayload(dxy=104.2, us10y=4.38, vix=16.4, source="mock"),
        headlines=[NewsItemPayload(title=f"Headline {i}", source="mock") for i in range(8)],
        watchlist=[
            QuotePayload(symbol="BTC", price=100000.0, source="mock", change_percent_24h=1.8)
        ],
        disclaimer="Not advice.",
    )
    message = build_brief_message(brief)

    assert "... and 3 more headlines" in message


def test_brief_message_respects_max_length() -> None:
    brief = BriefPayload(
        mode="demo",
        summary="x" * 5000,
        macro=MacroSnapshotPayload(dxy=104.2, us10y=4.38, vix=16.4, source="mock"),
        headlines=[NewsItemPayload(title="Stocks rally", source="mock")],
        watchlist=[
            QuotePayload(symbol="BTC", price=100000.0, source="mock", change_percent_24h=1.8)
        ],
        disclaimer="Not advice.",
    )
    message = build_brief_message(brief)

    assert len(message) <= 4000


def test_handler_router_registered() -> None:
    from bot.handlers.brief import router

    assert router.name == "sentinel-market-commands"
    assert len(router.observers) > 0


def test_paper_message_contains_only_verified_balances_and_positions() -> None:
    message = build_paper_message(
        PaperAccountPayload(
            profile="PAPER_AGGRESSIVE_1000",
            initial_capital_usd=1000,
            cash_balance_usd=800,
            equity_usd=990,
            market_value_usd=190,
        ),
        PaperStatisticsPayload(net_pnl_usd=-10),
        [
            PaperPositionPayload(
                symbol="SBER<TEST>",
                quantity=1,
                market_value_usd=190,
                unrealized_pnl_usd=-10,
            )
        ],
    )

    assert "PAPER ONLY" in message
    assert "$1,000.00" in message
    assert "-10.00 USD" in message
    assert "SBER&lt;TEST&gt;" in message
    assert "реальные деньги".casefold() in message.casefold()


def test_risk_message_shows_aggressive_limits_and_block_state() -> None:
    message = build_risk_message(
        PaperRiskPayload(
            daily_loss_usd=100,
            drawdown_usd=150,
            daily_stop_active=True,
            drawdown_kill_switch=True,
        )
    )

    assert "$100.00 / $100.00" in message
    assert "$150.00 / $150.00" in message
    assert "REDUCE ONLY" in message
    assert "ОТКЛЮЧЕНЫ" in message


def test_pilot_and_stats_messages_do_not_enable_live_trading() -> None:
    pilot_message = build_pilot_message(
        PilotPayload(status="ACTIVE", valid_sessions=2, required_sessions=5)
    )
    stats_message = build_stats_message(
        PaperStatisticsPayload(net_pnl_usd=5, closed_trades=1, win_rate=100),
        ReconciliationPayload(status="OK", discrepancy_usd=0),
    )

    assert "2 / 5" in pilot_message
    assert "не включает реальные заявки автоматически" in pilot_message
    assert "+5.00 USD" in stats_message
    assert "Reconciliation: <b>OK</b>" in stats_message


def test_owner_command_errors_are_explicit() -> None:
    assert "только владельцу" in build_owner_only_message()
    assert "OWNER_API_TOKEN" in build_owner_api_auth_message()
