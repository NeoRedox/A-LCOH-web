"""Billing routes: webhook receiver, upgrade flow, success/cancel pages, activation polling.

POST /billing/webhook           — receives and dispatches webhook events from the gateway
GET  /billing/                  — renders billing status page
GET  /billing/upgrade           — tier selection page
POST /billing/upgrade           — initiates checkout for selected tier + mode
GET  /billing/success           — post-checkout polling page
GET  /billing/cancel            — user cancelled checkout page
GET  /billing/activation-status — JSON polling endpoint for post-checkout activation
POST /billing/cancel-subscription — cancels recurring subscription via Stripe

Cyclomatic complexity annotations included per function.
Algorithmic complexity annotations included per function.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.processed_webhook_event import ProcessedWebhookEvent
from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.services.billing_service import (
    cancel_stripe_subscription,
    create_checkout,
    get_user_active_subscription,
    get_user_active_tier,
    get_user_display_subscription,
)
from app.services.email_service import (
    send_payment_failed_email,
    send_subscription_activated_email,
    send_subscription_cancelled_email,
    send_subscription_renewed_email,
)
from app.services.gateway_client import NormalizedWebhookEvent, get_gateway_client

_logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])
templates = Jinja2Templates(directory="app/templates")

_PAYMENT_SUCCEEDED = "payment.succeeded"
_PAYMENT_CANCELLED = "payment.cancelled"
_PAYMENT_FAILED = "payment.failed"
_SUBSCRIPTION_RENEWED = "subscription.renewed"
_SUBSCRIPTION_DELETED = "subscription.deleted"
_SUBSCRIPTION_ACTIVE_DAYS = 30


# ---------------------------------------------------------------------------
# POST /billing/webhook
# ---------------------------------------------------------------------------


@router.post("/webhook")
async def billing_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Receive and dispatch a webhook event from the payment gateway.

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(1)
    """
    raw_body: bytes = await request.body()
    gateway = get_gateway_client()

    try:
        event = gateway.parse_webhook_event(raw_body, dict(request.headers))
    except ValueError:
        _logger.warning(
            "billing_webhook: invalid signature from %s",
            request.client.host if request.client else "unknown",
        )
        return JSONResponse({"detail": "invalid signature"}, status_code=400)

    existing = await db.execute(
        select(ProcessedWebhookEvent).where(
            ProcessedWebhookEvent.event_id == event.event_id
        )
    )
    if existing.scalar_one_or_none() is not None:
        _logger.info("billing_webhook: duplicate event_id=%s, skipping", event.event_id)
        return JSONResponse({"ok": True})

    if event.event_type == _PAYMENT_SUCCEEDED:
        await _handle_payment_succeeded(db, event)
    elif event.event_type == _PAYMENT_CANCELLED:
        await _handle_session_cancelled(db, event.session_id, event.event_id)
    elif event.event_type == _PAYMENT_FAILED:
        await _handle_payment_failed(db, event.session_id, event.event_id)
    elif event.event_type == _SUBSCRIPTION_RENEWED:
        await _handle_subscription_renewed(db, event)
    elif event.event_type == _SUBSCRIPTION_DELETED:
        await _handle_subscription_deleted(db, event.session_id, event.event_id)
    else:
        _logger.info(
            "billing_webhook: unknown event_type=%s, recording as processed",
            event.event_type,
        )
        await _record_and_commit(db, event.event_id)

    return JSONResponse({"ok": True})


async def _handle_payment_succeeded(
    db: AsyncSession,
    event: NormalizedWebhookEvent,
) -> None:
    """Activate subscription on payment.succeeded.

    For recurring (event.stripe_subscription_id set), updates gateway_ref from
    cs_... to sub_... so subsequent invoice and subscription events match by gateway_ref.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1)
    """
    subscription = await _fetch_subscription_by_gateway_ref(db, event.session_id)
    if subscription is None:
        _logger.warning(
            "_handle_payment_succeeded: no sub for session_id=%s", event.session_id
        )
        await _record_and_commit(db, event.event_id)
        return

    tier_result = await db.execute(
        select(Tier).where(Tier.id == subscription.tier_id)
    )
    tier = tier_result.scalar_one_or_none()
    user_result = await db.execute(
        select(User).where(User.id == subscription.user_id)
    )
    user = user_result.scalar_one_or_none()

    subscription.status = "active"
    subscription.current_period_end = datetime.now(tz=timezone.utc) + timedelta(
        days=_SUBSCRIPTION_ACTIVE_DAYS
    )
    if event.stripe_subscription_id:
        subscription.gateway_ref = event.stripe_subscription_id
        subscription.stripe_subscription_id = event.stripe_subscription_id
        subscription.stripe_customer_id = event.stripe_customer_id

    db.add(ProcessedWebhookEvent(event_id=event.event_id))
    await _safe_commit(db, event.event_id)

    if tier and user and subscription.current_period_end:
        try:
            await send_subscription_activated_email(
                user.email, tier.name, subscription.current_period_end
            )
        except Exception as exc:
            _logger.error("activation email to %s failed: %s", user.email, exc)


async def _handle_session_cancelled(
    db: AsyncSession, session_id: str, event_id: str
) -> None:
    """Mark subscription cancelled on payment.cancelled (checkout.session.expired).

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    subscription = await _fetch_subscription_by_gateway_ref(db, session_id)
    if subscription is None:
        _logger.warning(
            "_handle_session_cancelled: no sub for session_id=%s", session_id
        )
        await _record_and_commit(db, event_id)
        return

    subscription.status = "cancelled"
    db.add(ProcessedWebhookEvent(event_id=event_id))
    await _safe_commit(db, event_id)


async def _handle_payment_failed(
    db: AsyncSession, session_id: str, event_id: str
) -> None:
    """Set status to past_due and send payment failure email on payment.failed.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    subscription = await _fetch_subscription_by_gateway_ref(db, session_id)
    if subscription is None:
        _logger.warning(
            "_handle_payment_failed: no sub for session_id=%s", session_id
        )
        await _record_and_commit(db, event_id)
        return

    tier_result = await db.execute(
        select(Tier).where(Tier.id == subscription.tier_id)
    )
    tier = tier_result.scalar_one_or_none()
    user_result = await db.execute(
        select(User).where(User.id == subscription.user_id)
    )
    user = user_result.scalar_one_or_none()

    subscription.status = "past_due"
    db.add(ProcessedWebhookEvent(event_id=event_id))
    await _safe_commit(db, event_id)

    if tier and user:
        try:
            await send_payment_failed_email(user.email, tier.name)
        except Exception as exc:
            _logger.error("payment_failed email to %s failed: %s", user.email, exc)


async def _handle_subscription_renewed(
    db: AsyncSession,
    event: NormalizedWebhookEvent,
) -> None:
    """Extend current_period_end from invoice.paid event.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    subscription = await _fetch_subscription_by_gateway_ref(db, event.session_id)
    if subscription is None:
        _logger.warning(
            "_handle_subscription_renewed: no sub for session_id=%s", event.session_id
        )
        await _record_and_commit(db, event.event_id)
        return

    tier_result = await db.execute(
        select(Tier).where(Tier.id == subscription.tier_id)
    )
    tier = tier_result.scalar_one_or_none()
    user_result = await db.execute(
        select(User).where(User.id == subscription.user_id)
    )
    user = user_result.scalar_one_or_none()

    subscription.current_period_end = event.period_end or (
        datetime.now(tz=timezone.utc) + timedelta(days=_SUBSCRIPTION_ACTIVE_DAYS)
    )
    db.add(ProcessedWebhookEvent(event_id=event.event_id))
    await _safe_commit(db, event.event_id)

    if tier and user and subscription.current_period_end:
        try:
            await send_subscription_renewed_email(
                user.email, tier.name, subscription.current_period_end
            )
        except Exception as exc:
            _logger.error("renewal email to %s failed: %s", user.email, exc)


async def _handle_subscription_deleted(
    db: AsyncSession, session_id: str, event_id: str
) -> None:
    """Mark subscription cancelled and send cancellation email on subscription.deleted.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    subscription = await _fetch_subscription_by_gateway_ref(db, session_id)
    if subscription is None:
        _logger.warning(
            "_handle_subscription_deleted: no sub for session_id=%s", session_id
        )
        await _record_and_commit(db, event_id)
        return

    tier_result = await db.execute(
        select(Tier).where(Tier.id == subscription.tier_id)
    )
    tier = tier_result.scalar_one_or_none()
    user_result = await db.execute(
        select(User).where(User.id == subscription.user_id)
    )
    user = user_result.scalar_one_or_none()

    subscription.status = "cancelled"
    db.add(ProcessedWebhookEvent(event_id=event_id))
    await _safe_commit(db, event_id)

    if tier and user and subscription.current_period_end:
        try:
            await send_subscription_cancelled_email(
                user.email, tier.name, subscription.current_period_end
            )
        except Exception as exc:
            _logger.error("cancellation email to %s failed: %s", user.email, exc)


async def _fetch_subscription_by_gateway_ref(
    db: AsyncSession, gateway_ref: str
) -> Subscription | None:
    """Query DB for a Subscription by gateway_ref.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(Subscription).where(Subscription.gateway_ref == gateway_ref)
    )
    return result.scalar_one_or_none()


async def _record_and_commit(db: AsyncSession, event_id: str) -> None:
    """Stage a ProcessedWebhookEvent and commit.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db.add(ProcessedWebhookEvent(event_id=event_id))
    await _safe_commit(db, event_id)


async def _safe_commit(db: AsyncSession, event_id: str) -> None:
    """Commit and handle concurrent duplicate via IntegrityError.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        _logger.info(
            "webhook: event %s already processed (concurrent duplicate)", event_id
        )
    except Exception as exc:
        _logger.error(
            "webhook: db commit failed for event_id=%s: %s", event_id, exc
        )
        raise


# ---------------------------------------------------------------------------
# GET /billing/
# ---------------------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
async def billing_index(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the billing index page with the user's current tier information.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    active_tier = await get_user_active_tier(db, user.id)
    active_subscription = await get_user_active_subscription(db, user.id)
    return templates.TemplateResponse(
        "billing/index.html",
        {
            "request": request,
            "user": user,
            "active_tier": active_tier,
            "active_subscription": active_subscription,
        },
    )


# ---------------------------------------------------------------------------
# GET /billing/upgrade
# ---------------------------------------------------------------------------


@router.get("/upgrade", response_class=HTMLResponse)
async def billing_upgrade_get(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the plan selection page with mode toggle.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N = active tiers
    """
    stmt = select(Tier).where(Tier.is_active.is_(True)).order_by(Tier.rank)
    result = await db.execute(stmt)
    tiers = result.scalars().all()
    active_tier = await get_user_active_tier(db, user.id)
    return templates.TemplateResponse(
        "billing/upgrade.html",
        {
            "request": request,
            "user": user,
            "tiers": tiers,
            "active_tier": active_tier,
        },
    )


# ---------------------------------------------------------------------------
# POST /billing/upgrade
# ---------------------------------------------------------------------------


@router.post("/upgrade")
async def billing_upgrade_post(
    request: Request,
    tier_slug: str = Form(...),
    mode: str = Form("payment"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Initiate Stripe Checkout for the selected tier and mode.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    if mode not in ("payment", "subscription"):
        return RedirectResponse(
            url="/billing/upgrade?error=invalid_mode", status_code=303
        )

    stmt = select(Tier).where(Tier.slug == tier_slug, Tier.is_active.is_(True))
    result = await db.execute(stmt)
    tier = result.scalar_one_or_none()
    if tier is None:
        return RedirectResponse(
            url="/billing/upgrade?error=tier_not_found", status_code=303
        )

    price_id: str = (
        tier.stripe_price_id_recurring
        if mode == "subscription"
        else tier.stripe_price_id_onetime
    ) or ""

    settings = get_settings()
    gateway = get_gateway_client()
    _subscription, checkout_session = await create_checkout(
        db=db,
        user=user,
        tier=tier,
        gateway=gateway,
        webhook_base_url=settings.webhook_base_url,
        app_base_url=settings.app_base_url,
        mode=mode,
        price_id=price_id,
    )
    return RedirectResponse(url=checkout_session.checkout_url, status_code=303)


# ---------------------------------------------------------------------------
# GET /billing/success
# ---------------------------------------------------------------------------


@router.get("/success", response_class=HTMLResponse)
async def billing_success(
    request: Request,
    ref: Optional[str] = None,
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Post-checkout page that polls for subscription activation.

    No DB logic here — webhook is source of truth. The ref param is the
    subscription UUID; the page JS polls /billing/activation-status?ref=<id>.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "billing/success.html",
        {"request": request, "user": user, "subscription_id": ref},
    )


# ---------------------------------------------------------------------------
# GET /billing/cancel
# ---------------------------------------------------------------------------


@router.get("/cancel", response_class=HTMLResponse)
async def billing_cancel_page(
    request: Request,
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Render the cancelled-payment page (user abandoned Stripe Checkout).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "billing/cancel.html",
        {"request": request, "user": user},
    )


# ---------------------------------------------------------------------------
# GET /billing/activation-status
# ---------------------------------------------------------------------------


@router.get("/activation-status")
async def billing_activation_status(
    ref: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """JSON polling endpoint — returns activation state for a pending subscription.

    This is a JSON-only endpoint consumed by the success page JS, not directly
    by browsers, so HTTPException is appropriate.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    try:
        sub_id = uuid.UUID(ref)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid ref")

    result = await db.execute(
        select(Subscription).where(
            Subscription.id == sub_id,
            Subscription.user_id == user.id,
        )
    )
    subscription = result.scalar_one_or_none()
    if subscription is None:
        raise HTTPException(status_code=404, detail="not found")

    if subscription.status in ("active", "cancelling"):
        tier_result = await db.execute(
            select(Tier).where(Tier.id == subscription.tier_id)
        )
        tier = tier_result.scalar_one()
        return JSONResponse(
            {
                "active": True,
                "tier_name": tier.name,
                "expires_at": (
                    subscription.current_period_end.isoformat()
                    if subscription.current_period_end
                    else None
                ),
            }
        )

    return JSONResponse({"active": False})


# ---------------------------------------------------------------------------
# POST /billing/cancel-subscription
# ---------------------------------------------------------------------------


@router.post("/cancel-subscription")
async def billing_cancel_subscription(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Cancel the user's recurring subscription via Stripe.

    Sets status to 'cancelling' so access continues until current_period_end.
    The 'customer.subscription.deleted' webhook sets it to 'cancelled' at period end.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    gateway = get_gateway_client()
    subscription = await get_user_display_subscription(db, user.id)
    if subscription is not None:
        await cancel_stripe_subscription(db, subscription, gateway)
    return RedirectResponse(url="/account/?info=cancelled", status_code=303)
