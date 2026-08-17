"""Fail-closed payment endpoints pending a verified provider integration."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.v1.auth import get_current_subject

router = APIRouter(tags=["payments"])

CurrentSubject = Annotated[str, Depends(get_current_subject)]
PAYMENTS_DISABLED_DETAIL = (
    "Payment provider integration is disabled until provider API and webhook handling are verified"
)


@router.post("/payments/webhook")
async def yookassa_webhook() -> None:
    """Reject webhook mutations until the provider protocol is implemented and verified."""
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=PAYMENTS_DISABLED_DETAIL,
    )


@router.post("/payments/create")
async def create_payment(
    plan: str,
    amount: float,
    _subject: CurrentSubject,
) -> None:
    """Reject payment creation instead of fabricating provider IDs or checkout URLs."""
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=PAYMENTS_DISABLED_DETAIL,
    )
