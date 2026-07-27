"""Pydantic schemas for webhook subscription requests and responses."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, HttpUrl


class WebhookCreate(BaseModel):
    """Request body for registering a new webhook subscription."""

    callback_url: HttpUrl


class WebhookResponse(BaseModel):
    """A registered webhook subscription."""

    id: UUID
    user_id: UUID
    callback_url: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WebhookListResponse(BaseModel):
    """Paginated-free list of a user's webhook subscriptions."""

    items: list[WebhookResponse]
    total: int


class ReviewCompletedPayload(BaseModel):
    """Body POSTed to a subscriber's callback_url when a review finishes processing."""

    event: str = "review.completed"
    review_id: UUID
    profile_id: UUID
    status: str
    overall_score: float | None
    completed_at: datetime
