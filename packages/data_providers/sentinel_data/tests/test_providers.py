from sentinel_data.providers import MarketQuote


def test_market_quote_contract() -> None:
    quote = MarketQuote(symbol="BTC", price=100_000.0, source="demo")

    assert quote.symbol == "BTC"
    assert quote.source == "demo"
