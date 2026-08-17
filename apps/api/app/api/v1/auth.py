"""Authentication endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_token

__all__ = ["router", "get_current_user", "get_current_subject", "get_current_admin"]

router = APIRouter(tags=["auth"])
security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    """Extract and validate JWT token."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    token = credentials.credentials
    payload = decode_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    return payload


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
