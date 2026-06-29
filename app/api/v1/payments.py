import logging

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.dependencies import require_ghost
from app.models.identity import AnonymousProfile

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(tags=["payments"])


@router.post("/payments/create-checkout-session/")
async def create_checkout_session(
    ghost: AnonymousProfile = Depends(require_ghost),
):
    stripe.api_key = settings.stripe_secret_key
    try:
        checkout_session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=[{
                "price_data": {
                    "currency": "usd",
                    "product_data": {"name": "Orbit Pro - Unlimited Boards & Lifetime Data"},
                    "unit_amount": 2900,
                },
                "quantity": 1,
            }],
            mode="payment",
            success_url=settings.frontend_url + "/payment/success?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=settings.frontend_url + "/pricing",
            metadata={"ghost_id": str(ghost.ghost_id)},
        )
        return {"url": checkout_session.url}
    except Exception as e:
        logger.exception("Stripe error")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Stripe error: {repr(e)}")


@router.post("/payments/webhook/")
async def stripe_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    if not sig_header:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing Stripe signature header.")

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, settings.stripe_webhook_secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST)

    if event["type"] == "checkout.session.completed":
        session = event["data"]["object"]
        ghost_id = session.get("metadata", {}).get("ghost_id")
        customer_id = session.get("customer")
        if ghost_id:
            profile = (await db.execute(select(AnonymousProfile).where(AnonymousProfile.ghost_id == ghost_id))).scalar_one_or_none()
            if profile:
                profile.is_pro = True
                profile.stripe_customer_id = customer_id
                db.add(profile)
                await db.flush()
                logger.info(f"Ghost {ghost_id} upgraded to PRO")
            else:
                logger.error(f"Ghost {ghost_id} not found after successful payment")

    return {"status": "ok"}
