"""Payment and subscription API schemas."""

from __future__ import annotations

from pydantic import Field

from app.schemas.base import BaseSchema

__all__ = ["PriceResponse", "PaymentResponse", "WebhookResponse", "SubscriptionResponse"]


class PriceResponse(BaseSchema):
    symbol: str = Field(description="Ticker symbol")
    price: float = Field(description="Current price in USD")
    source: str = Field(description="Data source")
    change_percent_24h: float = Field(description="24h change")


class PaymentResponse(BaseSchema):
    payment_id: str = Field(description="Payment ID")
    status: str = Field(description="Payment status")
    amount: float = Field(description="Payment amount")
    currency: str = Field(default="RUB", description="Currency")


class WebhookResponse(BaseSchema):
    status: str = Field(description="Webhook processing status")
    event: str = Field(description="Event type")


class SubscriptionResponse(BaseSchema):
    subscription_id: int | None = Field(default=None, description="Subscription ID")
    user_id: str = Field(description="User ID")
    plan: str = Field(description="Subscription plan")
    status: str = Field(description="Subscription status")
