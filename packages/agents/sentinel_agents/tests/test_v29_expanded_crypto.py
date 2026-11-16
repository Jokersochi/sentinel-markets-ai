from datetime import UTC, datetime
from typing import Any, cast

from sentinel_agents.lab import Action, AssetClass, MarketFeatures, MarketQuote, Regime
from sentinel_agents.runtime.market_data import (
    DEFAULT_UNIVERSE,
    FORWARD_ADDITIONAL_ETFS,
    FROZEN_V28_UNIVERSE,
    V29_ADDITIONAL_CRYPTO,
    V29_CRYPTO_SYMBOLS,
    V29_UNIVERSE,
)
from sentinel_agents.runtime.runner import PaperRuntime
from sentinel_agents.runtime.v29 import V29_MAX_POSITIONS, next_expanded_crypto_decision
from sentinel_data.coingecko import CoinGeckoProvider
from sentinel_data.kraken_topbook import KrakenExecutableCryptoProvider

NOW = datetime(2026, 10, 2, 8, 0, tzinfo=UTC)


def _quote(symbol: str, *, bid: float = 100.0, ask: float = 100.02) -> MarketQuote:
    return MarketQuote(
        symbol=symbol,
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=bid,
        ask=ask,
        bid_size=1000.0,
        ask_size=1000.0,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_forward_universe_expands_without_mutating_historical_v28_tuple() -> None:
    assert len(FROZEN_V28_UNIVERSE) == 19
    assert len(V29_ADDITIONAL_CRYPTO) == 8
    assert len(FORWARD_ADDITIONAL_ETFS) == 12
    assert len(DEFAULT_UNIVERSE) == 39
    assert len(V29_UNIVERSE) == 39
    assert len({instrument.symbol for instrument in DEFAULT_UNIVERSE}) == len(DEFAULT_UNIVERSE)
    assert {
        "LINK/USD",
        "AVAX/USD",
        "XRP/USD",
        "ADA/USD",
        "DOGE/USD",
        "LTC/USD",
        "BCH/USD",
        "DOT/USD",
    }.issubset(V29_CRYPTO_SYMBOLS)
    assert {
        "UUP",
        "FXE",
        "FXY",
        "SMH",
        "XBI",
        "KRE",
        "VNQ",
        "XLI",
        "XLP",
        "XLY",
        "XLB",
        "XLU",
    }.issubset({instrument.symbol for instrument in DEFAULT_UNIVERSE})


def test_v29_opens_cost_covered_expanded_crypto_candidate() -> None:
    feature = MarketFeatures(
        symbol="LINK/USD",
        regime=Regime.TREND,
        trend_score=0.70,
        atr_pct=0.02,
        adx=30.0,
        confirmations=2,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    decision = next_expanded_crypto_decision(
        [feature],
        {"LINK/USD": _quote("LINK/USD")},
        held_symbols=set(),
        commission_rate=0.001,
    )
    assert decision.action is Action.OPEN
    assert decision.version == "v2.9"
    assert decision.symbol == "LINK/USD"
    assert decision.reason.startswith("expanded_crypto_trend_")


def test_v29_skips_held_symbols_and_respects_position_cap() -> None:
    feature = MarketFeatures(
        symbol="AVAX/USD",
        regime=Regime.RANGE,
        mean_reversion_score=0.70,
        z_score=1.2,
        atr_pct=0.02,
        adx=18.0,
        feature_flags={"reliable": True},
    )
    held = {"AVAX/USD"}
    decision = next_expanded_crypto_decision(
        [feature],
        {"AVAX/USD": _quote("AVAX/USD")},
        held_symbols=held,
        commission_rate=0.001,
    )
    assert decision.action is Action.HOLD

    at_capacity = {f"asset-{index}" for index in range(V29_MAX_POSITIONS)}
    decision = next_expanded_crypto_decision(
        [feature],
        {"AVAX/USD": _quote("AVAX/USD")},
        held_symbols=at_capacity,
        commission_rate=0.001,
    )
    assert decision.action is Action.HOLD
    assert decision.reason == "expanded_crypto_max_positions"


def test_provider_maps_cover_every_crypto_instrument() -> None:
    for instrument in V29_UNIVERSE:
        if instrument.asset_class is not AssetClass.CRYPTO:
            continue
        assert CoinGeckoProvider._coin_id(instrument.provider_symbol)
        assert KrakenExecutableCryptoProvider._pair(instrument.provider_symbol)


def test_forward_strategies_can_use_expanded_crypto_assets() -> None:
    legacy = MarketFeatures(
        symbol="SOL/USD",
        regime=Regime.TREND,
        score=0.70,
        trend_score=0.70,
        atr_pct=0.02,
        adx=30.0,
        confirmations=2,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    expanded = MarketFeatures(
        symbol="LINK/USD",
        regime=Regime.TREND,
        score=0.99,
        trend_score=0.99,
        atr_pct=0.02,
        adx=35.0,
        confirmations=3,
        absolute_trend_positive=True,
        feature_flags={"reliable": True},
    )
    runtime = PaperRuntime(
        ledger=cast(Any, None),
        store=cast(Any, None),
        gateway=cast(Any, None),
        instruments=V29_UNIVERSE,
    )
    decisions = runtime._decisions(
        {"SOL/USD": legacy, "LINK/USD": expanded},
        {"SOL/USD": _quote("SOL/USD"), "LINK/USD": _quote("LINK/USD")},
        {"SOL/USD": [], "LINK/USD": []},
        NOW,
        v28_held_symbols=set(),
        v29_held_symbols=set(),
    )
    assert decisions["v2.1"].symbol == "LINK/USD"
    assert decisions["v2.2"].symbol == "LINK/USD"
    assert decisions["v2.9"].action is Action.HOLD
    assert decisions["v2.9"].reason == "retired_after_max_drawdown"
