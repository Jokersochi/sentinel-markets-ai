"""JWT and password utilities."""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from jwt import InvalidTokenError

from app.core.config import Settings, get_settings

settings = get_settings()
SECRET_KEY = settings.secret_key
ALGORITHM = settings.algorithm


def create_access_token(
    data: dict[str, Any],
    expires_delta: timedelta | None = None,
    *,
    settings: Settings | None = None,
) -> str:
    """Create JWT access token."""
    active_settings = settings or get_settings()
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(hours=1)
    to_encode.update({"exp": expire})
    return jwt.encode(
        to_encode,
        active_settings.secret_key,
        algorithm=active_settings.algorithm,
    )


def decode_token(token: str, *, settings: Settings | None = None) -> dict[str, Any] | None:
    """Decode and validate JWT token."""
    active_settings = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            active_settings.secret_key,
            algorithms=[active_settings.algorithm],
        )
    except InvalidTokenError:
        return None

    if not isinstance(payload, dict):
        return None
    return payload
