from datetime import UTC, datetime

import pytest

from sentinel_agents.runtime.market_data import DEFAULT_UNIVERSE, CompositeMarketDataGateway
from sentinel_data.providers import MarketQuote as ProviderQuote


EXPECTED_V28_SYMBOLS = (
    "BTC/USD",
    "ETH/USD",
    "SOL/USD",
    "SPY",
    "QQQ",
    "IWM",
    "DIA",
    "XLK",
    "XLF",
    "XLE",
    "XLV",
    "GLD",
    "SLV",
    "GDX",
    "TLT",
    "HYG",
    "LQD",
    "EEM",
    "USO",
)


class _CryptoProvider:
    async def get_quote(self, symbol: str) -> ProviderQuote:
        return ProviderQuote(
            symbol=symbol,
            price=100.0,
            source="test_crypto",
            change_percent_24h=1.0,
        )


def test_v28_frozen_universe_is_exactly_the_activated_19_assets() -> None:
    assert tuple(instrument.symbol for instrument in DEFAULT_UNIVERSE) == EXPECTED_V28_SYMBOLS
    assert len(DEFAULT_UNIVERSE) == 19


@pytest.mark.asyncio
async def test_missing_equity_provider_is_visible_and_fails_closed_per_symbol() -> None:
    gateway = CompositeMarketDataGateway(
        crypto_provider=_CryptoProvider(),
        equity_provider=None,
    )
    batch = await gateway.fetch(
        DEFAULT_UNIVERSE,
        now=datetime(2026, 8, 24, 14, 0, tzinfo=UTC),
    )

    assert set(batch.quotes) == {"BTC/USD", "ETH/USD", "SOL/USD"}
    assert set(batch.errors) == set(EXPECTED_V28_SYMBOLS[3:])
    assert all("equity provider is not configured" in error for error in batch.errors.values())
