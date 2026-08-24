from sentinel_agents.runtime.market_data import DEFAULT_UNIVERSE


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


def test_v28_frozen_universe_is_exactly_the_activated_19_assets() -> None:
    assert tuple(instrument.symbol for instrument in DEFAULT_UNIVERSE) == EXPECTED_V28_SYMBOLS
    assert len(DEFAULT_UNIVERSE) == 19
