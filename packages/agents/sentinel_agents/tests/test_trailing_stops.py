from datetime import UTC, datetime
from pathlib import Path

import pytest
from sentinel_agents.lab import (
    AssetClass,
    MarketFeatures,
    MarketQuote,
    PaperAccount,
    PaperTradingEngine,
    Position,
    Regime,
    Side,
    SQLiteLedger,
)
from sentinel_agents.runtime.trailing import trailing_stop_adjustment

NOW = datetime(2026, 8, 15, 18, 7, tzinfo=UTC)


def _position(
    *,
    side: Side = Side.LONG,
    entry_regime: str | None = Regime.TREND.value,
) -> Position:
    return Position(
        symbol="BTC/USD",
        side=side,
        quantity=10.0,
        entry_price=100.0,
        stop_price=99.0 if side is Side.LONG else 101.0,
        notional=1000.0,
        opened_at=NOW,
        entry_fee=1.0,
        initial_stop_price=99.0 if side is Side.LONG else 101.0,
        initial_risk_at_stop=10.0,
        entry_reason="test",
        entry_regime=entry_regime,
    )


def _quote(*, bid: float, ask: float) -> MarketQuote:
    return MarketQuote(
        symbol="BTC/USD",
        asset_class=AssetClass.CRYPTO,
        timestamp=NOW,
        bid=bid,
        ask=ask,
        market_open=True,
        last_trade_timestamp=NOW,
    )


def test_trend_position_moves_to_break_even_after_one_r() -> None:
    account = PaperAccount(version="v2.1")
    position = _position()
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.TREND, atr_pct=0.01)

    adjustment = trailing_stop_adjustment(
        account=account,
        position=position,
        quote=_quote(bid=101.0, ask=101.05),
        feature=feature,
    )

    assert adjustment is not None
    assert adjustment.new_stop == pytest.approx(100.0)
    assert adjustment.reason == "break_even_after_1r"
    assert adjustment.r_multiple == pytest.approx(1.0)


def test_trend_position_uses_atr_trail_after_one_and_half_r() -> None:
    account = PaperAccount(version="v2.2")
    position = _position(entry_regime=None)
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.TREND, atr_pct=0.005)

    adjustment = trailing_stop_adjustment(
        account=account,
        position=position,
        quote=_quote(bid=102.0, ask=102.05),
        feature=feature,
    )

    assert adjustment is not None
    assert adjustment.reason == "atr_trail_after_1_5r"
    assert adjustment.r_multiple == pytest.approx(2.0)
    assert adjustment.new_stop == pytest.approx(100.98)


def test_short_trend_stop_only_tightens_downward() -> None:
    account = PaperAccount(version="v2.5")
    position = _position(side=Side.SHORT)
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.TREND, atr_pct=0.005)

    adjustment = trailing_stop_adjustment(
        account=account,
        position=position,
        quote=_quote(bid=97.95, ask=98.0),
        feature=feature,
    )

    assert adjustment is not None
    assert adjustment.new_stop == pytest.approx(98.98)
    assert adjustment.new_stop < position.stop_price


def test_range_and_legacy_balanced_positions_do_not_get_trailing() -> None:
    range_account = PaperAccount(version="v2.3")
    legacy_balanced = PaperAccount(version="v2.1")
    feature = MarketFeatures(symbol="BTC/USD", regime=Regime.RANGE, atr_pct=0.005)

    assert (
        trailing_stop_adjustment(
            account=range_account,
            position=_position(entry_regime=Regime.RANGE.value),
            quote=_quote(bid=102.0, ask=102.05),
            feature=feature,
        )
        is None
    )
    assert (
        trailing_stop_adjustment(
            account=legacy_balanced,
            position=_position(entry_regime=None),
            quote=_quote(bid=102.0, ask=102.05),
            feature=feature,
        )
        is None
    )


def test_engine_stop_tightening_is_monotonic_and_audited(tmp_path: Path) -> None:
    ledger = SQLiteLedger(tmp_path / "trailing.sqlite3")
    engine = PaperTradingEngine(ledger)
    account = PaperAccount(version="v2.2", positions={"BTC/USD": _position()})

    changed = engine.tighten_stop(
        account=account,
        symbol="BTC/USD",
        new_stop=100.0,
        now=NOW,
        reason="break_even_after_1r",
        r_multiple=1.0,
    )
    not_changed = engine.tighten_stop(
        account=account,
        symbol="BTC/USD",
        new_stop=99.5,
        now=NOW,
        reason="should_not_loosen",
        r_multiple=1.1,
    )

    assert changed
    assert not not_changed
    assert account.positions["BTC/USD"].stop_price == pytest.approx(100.0)
    latest = ledger.latest_record()
    assert latest is not None
    assert latest.event_type == "STOP_TIGHTENED"
