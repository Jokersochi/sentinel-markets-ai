from datetime import UTC, datetime

import pytest
from app.api.v1.router import api_router
from app.services.paper_stats import _build_strategy_status


def test_paper_status_marks_open_position_to_latest_executable_price() -> None:
    state = {
        "starting_equity": 1000.0,
        "cash": 899.9,
        "realized_pnl": 0.0,
        "fees": 0.1,
        "peak_equity": 1000.0,
        "positions": {
            "BTC/USD": {
                "symbol": "BTC/USD",
                "side": "long",
                "quantity": 1.0,
                "entry_price": 100.0,
                "notional": 100.0,
            }
        },
    }
    status = _build_strategy_status(
        version="v2.1",
        updated_at=datetime(2026, 8, 15, tzinfo=UTC),
        state=state,
        latest_prices={"BTC/USD": (110.0, 110.1)},
    )
    assert status.equity == pytest.approx(1009.9)
    assert status.return_pct == pytest.approx(0.99)
    assert status.open_positions == 1


def test_paper_status_route_is_registered() -> None:
    registered = {str(getattr(route, "path", "")) for route in api_router.routes}
    details = [
        f"{type(route).__module__}.{type(route).__qualname__}" for route in api_router.routes
    ]
    assert "/paper/status" in registered, (
        f"Registered API paths: {sorted(registered)}; classes: {details}"
    )
