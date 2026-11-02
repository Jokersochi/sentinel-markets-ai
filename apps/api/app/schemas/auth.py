"""Authentication API schemas."""

from __future__ import annotations

from pydantic import Field

from app.schemas.base import BaseSchema

__all__ = [
    "OwnerLoginRequest",
    "TokenResponse",
    "UserResponse",
]


class OwnerLoginRequest(BaseSchema):
    """Credentials for the single paper-trading owner."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=256)


class TokenResponse(BaseSchema):
    """Token response body."""

    access_token: str = Field(description="JWT access token")
    token_type: str = Field(default="bearer", description="Token type")


class UserResponse(BaseSchema):
    """Authenticated user info response."""

    sub: str = Field(description="Subject identifier (username/email)")
    role: str | None = Field(default=None, description="User role")
