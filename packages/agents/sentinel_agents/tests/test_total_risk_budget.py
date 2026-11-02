from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sentinel_agents.lab import PaperAccount, Position, RiskEngine, Side
from sentinel_agents.lab.strategies import SPECS

NOW = datetime(2026, 8, 27, 17, 0, tzinfo=UTC)


def _position(*, symbol: str, initial_risk: float) -> Position:
    entry_price = 100.0
    quantity = 1.0
    stop_price = entry_price - initial_risk
    return Position(
        symbol=symbol,
        side=Side.LONG,
        quantity=quantity,
        entry_price=entry_price,
        stop_price=stop_price,
        notional=100.0,
        opened_at=NOW,
        entry_fee=0.1,
        initial_stop_price=stop_price,
        initial_risk_at_stop=initial_risk,
    )


def test_size_position_respects_remaining_portfolio_stop_risk() -> None:
    account = PaperAccount(version="v2.8", cash=900.0)
    account.positions["BTC/USD"] = _position(symbol="BTC/USD", initial_risk=8.0)

    sizing = RiskEngine().size_position(
        account=account,
        limits=SPECS["v2.8"].limits,
        stop_distance_pct=0.01,
        requested_risk_fraction=0.004,
        requested_notional_fraction=0.25,
    )

    # v2.8 max_total_risk is 1% of $1,000 equity. With $8 already at stop,
    # only $2 of additional stop risk can be admitted.
    assert sizing.risk_at_stop == pytest.approx(2.0)
    assert sizing.notional == pytest.approx(200.0)


def test_size_position_returns_zero_when_total_risk_budget_is_full() -> None:
    account = PaperAccount(version="v2.8", cash=900.0)
    account.positions["BTC/USD"] = _position(symbol="BTC/USD", initial_risk=10.0)

    sizing = RiskEngine().size_position(
        account=account,
        limits=SPECS["v2.8"].limits,
        stop_distance_pct=0.01,
        requested_risk_fraction=0.004,
        requested_notional_fraction=0.25,
    )

    assert sizing.notional == 0.0
    assert sizing.risk_at_stop == 0.0


def test_current_stop_risk_falls_back_to_entry_stop_distance() -> None:
    account = PaperAccount(version="v2.8")
    position = _position(symbol="BTC/USD", initial_risk=1.0)
    position.initial_risk_at_stop = None
    position.entry_price = 100.0
    position.stop_price = 98.0
    position.quantity = 1.5
    account.positions[position.symbol] = position

    assert RiskEngine.current_stop_risk(account) == pytest.approx(3.0)
