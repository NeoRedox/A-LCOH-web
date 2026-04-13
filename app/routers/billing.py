"""Billing routes: webhook receiver, billing index, upgrade, success, cancel pages.

POST /billing/webhook  — receives webhook events from the mock_payments gateway.
GET  /billing/         — renders the billing status page for the current user.
GET  /billing/upgrade  — shows available tiers for upgrade.
POST /billing/upgrade  — initiates checkout for the selected tier.
GET  /billing/success  — shown after successful payment redirect.
GET  /billing/cancel   — shown after cancelled payment redirect.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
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
from app.services.billing_service import create_checkout, get_user_active_subscription, get_user_active_tier
from app.services.gateway_client import MockGatewayClient, get_gateway_client

_logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])
templates = Jinja2Templates(directory="app/templates")

_PAYMENT_SUCCEEDED = "payment.succeeded"
_PAYMENT_CANCELLED = "payment.cancelled"
_PAYMENT_FAILED = "payment.failed"
_SUBSCRIPTION_ACTIVE_DAYS = 30
# Tiers priced at exactly this amount get a shorter trial duration
_TRIAL_PRICE_USD = 1.0
_TRIAL_ACTIVE_DAYS = 1


# ---------------------------------------------------------------------------
# POST /billing/webhook
# ---------------------------------------------------------------------------


@router.post("/webhook")
async def billing_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Receive and process a webhook event from the mock_payments gateway.

    Steps:
    1. Read raw body bytes before JSON parsing (required for HMAC verification).
    2. Verify HMAC-SHA256 signature from X-Gateway-Signature header.
    3. Return 400 if signature invalid.
    4. Parse JSON, extract event_id.
    5. Check idempotency: if event_id already processed, return 200 immediately.
    6. Dispatch on event type: update Subscription status accordingly.
    7. Record ProcessedWebhookEvent and commit.
    8. Return {"ok": true}.

    # Cyclomatic complexity: 10
    # Algorithmic complexity: O(1) — fixed number of DB queries regardless of input size
    """
    raw_body: bytes = await request.body()

    settings = get_settings()
    gateway = MockGatewayClient(
        base_url=settings.gateway_base_url,
        webhook_secret=settings.gateway_webhook_secret,
    )

    sig_header: str = request.headers.get("X-Gateway-Signature", "")
    if not gateway.verify_webhook_signature(raw_body, sig_header):
        _logger.warning(
            "billing_webhook: invalid signature from %s",
            request.client.host if request.client else "unknown",
        )
        return JSONResponse({"detail": "invalid signature"}, status_code=400)

    try:
        payload: dict[str, Any] = json.loads(raw_body)
    except (json.JSONDecodeError, ValueError) as exc:
        _logger.error("billing_webhook: failed to parse JSON body: %s", exc)
        return JSONResponse({"detail": "invalid JSON"}, status_code=400)

    event_id: str = payload.get("id", "")
    if not event_id:
        _logger.warning("webhook: missing event id in payload")
        return JSONResponse({"error": "missing event id"}, status_code=400)
    event_type: str = payload.get("event", "")
    session_id: str = payload.get("session_id", "")

    # Idempotency check: skip if already processed
    existing_stmt = select(ProcessedWebhookEvent).where(
        ProcessedWebhookEvent.event_id == event_id
    )
    existing_result = await db.execute(existing_stmt)
    if existing_result.scalar_one_or_none() is not None:
        _logger.info("billing_webhook: duplicate event_id=%s, skipping", event_id)
        return JSONResponse({"ok": True})

    # Dispatch on event type
    if event_type == _PAYMENT_SUCCEEDED:
        early_response = await _handle_payment_succeeded(db, session_id, event_id)
        if early_response is not None:
            return early_response
    elif event_type in (_PAYMENT_CANCELLED, _PAYMENT_FAILED):
        early_response = await _handle_payment_cancelled(db, session_id, event_id)
        if early_response is not None:
            return early_response
    else:
        _logger.info(
            "billing_webhook: unknown event_type=%s, recording as processed", event_type
        )
        await _record_processed_event(db, event_id)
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

    return JSONResponse({"ok": True})


async def _handle_payment_succeeded(
    db: AsyncSession,
    session_id: str,
    event_id: str,
) -> JSONResponse | None:
    """Activate subscription on payment.succeeded and persist the processed event.

    Returns a JSONResponse early if session_id is missing or on IntegrityError
    (concurrent duplicate). Returns None on success.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1)
    """
    if not session_id:
        _logger.warning(
            "_handle_payment_succeeded: missing session_id for event_id=%s", event_id
        )
        return None

    subscription = await _fetch_subscription_by_gateway_ref(db, session_id)
    if subscription is None:
        _logger.warning(
            "_handle_payment_succeeded: no subscription found for session_id=%s",
            session_id,
        )
        await _record_processed_event(db, event_id)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            _logger.info(
                "webhook: event %s already processed (concurrent duplicate)", event_id
            )
            return JSONResponse({"ok": True})
        except Exception as exc:
            _logger.error(
                "webhook: db commit failed for event_id=%s session_id=%s: %s",
                event_id, session_id, exc,
            )
            raise
        return None

    # Determine access duration: $1 trial tiers get 1 day, all others get 30 days
    tier_result = await db.execute(
        select(Tier).where(Tier.id == subscription.tier_id)
    )
    tier = tier_result.scalar_one_or_none()
    if tier is not None and float(tier.price_usd_month) == _TRIAL_PRICE_USD:
        active_days = _TRIAL_ACTIVE_DAYS
    else:
        active_days = _SUBSCRIPTION_ACTIVE_DAYS

    subscription.status = "active"
    subscription.current_period_end = datetime.now(tz=timezone.utc) + timedelta(
        days=active_days
    )
    await _record_processed_event(db, event_id)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        _logger.info(
            "webhook: event %s already processed (concurrent duplicate)", event_id
        )
        return JSONResponse({"ok": True})
    except Exception as exc:
        _logger.error(
            "webhook: db commit failed for event_id=%s session_id=%s: %s",
            event_id, session_id, exc,
        )
        raise
    return None


async def _handle_payment_cancelled(
    db: AsyncSession,
    session_id: str,
    event_id: str,
) -> JSONResponse | None:
    """Cancel subscription on payment.cancelled or payment.failed.

    Returns a JSONResponse early if session_id is missing or on IntegrityError
    (concurrent duplicate). Returns None on success.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1)
    """
    if not session_id:
        _logger.warning(
            "_handle_payment_cancelled: missing session_id for event_id=%s", event_id
        )
        return None

    subscription = await _fetch_subscription_by_gateway_ref(db, session_id)
    if subscription is None:
        _logger.warning(
            "_handle_payment_cancelled: no subscription found for session_id=%s",
            session_id,
        )
        await _record_processed_event(db, event_id)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            _logger.info(
                "webhook: event %s already processed (concurrent duplicate)", event_id
            )
            return JSONResponse({"ok": True})
        except Exception as exc:
            _logger.error(
                "webhook: db commit failed for event_id=%s session_id=%s: %s",
                event_id, session_id, exc,
            )
            raise
        return None

    subscription.status = "cancelled"
    await _record_processed_event(db, event_id)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        _logger.info(
            "webhook: event %s already processed (concurrent duplicate)", event_id
        )
        return JSONResponse({"ok": True})
    except Exception as exc:
        _logger.error(
            "webhook: db commit failed for event_id=%s session_id=%s: %s",
            event_id, session_id, exc,
        )
        raise
    return None


async def _fetch_subscription_by_gateway_ref(
    db: AsyncSession,
    gateway_ref: str,
) -> Subscription | None:
    """Query DB for a Subscription by its gateway_ref (= session_id from gateway).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = select(Subscription).where(Subscription.gateway_ref == gateway_ref)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def _record_processed_event(db: AsyncSession, event_id: str) -> None:
    """Insert a ProcessedWebhookEvent row to mark the event as handled.

    Does NOT commit — caller is responsible for committing.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db.add(ProcessedWebhookEvent(event_id=event_id))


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
    """Render the upgrade page listing all active tiers ordered by rank.

    Queries all active tiers and the user's current active tier, then renders
    the upgrade template so the user can initiate a checkout.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N = number of active tiers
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
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Initiate a checkout session for the selected tier and redirect to gateway.

    Loads the tier by slug (404 if not found), calls create_checkout, then
    redirects the browser to the gateway checkout URL.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    stmt = select(Tier).where(Tier.slug == tier_slug, Tier.is_active.is_(True))
    result = await db.execute(stmt)
    tier = result.scalar_one_or_none()
    if tier is None:
        return RedirectResponse(url="/billing/upgrade?error=tier_not_found", status_code=303)

    settings = get_settings()
    gateway = get_gateway_client()
    _subscription, checkout_session = await create_checkout(
        db=db,
        user=user,
        tier=tier,
        gateway=gateway,
        webhook_base_url=settings.webhook_base_url,
        app_base_url=settings.app_base_url,
    )
    return RedirectResponse(url=checkout_session.checkout_url, status_code=303)


# ---------------------------------------------------------------------------
# GET /billing/success
# ---------------------------------------------------------------------------


@router.get("/success", response_class=HTMLResponse)
async def billing_success(
    request: Request,
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Render the post-payment success page.

    No DB logic here — webhook-is-truth. The webhook handler activates the
    subscription; this page merely confirms the redirect from the gateway.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "billing/success.html",
        {
            "request": request,
            "user": user,
        },
    )


# ---------------------------------------------------------------------------
# GET /billing/cancel
# ---------------------------------------------------------------------------


@router.get("/cancel", response_class=HTMLResponse)
async def billing_cancel(
    request: Request,
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Render the cancelled-payment page.

    Shown when the user cancels out of the gateway checkout flow.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "billing/cancel.html",
        {
            "request": request,
            "user": user,
        },
    )
