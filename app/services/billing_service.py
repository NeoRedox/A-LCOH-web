"""Billing use cases: checkout creation, subscription queries, cancellation.

All database I/O is explicit via the db parameter.
No I/O in domain logic — follows Clean Architecture.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.services.gateway_client import CheckoutSession, PaymentGatewayClient


async def get_user_active_tier(
    db: AsyncSession, user_id: uuid.UUID
) -> Optional[Tier]:
    """Return the user's current active or cancelling non-expired tier, or None.

    Treats 'cancelling' as active so users retain access until current_period_end.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(tz=timezone.utc)
    stmt = (
        select(Tier)
        .join(Subscription, Subscription.tier_id == Tier.id)
        .where(
            Subscription.user_id == user_id,
            Subscription.status.in_(["active", "cancelling"]),
            Subscription.current_period_end > now,
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_active_subscription(
    db: AsyncSession, user_id: uuid.UUID
) -> Optional[Subscription]:
    """Return the user's current active or cancelling non-expired Subscription, or None.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(tz=timezone.utc)
    stmt = (
        select(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.status.in_(["active", "cancelling"]),
            Subscription.current_period_end > now,
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_display_subscription(
    db: AsyncSession, user_id: uuid.UUID
) -> Optional[Subscription]:
    """Return the most recent non-expired subscription for account-page display.

    Same as get_user_active_subscription — provided as an explicit alias to make
    the intent at call sites clear.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return await get_user_active_subscription(db, user_id)


async def create_checkout(
    db: AsyncSession,
    user: User,
    tier: Tier,
    gateway: PaymentGatewayClient,
    webhook_base_url: str,
    app_base_url: str,
    mode: Literal["payment", "subscription"],
    price_id: str,
) -> tuple[Subscription, CheckoutSession]:
    """Create a pending Subscription and initiate a gateway checkout session.

    Order is race-safe:
    1. Create Subscription (pending) → commit → id is external_ref
    2. Call gateway.create_checkout_session()
    3. Update subscription.gateway_ref → commit

    mode "payment" stores "onetime" in subscription.mode; "subscription" stores "recurring".

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    db_mode = "recurring" if mode == "subscription" else "onetime"
    subscription = Subscription(
        user_id=user.id,
        tier_id=tier.id,
        status="pending",
    )
    subscription.mode = db_mode
    db.add(subscription)
    await db.commit()
    await db.refresh(subscription)

    description = (
        f"{tier.name} — mensual" if mode == "subscription" else f"{tier.name} — pago único"
    )
    checkout = await gateway.create_checkout_session(
        external_ref=str(subscription.id),
        amount_usd=float(tier.price_usd_month),
        description=description,
        webhook_url=f"{webhook_base_url}/billing/webhook",
        success_url=f"{app_base_url}/billing/success?ref={subscription.id}",
        cancel_url=f"{app_base_url}/billing/cancel?ref={subscription.id}",
        metadata={"user_id": str(user.id), "tier_id": str(tier.id)},
        mode=mode,
        price_id=price_id,
    )

    subscription.gateway_ref = checkout.session_id
    await db.commit()
    return subscription, checkout


async def cancel_subscription(
    db: AsyncSession,
    subscription: Subscription,
) -> None:
    """Cancel a pending or active subscription (local-only, no gateway call).

    Used for mock-gateway flows where no Stripe subscription exists.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subscription.status = "cancelled"
    await db.commit()


async def cancel_stripe_subscription(
    db: AsyncSession,
    subscription: Subscription,
    gateway: PaymentGatewayClient,
) -> None:
    """Cancel via Stripe (cancel_at_period_end) and set status to 'cancelling'.

    Status becomes 'cancelling' so the user retains access until current_period_end.
    The 'customer.subscription.deleted' webhook sets it to 'cancelled' at period end.
    If stripe_subscription_id is None (mock mode), skips the gateway call.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    if subscription.stripe_subscription_id:
        await gateway.cancel_subscription(subscription.stripe_subscription_id)
    subscription.status = "cancelling"
    await db.commit()
