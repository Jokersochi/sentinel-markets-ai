from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import datetime, time
from typing import Protocol
from zoneinfo import ZoneInfo

from sentinel_data.providers import MarketQuote as ProviderQuote

from sentinel_agents.lab import AssetClass, MarketQuote

from .models import MarketDataBatch, MarketObservation, RuntimeInstrument


class AsyncQuoteProvider(Protocol):
    async def get_quote(self, symbol: str) -> ProviderQuote: ...


class MarketDataGateway(Protocol):
    async def fetch(
        self, instruments: Sequence[RuntimeInstrument], *, now: datetime
    ) -> MarketDataBatch: ...


class CompositeMarketDataGateway:
    def __init__(
        self,
        *,
        crypto_provider: AsyncQuoteProvider,
        equity_provider: AsyncQuoteProvider | None = None,
        crypto_spread_bps: float = 5.0,
        equity_spread_bps: float = 3.0,
    ) -> None:
        self.crypto_provider = crypto_provider
        self.equity_provider = equity_provider
        self.crypto_spread_bps = crypto_spread_bps
        self.equity_spread_bps = equity_spread_bps

    async def fetch(
        self, instruments: Sequence[RuntimeInstrument], *, now: datetime
    ) -> MarketDataBatch:
        results = await asyncio.gather(
            *(self._fetch_one(instrument, now=now) for instrument in instruments),
            return_exceptions=True,
        )
        quotes: dict[str, MarketQuote] = {}
        observations: list[MarketObservation] = []
        errors: dict[str, str] = {}
        for instrument, result in zip(instruments, results, strict=True):
            if isinstance(result, BaseException):
                errors[instrument.symbol] = f"{type(result).__name__}: {result}"
                continue
            quote, observation = result
            quotes[instrument.symbol] = quote
            observations.append(observation)
        return MarketDataBatch(quotes=quotes, observations=tuple(observations), errors=errors)

    async def _fetch_one(
        self, instrument: RuntimeInstrument, *, now: datetime
    ) -> tuple[MarketQuote, MarketObservation]:
        if instrument.asset_class is AssetClass.CRYPTO:
            provider = self.crypto_provider
            spread_bps = self.crypto_spread_bps
            market_open = True
        else:
            if self.equity_provider is None:
                raise RuntimeError("equity provider is not configured")
            provider = self.equity_provider
            spread_bps = self.equity_spread_bps
            market_open = is_us_regular_session(now)
        provider_quote = await provider.get_quote(instrument.provider_symbol)
        return normalize_provider_quote(
            provider_quote,
            instrument=instrument,
            now=now,
            spread_bps=spread_bps,
            market_open=market_open,
        )


def normalize_provider_quote(
    provider_quote: ProviderQuote,
    *,
    instrument: RuntimeInstrument,
    now: datetime,
    spread_bps: float,
    market_open: bool,
) -> tuple[MarketQuote, MarketObservation]:
    if provider_quote.price <= 0:
        raise ValueError(f"invalid provider price for {instrument.symbol}")
    if spread_bps < 0:
        raise ValueError("synthetic spread must be non-negative")
    if provider_quote.bid is not None or provider_quote.ask is not None:
        if provider_quote.bid is None or provider_quote.ask is None:
            raise ValueError(f"incomplete provider bid/ask for {instrument.symbol}")
        bid = provider_quote.bid
        ask = provider_quote.ask
        if bid <= 0 or ask <= 0 or ask < bid:
            raise ValueError(f"invalid provider bid/ask for {instrument.symbol}")
        midpoint = (bid + ask) / 2.0
        observation_spread_bps = (ask - bid) / midpoint * 10_000.0
    else:
        half_spread = provider_quote.price * spread_bps / 20_000.0
        bid = provider_quote.price - half_spread
        ask = provider_quote.price + half_spread
        observation_spread_bps = spread_bps
    quote = MarketQuote(
        symbol=instrument.symbol,
        asset_class=instrument.asset_class,
        timestamp=provider_quote.timestamp or now,
        bid=bid,
        ask=ask,
        bid_size=provider_quote.bid_size,
        ask_size=provider_quote.ask_size,
        market_open=market_open,
        last_trade_timestamp=provider_quote.last_trade_timestamp,
    )
    observation = MarketObservation(
        captured_at=now,
        symbol=instrument.symbol,
        asset_class=instrument.asset_class,
        bid=bid,
        ask=ask,
        source=provider_quote.source,
        change_percent_24h=provider_quote.change_percent_24h,
        market_open=market_open,
        synthetic_spread_bps=observation_spread_bps,
    )
    return quote, observation


def is_us_regular_session(now: datetime) -> bool:
    local = now.astimezone(ZoneInfo("America/New_York"))
    if local.weekday() >= 5:
        return False
    clock = local.timetz().replace(tzinfo=None)
    return time(9, 30) <= clock < time(16, 0)


# Frozen v2.8 universe activated 2026-08-15 04:18 UTC.
# Do not add or remove symbols from this tuple retroactively; a changed universe
# must start as a separately activated experiment (candidate v2.9 or later).
DEFAULT_UNIVERSE: tuple[RuntimeInstrument, ...] = (
    RuntimeInstrument("BTC/USD", "BTC", AssetClass.CRYPTO),
    RuntimeInstrument("ETH/USD", "ETH", AssetClass.CRYPTO),
    RuntimeInstrument("SOL/USD", "SOL", AssetClass.CRYPTO),
    RuntimeInstrument("SPY", "SPY", AssetClass.ETF),
    RuntimeInstrument("QQQ", "QQQ", AssetClass.ETF),
    RuntimeInstrument("IWM", "IWM", AssetClass.ETF),
    RuntimeInstrument("DIA", "DIA", AssetClass.ETF),
    RuntimeInstrument("XLK", "XLK", AssetClass.ETF),
    RuntimeInstrument("XLF", "XLF", AssetClass.ETF),
    RuntimeInstrument("XLE", "XLE", AssetClass.ETF),
    RuntimeInstrument("XLV", "XLV", AssetClass.ETF),
    RuntimeInstrument("GLD", "GLD", AssetClass.ETF),
    RuntimeInstrument("SLV", "SLV", AssetClass.ETF),
    RuntimeInstrument("GDX", "GDX", AssetClass.ETF),
    RuntimeInstrument("TLT", "TLT", AssetClass.ETF),
    RuntimeInstrument("HYG", "HYG", AssetClass.ETF),
    RuntimeInstrument("LQD", "LQD", AssetClass.ETF),
    RuntimeInstrument("EEM", "EEM", AssetClass.ETF),
    RuntimeInstrument("USO", "USO", AssetClass.ETF),
)


# Forward-only v2.9 expanded-crypto experiment. DEFAULT_UNIVERSE above remains
# immutable so v2-v2.8 can continue to be evaluated on their original 19 assets.
V29_ADDITIONAL_CRYPTO: tuple[RuntimeInstrument, ...] = (
    RuntimeInstrument("LINK/USD", "LINK", AssetClass.CRYPTO),
    RuntimeInstrument("AVAX/USD", "AVAX", AssetClass.CRYPTO),
    RuntimeInstrument("XRP/USD", "XRP", AssetClass.CRYPTO),
    RuntimeInstrument("ADA/USD", "ADA", AssetClass.CRYPTO),
    RuntimeInstrument("DOGE/USD", "DOGE", AssetClass.CRYPTO),
    RuntimeInstrument("LTC/USD", "LTC", AssetClass.CRYPTO),
    RuntimeInstrument("BCH/USD", "BCH", AssetClass.CRYPTO),
    RuntimeInstrument("DOT/USD", "DOT", AssetClass.CRYPTO),
)

V29_CRYPTO_SYMBOLS = frozenset(
    instrument.symbol
    for instrument in (*DEFAULT_UNIVERSE, *V29_ADDITIONAL_CRYPTO)
    if instrument.asset_class is AssetClass.CRYPTO
)

V29_UNIVERSE: tuple[RuntimeInstrument, ...] = (*DEFAULT_UNIVERSE, *V29_ADDITIONAL_CRYPTO)
