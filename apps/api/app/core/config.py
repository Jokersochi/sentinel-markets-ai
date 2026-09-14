"""Application settings."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__
from app.core.secrets import get_secret

AppEnvironment = Literal["local", "test", "development", "staging", "production"]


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
    secret_key: str = Field(default="change-me-in-production", validation_alias="SECRET_KEY")
    algorithm: str = Field(default="HS256", validation_alias="ALGORITHM")
    demo_mode: bool = Field(default=False, validation_alias="DEMO_MODE")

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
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


@lru_cache
def get_settings() -> Settings:
    """Return cached runtime settings."""

    return Settings()
