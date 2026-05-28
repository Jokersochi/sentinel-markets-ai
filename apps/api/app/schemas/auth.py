"""Authentication API schemas."""

from __future__ import annotations

from pydantic import Field

from app.schemas.base import BaseSchema

__all__ = [
    "TokenResponse",
    "UserResponse",
]


class TokenResponse(BaseSchema):
    """Token response body."""

    access_token: str = Field(description="JWT access token")
    token_type: str = Field(default="bearer", description="Token type")


class UserResponse(BaseSchema):
    """Authenticated user info response."""

    sub: str = Field(description="Subject identifier (username/email)")
    role: str | None = Field(default=None, description="User role")
