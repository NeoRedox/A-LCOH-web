"""Unit tests for billing_service module.

Behavioral tests using AsyncMock/MagicMock — no real DB or HTTP.
"""
from __future__ import annotations

import inspect
import uuid
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from app.services.billing_service import (
    cancel_subscription,
    create_checkout,
    get_user_active_tier,
)
from app.services.gateway_client import CheckoutSession


# ---------------------------------------------------------------------------
# Structural tests (preserved)
# ---------------------------------------------------------------------------


def test_billing_service_functions_are_async() -> None:
    """All billing service functions are async."""
    assert inspect.iscoroutinefunction(create_checkout)
    assert inspect.iscoroutinefunction(get_user_active_tier)
    assert inspect.iscoroutinefunction(cancel_subscription)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_db() -> AsyncMock:
    """Return a minimal AsyncSession mock with async execute/commit/refresh.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    db.add = MagicMock()
    return db


# ---------------------------------------------------------------------------
# get_user_active_tier
# ---------------------------------------------------------------------------


async def test_get_user_active_tier_returns_tier_when_active_subscription_exists() -> None:
    """get_user_active_tier returns the Tier when an active subscription exists."""
    db = _make_db()
    expected_tier = MagicMock()
    # db.execute() → result; result.scalar_one_or_none() → expected_tier
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = expected_tier
    db.execute.return_value = mock_result

    tier = await get_user_active_tier(db, uuid.uuid4())

    assert tier is expected_tier
    db.execute.assert_awaited_once()


async def test_get_user_active_tier_returns_none_when_no_active_subscription() -> None:
    """get_user_active_tier returns None when no active subscription row exists."""
    db = _make_db()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    db.execute.return_value = mock_result

    tier = await get_user_active_tier(db, uuid.uuid4())

    assert tier is None


# ---------------------------------------------------------------------------
# create_checkout
# ---------------------------------------------------------------------------


async def test_create_checkout_commits_twice_and_calls_gateway() -> None:
    """create_checkout commits once before and once after the gateway call."""
    db = _make_db()

    subscription = MagicMock()
    subscription.id = uuid.uuid4()

    # db.refresh populates the subscription object — no return value needed
    db.refresh = AsyncMock()

    # We need db.add to produce the subscription on refresh.
    # Simulate: after add+commit+refresh the subscription has an id.
    # We pass the subscription object in via tier mock used in Subscription(...)
    # but since Subscription is constructed inside the function we mock db instead.

    user = MagicMock()
    user.id = uuid.uuid4()

    tier = MagicMock()
    tier.id = uuid.uuid4()
    tier.price_usd_month = 9.99
    tier.name = "Pro"
    tier.slug = "pro"

    fake_checkout = CheckoutSession(session_id="sess_abc", checkout_url="https://pay.example.com/abc")
    gateway = AsyncMock()
    gateway.create_checkout_session = AsyncMock(return_value=fake_checkout)

    # Patch Subscription constructor to return our controlled mock
    import app.services.billing_service as svc_module
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(svc_module, "Subscription", lambda **kwargs: subscription)

        result_sub, result_checkout = await create_checkout(
            db=db,
            user=user,
            tier=tier,
            gateway=gateway,
            webhook_base_url="https://webhook.example.com",
            app_base_url="https://app.example.com",
        )

    # Two commits: one after add, one after gateway_ref assignment
    assert db.commit.await_count == 2
    gateway.create_checkout_session.assert_awaited_once()

    call_kwargs = gateway.create_checkout_session.call_args.kwargs
    assert call_kwargs["external_ref"] == str(subscription.id)
    assert call_kwargs["amount_usd"] == float(tier.price_usd_month)
    assert call_kwargs["webhook_url"] == "https://webhook.example.com/billing/webhook"
    assert call_kwargs["success_url"].startswith("https://app.example.com/billing/success")

    assert result_checkout is fake_checkout
    assert subscription.gateway_ref == fake_checkout.session_id


# ---------------------------------------------------------------------------
# cancel_subscription
# ---------------------------------------------------------------------------


async def test_cancel_subscription_sets_status_and_commits() -> None:
    """cancel_subscription sets status to 'cancelled' and commits exactly once."""
    db = _make_db()
    subscription = MagicMock()
    subscription.status = "active"

    await cancel_subscription(db, subscription)

    assert subscription.status == "cancelled"
    db.commit.assert_awaited_once()
