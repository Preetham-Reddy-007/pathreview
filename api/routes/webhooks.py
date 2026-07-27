"""Webhook subscription endpoints."""

from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from api.middleware.auth import get_current_user
from api.schemas.webhook import WebhookCreate, WebhookListResponse, WebhookResponse
from core.database import get_db
from core.models.user import User
from core.services.webhook_service import delete_webhook, list_webhooks, register_webhook

log = structlog.get_logger()

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("", response_model=WebhookResponse, status_code=status.HTTP_201_CREATED)
async def register_webhook_endpoint(
    data: WebhookCreate,
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Register a callback URL that receives a POST when one of the current
    user's reviews finishes processing.
    """
    try:
        subscription = await register_webhook(
            db=db,
            user_id=current_user.id,
            callback_url=str(data.callback_url),
        )

        log.info(
            "webhook_registered",
            webhook_id=str(subscription.id),
            user_id=str(current_user.id),
        )

        return WebhookResponse.model_validate(subscription)

    except Exception as exc:
        log.error("webhook_registration_error", error=str(exc))
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to register webhook",
        )


@router.get("", response_model=WebhookListResponse)
async def list_webhooks_endpoint(
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """List all webhook subscriptions for the current user."""
    try:
        subscriptions = await list_webhooks(db=db, user_id=current_user.id)

        return WebhookListResponse(
            items=[WebhookResponse.model_validate(s) for s in subscriptions],
            total=len(subscriptions),
        )

    except Exception as exc:
        log.error("list_webhooks_error", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list webhooks",
        )


@router.delete("/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook_endpoint(
    webhook_id: UUID,
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """Delete a webhook subscription owned by the current user."""
    try:
        deleted = await delete_webhook(db=db, user_id=current_user.id, webhook_id=webhook_id)

        if not deleted:
            log.warning(
                "webhook_not_found",
                webhook_id=str(webhook_id),
                user_id=str(current_user.id),
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Webhook not found",
            )

    except HTTPException:
        raise
    except Exception as exc:
        log.error("delete_webhook_error", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete webhook",
        )
