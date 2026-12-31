"""Regression tests for Milestone M1 backend hardening."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.core.config import Settings
from app.core.security import create_access_token, decode_token
from app.main import create_app
from app.services.paper.quotes import ConfiguredPaperQuoteProvider
from app.services.paper.risk import OrderProjection, RiskLimits, RiskState, evaluate_order
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sentinel_data.providers import MarketQuote
from sqlalchemy.exc import IntegrityError


@pytest.mark.asyncio
async def test_quote_provider_propagates_upstream_timestamp_and_reuses_instance() -> None:
    settings = Settings(environment="test", coingecko_api_key="test-key")
    provider = ConfiguredPaperQuoteProvider(settings)
    upstream_ts = datetime.now(UTC) - timedelta(seconds=120)

    fake_cg = MagicMock()
    fake_cg.get_quote = AsyncMock(
        return_value=MarketQuote(
            symbol="BTC",
            price=100_000.0,
            source="coingecko",
            change_percent_24h=1.2,
            timestamp=upstream_ts,
        )
    )
    with patch("app.services.paper.quotes.CoinGeckoProvider", return_value=fake_cg) as ctor:
        first = await provider.get_quote("btc")
        second = await provider.get_quote("eth")

    ctor.assert_called_once_with("test-key")
    assert first.market_at == upstream_ts
    assert second.market_at == upstream_ts
    assert first.received_at > first.market_at


@pytest.mark.asyncio
async def test_quote_provider_fails_closed_on_missing_or_naive_timestamp() -> None:
    settings = Settings(environment="test")
    provider = ConfiguredPaperQuoteProvider(settings)

    missing_ts = MarketQuote(symbol="BTC", price=100.0, source="coingecko", change_percent_24h=0.0)
    naive_ts = MarketQuote(
        symbol="BTC",
        price=100.0,
        source="coingecko",
        change_percent_24h=0.0,
        timestamp=datetime(2026, 1, 1, 12, 0),
    )
    fake_cg = MagicMock()
    fake_cg.get_quote = AsyncMock(side_effect=[missing_ts, naive_ts])

    with patch("app.services.paper.quotes.CoinGeckoProvider", return_value=fake_cg):
        with pytest.raises(ValueError, match="did not supply a quote timestamp"):
            await provider.get_quote("BTC")
        with pytest.raises(ValueError, match="naive quote timestamp"):
            await provider.get_quote("BTC")


def test_health_db_returns_503_without_leaking_exception() -> None:
    client = TestClient(create_app(Settings(environment="test")))
    secret_error = RuntimeError("postgresql://admin:supersecret@db.internal:5432/prod")
    with patch("app.api.v1.health.async_session", side_effect=secret_error):
        response = client.get("/health/db")

    assert response.status_code == 503
    body = response.json()
    assert body == {"status": "error", "detail": "database unavailable"}
    assert "supersecret" not in response.text


def test_health_redis_returns_503_sanitized_and_closes_client() -> None:
    client = TestClient(create_app(Settings(environment="test")))
    fake_redis = MagicMock()
    fake_redis.ping = AsyncMock(side_effect=RuntimeError("redis://:topsecret@redis.internal"))
    fake_redis.aclose = AsyncMock()

    with patch("app.api.v1.health.aioredis.Redis.from_url", return_value=fake_redis):
        response = client.get("/health/redis")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "detail": "redis unavailable"}
    assert "topsecret" not in response.text
    fake_redis.aclose.assert_awaited_once()


def test_unhandled_exception_logs_via_structlog() -> None:
    app = create_app(Settings(environment="test"))

    @app.get("/boom")
    async def boom() -> dict[str, str]:
        raise RuntimeError("kaboom")

    client = TestClient(app, raise_server_exceptions=False)
    with patch("app.core.errors.logger.exception") as log_exc:
        response = client.get("/boom")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_server_error"
    log_exc.assert_called_once()


def test_staging_and_production_secret_validation_and_algorithm() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="staging")

    with pytest.raises(ValidationError, match="min 32 chars"):
        Settings(
            environment="production",
            secret_key="too-short",
            owner_password_hash="hash",
            pilot_internal_token="tok",
        )

    with pytest.raises(ValidationError):
        Settings.model_validate({"environment": "test", "algorithm": "none"})


def test_security_tokens_use_dynamic_settings() -> None:
    s1 = Settings(environment="test", secret_key="a" * 32, algorithm="HS256")
    s2 = Settings(environment="test", secret_key="b" * 32, algorithm="HS256")
    token = create_access_token({"sub": "owner"}, settings=s1)
    assert decode_token(token, settings=s1) is not None
    assert decode_token(token, settings=s2) is None


def test_risk_position_limit_message_uses_configured_limit() -> None:
    limits = RiskLimits(
        initial_capital_usd=Decimal("2500"),
        daily_stop_usd=Decimal("100"),
        max_drawdown_usd=Decimal("200"),
        max_position_percent=Decimal("20"),
        max_open_positions=3,
    )
    state = RiskState(
        cash_usd=Decimal("2500"),
        equity_usd=Decimal("2500"),
        daily_pnl_usd=Decimal("0"),
        drawdown_usd=Decimal("0"),
        current_position_quantity=Decimal("0"),
        open_position_count=0,
        reconciliation_ok=True,
        drawdown_kill_switch=False,
    )
    projection = OrderProjection(
        side="BUY",
        quantity=Decimal("1"),
        gross_usd=Decimal("600"),
        total_cash_required_usd=Decimal("600"),
        projected_position_usd=Decimal("600"),
    )
    outcome = evaluate_order(limits=limits, state=state, projection=projection)
    assert outcome.allowed is False
    assert outcome.code == "POSITION_LIMIT"
    assert "$500.00" in outcome.reason
    assert "$200" not in outcome.reason


def test_secrets_vault_bundle_is_cached() -> None:
    from app.core import secrets

    fake_client = MagicMock()
    fake_client.secrets.kv.v2.read_secret_version.return_value = {
        "data": {"data": {"FOO": "bar", "BAZ": "qux"}}
    }
    with (
        patch.object(secrets, "_vault_enabled", True),
        patch.object(secrets, "_vault_client", fake_client),
        patch.object(secrets, "_vault_cache", None),
        patch.object(secrets, "_vault_cache_expires_at", 0.0),
    ):
        assert secrets.get_secret("FOO") == "bar"
        assert secrets.get_secret("BAZ") == "qux"
        fake_client.secrets.kv.v2.read_secret_version.assert_called_once()


def test_secrets_vault_logs_warning_on_failure(caplog: pytest.LogCaptureFixture) -> None:
    from app.core import secrets

    fake_client = MagicMock()
    fake_client.secrets.kv.v2.read_secret_version.side_effect = RuntimeError("vault down")
    with (
        patch.object(secrets, "_vault_enabled", True),
        patch.object(secrets, "_vault_client", fake_client),
        patch.object(secrets, "_vault_cache", None),
        patch.object(secrets, "_vault_cache_expires_at", 0.0),
    ):
        assert secrets.get_secret("MISSING_KEY_FOR_TEST") is None
    assert "Vault secret lookup failed" in caplog.text


@pytest.mark.asyncio
async def test_watchlist_handles_concurrent_integrity_error() -> None:
    from app.api.v1.watchlist import add_watchlist_item
    from app.models.watchlist import WatchlistItem

    existing = WatchlistItem(
        owner_subject="owner@localhost",
        symbol="BTC",
        asset_type="crypto",
        added_at=datetime.now(UTC),
    )

    class _NestedCtx:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *args: object) -> bool:
            return False

    fake_db = MagicMock()
    first_res = MagicMock()
    first_res.scalar_one_or_none.return_value = None
    second_res = MagicMock()
    second_res.scalar_one_or_none.return_value = existing
    fake_db.execute = AsyncMock(side_effect=[first_res, second_res])
    fake_db.begin_nested = MagicMock(return_value=_NestedCtx())
    fake_db.flush = AsyncMock(side_effect=IntegrityError("dup", {}, Exception("unique")))

    fake_request = MagicMock()
    response = await add_watchlist_item("btc", "owner@localhost", fake_db, fake_request)
    assert response.symbol == "BTC"


def test_rate_limiter_resolves_route_templates_before_default_bucket() -> None:
    from app.core.rate_limit import RateLimitMiddleware
    from fastapi import FastAPI

    app = FastAPI()

    @app.get("/items/{item_id}")
    async def get_item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    @app.get("/other")
    async def other() -> dict[str, str]:
        return {"ok": "true"}

    app.add_middleware(RateLimitMiddleware, default_limit=(1, 60))
    client = TestClient(app)

    assert client.get("/items/1").status_code == 200
    assert client.get("/items/2").status_code == 429
    # Unrelated route must not share the /items/{item_id} or 'unmatched' bucket.
    assert client.get("/other").status_code == 200
    # Unknown 404 paths share the bounded 'unmatched' bucket.
    assert client.get("/missing-a").status_code == 404
    assert client.get("/missing-b").status_code == 429


def test_trusted_proxy_cidrs_accepts_json_and_csv_and_validates() -> None:
    s_json = Settings.model_validate(
        {"environment": "test", "TRUSTED_PROXY_CIDRS": '["172.16.0.0/12", "10.0.0.0/8"]'}
    )
    assert s_json.trusted_proxy_cidrs == ["172.16.0.0/12", "10.0.0.0/8"]

    s_csv = Settings.model_validate(
        {"environment": "test", "TRUSTED_PROXY_CIDRS": "172.16.0.0/12, 192.168.0.0/16"}
    )
    assert s_csv.trusted_proxy_cidrs == ["172.16.0.0/12", "192.168.0.0/16"]

    s_blank = Settings.model_validate({"environment": "test", "TRUSTED_PROXY_CIDRS": "   "})
    assert s_blank.trusted_proxy_cidrs == []

    with pytest.raises(ValidationError):
        Settings.model_validate({"environment": "test", "TRUSTED_PROXY_CIDRS": "not-a-cidr"})


def test_health_redis_and_ready_return_503_on_malformed_redis_url() -> None:
    app = create_app(Settings(environment="test", redis_url="invalid://localhost:6379/0"))
    client = TestClient(app)

    redis_resp = client.get("/api/v1/health/redis")
    assert redis_resp.status_code == 503
    assert redis_resp.json() == {"status": "error", "detail": "redis unavailable"}

    ready_resp = client.get("/api/v1/health/ready")
    assert ready_resp.status_code == 503
    assert ready_resp.json()["redis"] == "unavailable"


def test_analyze_supports_slash_symbols_in_canonical_universe() -> None:
    app = create_app(Settings(environment="test"))
    client = TestClient(app)

    xau = client.get("/api/v1/analyze/XAU/USD")
    assert xau.status_code == 200
    assert xau.json()["symbol"] == "XAU/USD"

    eur = client.get("/api/v1/analyze/EUR%2FUSD")
    assert eur.status_code == 200
    assert eur.json()["symbol"] == "EUR/USD"

    nvda = client.get("/api/v1/analyze/NVDA")
    assert nvda.status_code == 200
    assert nvda.json()["symbol"] == "NVDA"

    unknown = client.get("/api/v1/analyze/DOESNOTEXIST")
    assert unknown.status_code == 404
