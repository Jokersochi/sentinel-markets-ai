"""Edge case tests for data providers."""

import pytest
from sentinel_data.mock import MockMarketDataProvider, MockNewsProvider, UnknownSymbolError


def test_empty_symbol_raises_error() -> None:
    provider = MockMarketDataProvider()
    with pytest.raises(UnknownSymbolError):
        provider.get_quote("")


def test_none_symbol_raises_error() -> None:
    provider = MockMarketDataProvider()
    with pytest.raises((UnknownSymbolError, AttributeError)):
        provider.get_quote(None)  # type: ignore[arg-type]


def test_news_provider_always_returns_list() -> None:
    provider = MockNewsProvider()
    headlines = provider.get_headlines()
    assert isinstance(headlines, list)
    assert len(headlines) > 0
    for item in headlines:
        assert item.title
        assert item.source


def test_unknown_symbol_error_message() -> None:
    try:
        MockMarketDataProvider().get_quote("INVALID_SYMBOL")
    except UnknownSymbolError as exc:
        assert "INVALID_SYMBOL" in str(exc)
