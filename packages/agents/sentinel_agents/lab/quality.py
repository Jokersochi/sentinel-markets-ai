from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .models import AssetClass, DataState, MarketQuote


@dataclass(frozen=True, slots=True)
class QualityResult:
    state: DataState
    reason: str

    @property
    def tradable(self) -> bool:
        return self.state is DataState.OK


@dataclass(frozen=True, slots=True)
class DataQualityPolicy:
    crypto_quote_max_age_seconds: int = 300
    crypto_trade_max_age_seconds: int = 600
    etf_quote_max_age_seconds: int = 120
    default_max_spread_pct: float = 0.0015
    max_top_book_fraction: float = 0.20

    def check_new_entry(
        self,
        quote: MarketQuote,
        now: datetime,
        *,
        max_spread_pct: float | None = None,
        required_quantity: float | None = None,
        side_is_buy: bool = True,
    ) -> QualityResult:
        if quote.bid <= 0 or quote.ask <= 0 or quote.ask < quote.bid:
            return QualityResult(DataState.BLOCKED, "invalid_bid_ask")

        spread_limit = max_spread_pct or self.default_max_spread_pct
        if quote.spread_pct > spread_limit:
            return QualityResult(DataState.BLOCKED, "spread_too_wide")

        if quote.asset_class is AssetClass.CRYPTO:
            if quote.age_seconds(now) > self.crypto_quote_max_age_seconds:
                return QualityResult(DataState.BLOCKED, "stale_crypto_quote")
            trade_age = quote.trade_age_seconds(now)
            if trade_age is None or trade_age > self.crypto_trade_max_age_seconds:
                return QualityResult(DataState.BLOCKED, "stale_crypto_trade")
        else:
            if not quote.market_open:
                return QualityResult(DataState.BLOCKED, "market_closed")
            if quote.age_seconds(now) > self.etf_quote_max_age_seconds:
                return QualityResult(DataState.BLOCKED, "stale_etf_quote")

        if required_quantity is not None:
            book_size = quote.ask_size if side_is_buy else quote.bid_size
            if book_size is None:
                return QualityResult(DataState.BLOCKED, "missing_top_book_liquidity")
            if required_quantity > book_size * self.max_top_book_fraction:
                return QualityResult(DataState.BLOCKED, "insufficient_top_book_liquidity")

        return QualityResult(DataState.OK, "ok")

    def check_existing_position(self, quote: MarketQuote, now: datetime) -> QualityResult:
        max_age = (
            self.crypto_quote_max_age_seconds
            if quote.asset_class is AssetClass.CRYPTO
            else self.etf_quote_max_age_seconds
        )
        if quote.age_seconds(now) > max_age:
            return QualityResult(DataState.DEGRADED, "stale_position_quote")
        if quote.asset_class is AssetClass.ETF and not quote.market_open:
            return QualityResult(DataState.DEGRADED, "position_market_closed")
        if quote.bid <= 0 or quote.ask <= 0 or quote.ask < quote.bid:
            return QualityResult(DataState.DEGRADED, "invalid_position_quote")
        return QualityResult(DataState.OK, "ok")
