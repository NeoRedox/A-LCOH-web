"""Billing service — orchestrates subscription lifecycle.

No I/O or DB access in domain logic: all persistence is explicit via db param.
Follows Clean Architecture: this service is the use-case layer.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.services.gateway_client import CheckoutSession, PaymentGatewayClient


async def get_user_active_tier(db: AsyncSession, user_id: uuid.UUID) -> Optional[Tier]:
    """Return the user's current active non-expired tier, or None.

    A subscription is considered active only when:
      - status == 'active'
      - current_period_end is in the future

    Expired subscriptions are excluded but not mutated; their status remains
    'active' in the DB until a background job or next renewal updates them.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(tz=timezone.utc)
    stmt = (
        select(Tier)
        .join(Subscription, Subscription.tier_id == Tier.id)
        .where(
            Subscription.user_id == user_id,
            Subscription.status == "active",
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
    """Return the user's current active non-expired Subscription row, or None.

    Use this when the caller needs metadata beyond just the Tier (e.g. current_period_end).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(tz=timezone.utc)
    stmt = (
        select(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.status == "active",
            Subscription.current_period_end > now,
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def create_checkout(
    db: AsyncSession,
    user: User,
    tier: Tier,
    gateway: PaymentGatewayClient,
    webhook_base_url: str,
    app_base_url: str,
) -> tuple[Subscription, CheckoutSession]:
    """Create a pending subscription and initiate a gateway checkout session.

    Order is race-safe:
    1. Create Subscription (pending) → commit → subscription.id is external_ref
    2. Call gateway.create_checkout_session()
    3. Update subscription.gateway_ref → commit
    4. Return (subscription, checkout_session)

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subscription = Subscription(
        user_id=user.id,
        tier_id=tier.id,
        status="pending",
    )
    db.add(subscription)
    await db.commit()  # MUST commit (not just flush) — webhook may arrive during gateway call
    await db.refresh(subscription)  # reload id after commit

    checkout = await gateway.create_checkout_session(
        external_ref=str(subscription.id),
        amount_usd=float(tier.price_usd_month),
        description=f"{tier.name} — monthly",
        webhook_url=f"{webhook_base_url}/billing/webhook",
        success_url=f"{app_base_url}/billing/success?ref={subscription.id}",
        cancel_url=f"{app_base_url}/billing/cancel?ref={subscription.id}",
        metadata={"user_id": str(user.id), "tier_id": str(tier.id)},
    )

    subscription.gateway_ref = checkout.session_id
    await db.commit()
    return subscription, checkout


async def cancel_subscription(
    db: AsyncSession,
    subscription: Subscription,
) -> None:
    """Cancel a pending subscription (user clicked cancel on checkout).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subscription.status = "cancelled"
    await db.commit()
