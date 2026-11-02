from app.core.security import create_access_token
from httpx import AsyncClient


async def test_paper_routes_are_exposed_at_versioned_and_compatibility_paths(
    async_client: AsyncClient,
) -> None:
    token = create_access_token({"sub": "owner@localhost", "role": "owner"})
    headers = {"Authorization": f"Bearer {token}"}

    versioned = await async_client.get("/api/v1/paper/risk", headers=headers)
    compatibility = await async_client.get("/paper/risk", headers=headers)

    assert versioned.status_code == 200
    assert compatibility.status_code == 200
    assert versioned.json()["initial_capital_usd"] == 1000.0
    assert versioned.json()["daily_stop_usd"] == 100.0
    assert versioned.json()["max_drawdown_usd"] == 150.0
    assert versioned.json()["real_trading_allowed"] is False


async def test_paper_routes_reject_non_owner_tokens(async_client: AsyncClient) -> None:
    token = create_access_token({"sub": "subscriber", "role": "subscriber"})

    response = await async_client.get(
        "/api/v1/paper/risk",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
