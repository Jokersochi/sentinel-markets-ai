"""Configuration for the standalone paper-pilot worker."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnvironment = Literal["local", "test", "development", "staging", "production"]


class WorkerSettings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    environment: AppEnvironment = Field(default="local", validation_alias="APP_ENV")
    debug: bool = Field(default=False, validation_alias="APP_DEBUG")
    trading_mode: Literal["paper"] = Field(default="paper", validation_alias="TRADING_MODE")
    redis_url: str = Field(default="redis://localhost:6379/0", validation_alias="REDIS_URL")
    api_base_url: str = Field(
        default="http://localhost:8000", validation_alias="PILOT_API_BASE_URL"
    )
    internal_token: str | None = Field(default=None, validation_alias="PILOT_INTERNAL_TOKEN")
    poll_interval_seconds: float = Field(
        default=60.0, ge=1.0, le=300.0, validation_alias="PILOT_POLL_INTERVAL_SECONDS"
    )
    request_timeout_seconds: float = Field(
        default=20.0, ge=1.0, le=120.0, validation_alias="PILOT_REQUEST_TIMEOUT_SECONDS"
    )
    timezone_name: Literal["Europe/Moscow"] = Field(
        default="Europe/Moscow", validation_alias="PILOT_TIMEZONE"
    )
    window_start: str = Field(default="18:30", validation_alias="PILOT_WINDOW_START")
    target_time: str = Field(default="19:05", validation_alias="PILOT_TARGET_TIME")
    window_end: str = Field(default="19:10", validation_alias="PILOT_WINDOW_END")
    heartbeat_ttl_seconds: int = Field(
        default=180, ge=30, le=3600, validation_alias="PILOT_HEARTBEAT_TTL_SECONDS"
    )
    lock_ttl_seconds: int = Field(
        default=120, ge=30, le=600, validation_alias="PILOT_LOCK_TTL_SECONDS"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("api_base_url")
    @classmethod
    def normalize_api_base_url(cls, value: str) -> str:
        """Normalize the URL used for the internal API call."""

        normalized = value.strip().rstrip("/")
        if not normalized:
            msg = "PILOT_API_BASE_URL must not be empty."
            raise ValueError(msg)
        return normalized

    @field_validator("window_start", "target_time", "window_end")
    @classmethod
    def validate_clock_time(cls, value: str) -> str:
        """Require an unambiguous HH:MM 24-hour value."""

        parts = value.split(":")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            msg = "Pilot schedule times must use HH:MM."
            raise ValueError(msg)
        hour, minute = (int(part) for part in parts)
        if not 0 <= hour <= 23 or not 0 <= minute <= 59:
            msg = "Pilot schedule times must be valid 24-hour values."
            raise ValueError(msg)
        return f"{hour:02d}:{minute:02d}"

    @model_validator(mode="after")
    def validate_schedule_order(self) -> "WorkerSettings":
        """Ensure the target is inside the configured trading window."""

        if not self.window_start <= self.target_time <= self.window_end:
            msg = "PILOT_TARGET_TIME must be inside the configured pilot window."
            raise ValueError(msg)
        return self

    def require_internal_token(self) -> str:
        """Return the worker credential or fail closed before polling."""

        token = self.internal_token.strip() if self.internal_token else ""
        if not token:
            msg = "PILOT_INTERNAL_TOKEN is required to run the paper-pilot worker."
            raise RuntimeError(msg)
        return token


@lru_cache
def get_worker_settings() -> WorkerSettings:
    """Return cached worker settings."""

    return WorkerSettings()
