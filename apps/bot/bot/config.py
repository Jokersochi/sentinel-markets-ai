"""Telegram bot runtime settings."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class MissingTelegramTokenError(RuntimeError):
    """Raised when polling starts without a Telegram bot token."""


class BotSettings(BaseSettings):
    """Settings for the Telegram bot runtime."""

    telegram_bot_token: str | None = Field(default=None, validation_alias="TELEGRAM_BOT_TOKEN")
    telegram_owner_id: int | None = Field(default=None, validation_alias="TELEGRAM_OWNER_ID")
    api_base_url: str = Field(default="http://localhost:8000", validation_alias="API_BASE_URL")
    owner_api_token: str | None = Field(default=None, validation_alias="OWNER_API_TOKEN")
    request_timeout_seconds: float = Field(default=10.0, validation_alias="BOT_API_TIMEOUT_SECONDS")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("api_base_url")
    @classmethod
    def normalize_api_base_url(cls, value: str) -> str:
        """Normalize the API base URL used by the bot client."""

        normalized = value.strip().rstrip("/")
        if not normalized:
            msg = "API_BASE_URL must not be empty."
            raise ValueError(msg)
        return normalized

    def require_telegram_token(self) -> str:
        """Return a validated Telegram token for polling startup."""

        token = self.telegram_bot_token.strip() if self.telegram_bot_token else ""
        if not token:
            msg = "TELEGRAM_BOT_TOKEN is required to run the Telegram bot."
            raise MissingTelegramTokenError(msg)
        return token


@lru_cache
def get_bot_settings() -> BotSettings:
    """Return cached bot settings."""

    return BotSettings()
