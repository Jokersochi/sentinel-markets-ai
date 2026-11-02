"""Tests for sentinel_data package initialization."""

import sentinel_data


def test_all_exports_match_modules() -> None:
    expected = {
        "CoinGeckoProvider",
        "FinnhubProvider",
        "MarketSnapshot",
        "NormalizedMarketSnapshotProvider",
        "TwelveDataProvider",
        "MockMarketDataProvider",
        "MockNewsProvider",
        "MockMacroProvider",
        "structural_quality",
    }
    assert set(sentinel_data.__all__) == expected


def test_all_exports_are_importable() -> None:
    for name in sentinel_data.__all__:
        assert hasattr(sentinel_data, name)
