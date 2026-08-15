from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sentinel_agents.lab import AssetClass, MarketQuote


@dataclass(frozen=True, slots=True)
class RuntimeInstrument:
    symbol: str
    provider_symbol: str
    asset_class: AssetClass


@dataclass(frozen=True, slots=True)
class MarketObservation:
    captured_at: datetime
    symbol: str
    asset_class: AssetClass
    bid: float
    ask: float
    source: str
    change_percent_24h: float
    market_open: bool
    synthetic_spread_bps: float

    @property
    def midpoint(self) -> float:
        return (self.bid + self.ask) / 2.0

    def to_market_quote(self) -> MarketQuote:
        return MarketQuote(
            symbol=self.symbol,
            asset_class=self.asset_class,
            timestamp=self.captured_at,
            bid=self.bid,
            ask=self.ask,
            market_open=self.market_open,
            last_trade_timestamp=self.captured_at,
        )


@dataclass(frozen=True, slots=True)
class MarketDataBatch:
    quotes: dict[str, MarketQuote]
    observations: tuple[MarketObservation, ...]
    errors: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RuntimeRunSummary:
    started_at: datetime
    finished_at: datetime
    status: str
    universe_size: int
    tradable_quotes: int
    decisions: dict[str, str]
    errors: dict[str, str]
