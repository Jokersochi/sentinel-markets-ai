"""Authentication endpoints."""

import asyncio
import hmac
from datetime import timedelta
from typing import Any

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings
from app.core.security import create_access_token, decode_token
from app.schemas.auth import OwnerLoginRequest, TokenResponse

__all__ = [
    "router",
    "get_current_owner",
    "get_current_user",
    "get_current_subject",
    "get_current_admin",
]

router = APIRouter(tags=["auth"])
security = HTTPBearer(auto_error=False)


class _OwnerPasswordContext:
    """Verify existing passlib bcrypt hashes without passlib/bcrypt-5 backend probing."""

    @staticmethod
    def hash(password: str) -> str:
        raw = password.encode("utf-8")
        if len(raw) > 72:
            raise ValueError("bcrypt passwords must be at most 72 UTF-8 bytes")
        return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("ascii")

    @staticmethod
    def verify(password: str, hashed: str) -> bool:
        raw = password.encode("utf-8")
        if len(raw) > 72:
            return False
        try:
            return bcrypt.checkpw(raw, hashed.encode("ascii"))
        except (ValueError, UnicodeEncodeError):
            return False


password_context = _OwnerPasswordContext()


@router.post("/auth/login", response_model=TokenResponse)
async def owner_login(credentials: OwnerLoginRequest, request: Request) -> TokenResponse:
    """Issue a short-lived owner token when local credentials are configured."""
    settings = request.app.state.settings
    if not isinstance(settings, Settings) or not settings.owner_password_hash:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner login is not configured",
        )
    email_matches = hmac.compare_digest(
        credentials.email.casefold(), settings.owner_email.casefold()
    )
    password_matches = await asyncio.to_thread(
        password_context.verify, credentials.password, settings.owner_password_hash
    )
    if not email_matches or not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid owner credentials",
        )
    token = create_access_token(
        {"sub": settings.paper_owner_id, "role": "owner"},
        expires_delta=timedelta(hours=8),
        settings=settings,
    )
    return TokenResponse(access_token=token)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    """Extract and validate JWT token."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    token = credentials.credentials
    raw_settings = getattr(request.app.state, "settings", None)
    active_settings = raw_settings if isinstance(raw_settings, Settings) else None
    payload = decode_token(token, settings=active_settings)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    return payload


async def get_current_owner(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Allow owner-only paper and operational endpoints."""
    if user.get("role") != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner access required",
        )
    settings = request.app.state.settings
    if not isinstance(settings, Settings) or user.get("sub") != settings.paper_owner_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token does not belong to the configured owner",
        )
    return user


async def get_current_subject(
    user: dict[str, Any] = Depends(get_current_user),
) -> str:
    """Return the verified non-empty JWT subject used for resource ownership."""
    subject = user.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated token has no valid subject",
        )
    return subject.strip()


async def get_current_admin(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Require an authenticated token carrying the server-issued admin role."""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required",
        )
    return user


@router.get("/auth/me")
async def read_current_user(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Return current user info from token."""
    return {
        "user": {
            "sub": user.get("sub"),
            "role": user.get("role"),
        }
    }
