import pytest
from sentinel_data.mock import MockMarketDataProvider, UnknownSymbolError
from sentinel_data.providers import MarketQuote


def test_market_quote_contract() -> None:
    quote = MarketQuote(symbol="BTC", price=100_000.0, source="demo", change_percent_24h=1.5)

    assert quote.symbol == "BTC"
    assert quote.source == "demo"


def test_mock_market_data_provider_returns_supported_quote() -> None:
    provider = MockMarketDataProvider()

    quote = provider.get_quote("btc")

    assert quote.symbol == "BTC"
    assert quote.source == "mock"


def test_mock_market_data_provider_rejects_unknown_symbol() -> None:
    provider = MockMarketDataProvider()

    with pytest.raises(UnknownSymbolError):
        provider.get_quote("UNKNOWN")
