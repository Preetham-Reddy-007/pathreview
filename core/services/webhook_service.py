"""Webhook subscription management and review-completion dispatch."""

from uuid import UUID

import httpx
import structlog
from sqlalchemy import select
from tenacity import retry, stop_after_attempt, wait_exponential

from api.schemas.webhook import ReviewCompletedPayload
from core.models.profile import Profile
from core.models.review import Review
from core.models.webhook_subscription import WebhookSubscription

log = structlog.get_logger()

WEBHOOK_TIMEOUT_SECONDS = 5.0


async def register_webhook(
    db,
    user_id: UUID,
    callback_url: str,
) -> WebhookSubscription:
    """
    Register a callback URL for a user.

    Args:
        db: Async database session.
        user_id: ID of the user registering the webhook.
        callback_url: URL PathReview will POST to on review completion.

    Returns:
        The created WebhookSubscription.
    """
    subscription = WebhookSubscription(
        user_id=str(user_id),
        callback_url=callback_url,
        is_active=True,
    )
    db.add(subscription)
    await db.commit()
    await db.refresh(subscription)
    return subscription


async def list_webhooks(db, user_id: UUID) -> list[WebhookSubscription]:
    """List all webhook subscriptions for a user."""
    stmt = select(WebhookSubscription).where(WebhookSubscription.user_id == str(user_id))
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def delete_webhook(db, user_id: UUID, webhook_id: UUID) -> bool:
    """
    Delete a webhook subscription owned by the given user.

    Returns:
        True if a subscription was found and deleted, False otherwise.
    """
    stmt = select(WebhookSubscription).where(
        WebhookSubscription.id == str(webhook_id),
        WebhookSubscription.user_id == str(user_id),
    )
    result = await db.execute(stmt)
    subscription = result.scalars().first()

    if not subscription:
        return False

    await db.delete(subscription)
    await db.commit()
    return True


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
async def _send_webhook(
    client: httpx.AsyncClient,
    callback_url: str,
    payload: ReviewCompletedPayload,
) -> None:
    """Send a single webhook POST, retrying transient failures with backoff."""
    response = await client.post(
        callback_url,
        json=payload.model_dump(mode="json"),
        timeout=WEBHOOK_TIMEOUT_SECONDS,
    )
    response.raise_for_status()


async def dispatch_webhooks_for_review(db, review: Review) -> None:
    """
    Notify every active subscriber for the review's owner that the review is ready.

    Intended to be called from review_service.process_review once a review's
    status has been set to "complete" and committed. A delivery failure for
    one subscriber must not block delivery to the others, and this function
    must never raise back into the review pipeline.
    """
    stmt = select(WebhookSubscription).join(
        Profile, Profile.user_id == WebhookSubscription.user_id
    ).where(
        Profile.id == review.profile_id,
        WebhookSubscription.is_active.is_(True),
    )
    result = await db.execute(stmt)
    subscriptions = result.scalars().all()

    if not subscriptions:
        return

    payload = ReviewCompletedPayload(
        review_id=review.id,
        profile_id=review.profile_id,
        status=review.status,
        overall_score=review.overall_score,
        completed_at=review.updated_at,
    )

    async with httpx.AsyncClient() as client:
        for subscription in subscriptions:
            try:
                await _send_webhook(client, subscription.callback_url, payload)
                log.info(
                    "webhook_delivered",
                    webhook_id=str(subscription.id),
                    review_id=str(review.id),
                )
            except Exception as exc:
                log.error(
                    "webhook_delivery_failed",
                    webhook_id=str(subscription.id),
                    review_id=str(review.id),
                    error=str(exc),
                )
