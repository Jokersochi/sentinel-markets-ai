"""Application settings."""

from functools import lru_cache
from typing import Literal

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

        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached runtime settings."""

    return Settings()
