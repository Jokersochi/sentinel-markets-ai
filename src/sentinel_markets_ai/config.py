"""Application settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from sentinel_markets_ai import __version__

AppEnvironment = Literal["local", "test", "development", "staging", "production"]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    name: str = Field(default="Sentinel Markets AI", validation_alias="APP_NAME")
    environment: AppEnvironment = Field(default="local", validation_alias="APP_ENV")
    debug: bool = Field(default=False, validation_alias="APP_DEBUG")
    version: str = Field(default=__version__, validation_alias="APP_VERSION")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached runtime settings."""

    return Settings()
