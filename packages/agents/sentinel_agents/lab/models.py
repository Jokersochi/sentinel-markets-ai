from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class AssetClass(StrEnum):
    CRYPTO = "crypto"
    ETF = "etf"


class Side(StrEnum):
    LONG = "long"
    SHORT = "short"


class Action(StrEnum):
    HOLD = "hold"
    OPEN = "open"
    CLOSE = "close"


class Regime(StrEnum):
    TREND = "trend"
    RANGE = "range"
    VOL_BREAKOUT = "vol_breakout"
    STRESS = "stress"
    MIXED = "mixed"


class DataState(StrEnum):
    OK = "ok"
    DEGRADED = "data_degraded"
    BLOCKED = "blocked"


@dataclass(frozen=True, slots=True)
class MarketQuote:
    symbol: str
    asset_class: AssetClass
    timestamp: datetime
    bid: float
    ask: float
    bid_size: float | None = None
    ask_size: float | None = None
    market_open: bool = True
    last_trade_timestamp: datetime | None = None

    @property
    def midpoint(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread_pct(self) -> float:
        if self.midpoint <= 0:
            return float("inf")
        return (self.ask - self.bid) / self.midpoint

    def age_seconds(self, now: datetime) -> float:
        return max(0.0, (now - self.timestamp).total_seconds())

    def trade_age_seconds(self, now: datetime) -> float | None:
        if self.last_trade_timestamp is None:
            return None
        return max(0.0, (now - self.last_trade_timestamp).total_seconds())


@dataclass(frozen=True, slots=True)
class MarketFeatures:
    symbol: str
    regime: Regime
    score: float = 0.0
    trend_score: float = 0.0
    mean_reversion_score: float = 0.0
    breakout_score: float = 0.0
    relative_strength: float = 0.0
    realized_vol: float | None = None
    atr_pct: float | None = None
    adx: float | None = None
    z_score: float | None = None
    rsi: float | None = None
    rank: int | None = None
    rank_count: int | None = None
    correlation: float | None = None
    pair_z_score: float | None = None
    absolute_trend_positive: bool = False
    absolute_trend_negative: bool = False
    confirmations: int = 0
    feature_flags: Mapping[str, bool] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StrategyDecision:
    version: str
    action: Action
    symbol: str | None = None
    side: Side | None = None
    score: float = 0.0
    reason: str = ""
    stop_distance_pct: float | None = None
    risk_fraction: float | None = None
    notional_fraction: float | None = None
    pair_symbol: str | None = None
    pair_side: Side | None = None


@dataclass(frozen=True, slots=True)
class RiskLimits:
    normal_risk: float
    hard_risk: float
    max_notional: float
    max_gross: float
    max_total_risk: float
    daily_stop: float
    weekly_stop: float
    max_drawdown: float


@dataclass(slots=True)
class Position:
    symbol: str
    side: Side
    quantity: float
    entry_price: float
    stop_price: float
    notional: float
    opened_at: datetime
    entry_fee: float
    pair_id: str | None = None
    initial_stop_price: float | None = None
    initial_risk_at_stop: float | None = None
    entry_reason: str | None = None
    entry_regime: str | None = None


@dataclass(slots=True)
class PaperAccount:
    version: str
    starting_equity: float = 1000.0
    cash: float = 1000.0
    realized_pnl: float = 0.0
    fees: float = 0.0
    peak_equity: float = 1000.0
    positions: dict[str, Position] = field(default_factory=dict)
    risk_day: str | None = None
    day_start_equity: float | None = None
    risk_week: str | None = None
    week_start_equity: float | None = None
    protection_state: str | None = None
    reentry_cooldown_until: dict[str, datetime] = field(default_factory=dict)

    def gross_exposure(self) -> float:
        return sum(position.notional for position in self.positions.values())

    def equity(self, quotes: Mapping[str, MarketQuote] | None = None) -> float:
        value = self.cash
        if quotes is not None:
            for symbol, position in self.positions.items():
                quote = quotes.get(symbol)
                if quote is None:
                    value += position.notional
                    continue
                exit_price = quote.bid if position.side is Side.LONG else quote.ask
                direction = 1.0 if position.side is Side.LONG else -1.0
                value += position.notional + direction * position.quantity * (
                    exit_price - position.entry_price
                )
        else:
            value += self.gross_exposure()
        return value

    def drawdown(self, quotes: Mapping[str, MarketQuote] | None = None) -> float:
        current = self.equity(quotes)
        if self.peak_equity <= 0:
            return 0.0
        return max(0.0, (self.peak_equity - current) / self.peak_equity)


@dataclass(frozen=True, slots=True)
class Fill:
    version: str
    symbol: str
    side: Side
    quantity: float
    price: float
    notional: float
    fee: float
    timestamp: datetime
    action: Action
    realized_pnl: float = 0.0


def utc_now() -> datetime:
    return datetime.now(tz=UTC)
