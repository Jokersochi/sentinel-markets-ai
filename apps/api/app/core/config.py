"""Application settings."""

import ipaddress
import json
from decimal import Decimal
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, PositiveInt, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__
from app.core.secrets import get_secret

AppEnvironment = Literal["local", "test", "development", "staging", "production"]
TradingMode = Literal["paper"]
JwtAlgorithm = Literal["HS256", "HS384", "HS512"]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables with Vault fallback."""

    name: str = Field(default="Sentinel Markets AI", validation_alias="APP_NAME")
    environment: AppEnvironment = Field(default="local", validation_alias="APP_ENV")
    debug: bool = Field(default=False, validation_alias="APP_DEBUG")
    version: str = Field(default=__version__, validation_alias="APP_VERSION")
    database_url: str = Field(
        default="postgresql://sentinel:sentinel@localhost:5432/sentinel_markets",
        validation_alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", validation_alias="REDIS_URL")
    secret_key: str = Field(
        default="change-me-in-production-with-32-bytes-minimum",
        validation_alias="SECRET_KEY",
    )
    algorithm: JwtAlgorithm = Field(default="HS256", validation_alias="ALGORITHM")
    owner_email: str = Field(default="owner@localhost", validation_alias="OWNER_EMAIL")
    paper_owner_id: str = Field(default="owner@localhost", validation_alias="PAPER_OWNER_ID")
    owner_password_hash: str | None = Field(default=None, validation_alias="OWNER_PASSWORD_HASH")
    pilot_internal_token: str | None = Field(default=None, validation_alias="PILOT_INTERNAL_TOKEN")
    pilot_heartbeat_ttl_seconds: PositiveInt = Field(
        default=180, validation_alias="PILOT_HEARTBEAT_TTL_SECONDS"
    )
    demo_mode: bool = Field(default=False, validation_alias="DEMO_MODE")
    trading_mode: TradingMode = Field(default="paper", validation_alias="TRADING_MODE")
    paper_profile: str = Field(default="PAPER_AGGRESSIVE_1000", validation_alias="PAPER_PROFILE")
    paper_initial_capital_usd: Decimal = Field(
        default=Decimal("1000"), gt=0, validation_alias="PAPER_INITIAL_CAPITAL_USD"
    )
    paper_daily_stop_usd: Decimal = Field(
        default=Decimal("100"), gt=0, validation_alias="PAPER_DAILY_STOP_USD"
    )
    paper_max_drawdown_usd: Decimal = Field(
        default=Decimal("150"), gt=0, validation_alias="PAPER_MAX_DRAWDOWN_USD"
    )
    paper_max_position_percent: Decimal = Field(
        default=Decimal("20"), gt=0, le=100, validation_alias="PAPER_MAX_POSITION_PERCENT"
    )
    paper_max_open_positions: PositiveInt = Field(
        default=3, validation_alias="PAPER_MAX_OPEN_POSITIONS"
    )
    paper_commission_bps: Decimal = Field(
        default=Decimal("10"), ge=0, le=500, validation_alias="PAPER_COMMISSION_BPS"
    )
    paper_slippage_bps: Decimal = Field(
        default=Decimal("10"), ge=0, le=500, validation_alias="PAPER_SLIPPAGE_BPS"
    )

    twelve_data_api_key: str | None = Field(default=None, validation_alias="TWELVE_DATA_API_KEY")
    coingecko_api_key: str | None = Field(default=None, validation_alias="COINGECKO_API_KEY")
    finnhub_api_key: str | None = Field(default=None, validation_alias="FINNHUB_API_KEY")

    posthog_enabled: bool = Field(default=False, validation_alias="POSTHOG_ENABLED")
    posthog_project_api_key: str | None = Field(
        default=None,
        validation_alias="POSTHOG_PROJECT_API_KEY",
    )
    posthog_host: str = Field(
        default="https://us.i.posthog.com",
        validation_alias="POSTHOG_HOST",
    )

    paper_runtime_interval_seconds: int = Field(
        default=3600, ge=60, validation_alias="PAPER_RUNTIME_INTERVAL_SECONDS"
    )
    paper_runtime_crypto_spread_bps: float = Field(
        default=5.0, ge=0.0, le=15.0, validation_alias="PAPER_RUNTIME_CRYPTO_SPREAD_BPS"
    )
    paper_runtime_equity_spread_bps: float = Field(
        default=3.0, ge=0.0, le=15.0, validation_alias="PAPER_RUNTIME_EQUITY_SPREAD_BPS"
    )
    paper_equity_snapshot_path: str | None = Field(
        default=None, validation_alias="PAPER_EQUITY_SNAPSHOT_PATH"
    )
    paper_equity_snapshot_max_age_seconds: int = Field(
        default=900,
        ge=60,
        le=3600,
        validation_alias="PAPER_EQUITY_SNAPSHOT_MAX_AGE_SECONDS",
    )
    paper_equity_snapshot_max_spread_bps: float = Field(
        default=25.0,
        ge=0.0,
        le=100.0,
        validation_alias="PAPER_EQUITY_SNAPSHOT_MAX_SPREAD_BPS",
    )

    cors_origins: list[str] = Field(
        default_factory=lambda: ["https://sentinelmarkets.ai"],
        validation_alias="CORS_ORIGINS",
    )
    trusted_proxy_cidrs: list[str] = Field(
        default_factory=list,
        validation_alias="TRUSTED_PROXY_CIDRS",
    )

    @field_validator("trusted_proxy_cidrs", mode="before")
    @classmethod
    def parse_trusted_proxy_cidrs(cls, value: object) -> list[str]:
        """Accept list, JSON array string, or comma-separated CIDRs and validate each entry."""
        if value is None:
            return []
        raw_items: list[str]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("TRUSTED_PROXY_CIDRS JSON value must be a list of CIDRs")
                raw_items = [str(item).strip() for item in parsed if str(item).strip()]
            else:
                raw_items = [item.strip() for item in stripped.split(",") if item.strip()]
        elif isinstance(value, list):
            raw_items = [str(item).strip() for item in value if str(item).strip()]
        else:
            raise ValueError("TRUSTED_PROXY_CIDRS must be a list or string of CIDRs")
        for cidr in raw_items:
            ipaddress.ip_network(cidr, strict=False)
        return raw_items

    model_config = SettingsConfigDict(
        extra="ignore",
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def load_secrets_from_vault(self) -> "Settings":
        """Override sensitive fields with values from Vault if available."""
        secret_fields: list[tuple[str, str]] = [
            ("database_url", "DATABASE_URL"),
            ("redis_url", "REDIS_URL"),
            ("secret_key", "SECRET_KEY"),
            ("owner_password_hash", "OWNER_PASSWORD_HASH"),
            ("pilot_internal_token", "PILOT_INTERNAL_TOKEN"),
            ("twelve_data_api_key", "TWELVE_DATA_API_KEY"),
            ("coingecko_api_key", "COINGECKO_API_KEY"),
            ("finnhub_api_key", "FINNHUB_API_KEY"),
            ("posthog_project_api_key", "POSTHOG_PROJECT_API_KEY"),
        ]
        for field_name, secret_key in secret_fields:
            vault_value = get_secret(secret_key)
            if vault_value is not None:
                setattr(self, field_name, vault_value)

        if not self.cors_origins:
            raise ValueError("CORS_ORIGINS must define at least one explicit origin")
        if "*" in self.cors_origins:
            raise ValueError(
                "CORS_ORIGINS must not contain a wildcard when credentials are enabled"
            )

        if self.posthog_enabled:
            parsed_host = urlparse(self.posthog_host)
            if parsed_host.scheme != "https" or not parsed_host.netloc:
                raise ValueError("POSTHOG_HOST must use HTTPS when PostHog telemetry is enabled")

        return self

    @model_validator(mode="after")
    def validate_paper_risk_profile(self) -> "Settings":
        """Reject inconsistent paper limits before the application starts."""
        if self.paper_daily_stop_usd >= self.paper_initial_capital_usd:
            raise ValueError("PAPER_DAILY_STOP_USD must be below paper capital")
        if self.paper_max_drawdown_usd >= self.paper_initial_capital_usd:
            raise ValueError("PAPER_MAX_DRAWDOWN_USD must be below paper capital")
        if self.paper_daily_stop_usd > self.paper_max_drawdown_usd:
            raise ValueError("daily stop cannot exceed maximum drawdown")
        if self.environment in {"staging", "production"}:
            if (
                self.secret_key == "change-me-in-production-with-32-bytes-minimum"
                or len(self.secret_key) < 32
            ):
                raise ValueError(
                    f"SECRET_KEY must be configured (min 32 chars) in {self.environment}"
                )
            if not self.owner_password_hash:
                raise ValueError(f"OWNER_PASSWORD_HASH must be configured in {self.environment}")
            if not self.pilot_internal_token:
                raise ValueError(f"PILOT_INTERNAL_TOKEN must be configured in {self.environment}")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached runtime settings."""

    return Settings()
