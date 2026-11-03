from datetime import UTC, datetime

import pytest
from app.core.config import Settings
from app.main import create_app
from app.services.paper_stats import _build_strategy_status
from fastapi.testclient import TestClient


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
    client = TestClient(create_app(Settings(environment="test")))
    for path in ("/paper/status", "/api/v1/paper/status"):
        response = client.get(path)
        assert response.status_code == 401, f"{path} returned {response.status_code}"
