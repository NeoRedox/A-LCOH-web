"""Tests for billing_service use cases.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.billing_service import (
    cancel_stripe_subscription,
    create_checkout,
    get_user_active_subscription,
    get_user_active_tier,
    get_user_display_subscription,
)


def _make_db_with_result(return_value: object) -> AsyncMock:
    """Build a mock AsyncSession whose execute() returns a mock with scalar_one_or_none.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = return_value
    db.execute.return_value = result
    return db


def test_get_user_active_tier_returns_tier_when_active() -> None:
    """get_user_active_tier returns a Tier when an active subscription exists.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import asyncio

    mock_tier = MagicMock()
    db = _make_db_with_result(mock_tier)

    result = asyncio.run(get_user_active_tier(db, uuid.uuid4()))

    assert result is mock_tier


def test_get_user_active_tier_returns_none_when_no_subscription() -> None:
    """get_user_active_tier returns None when no active subscription exists.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import asyncio

    db = _make_db_with_result(None)

    result = asyncio.run(get_user_active_tier(db, uuid.uuid4()))

    assert result is None


@pytest.mark.asyncio
async def test_create_checkout_creates_subscription_and_calls_gateway() -> None:
    """create_checkout creates a pending Subscription and calls gateway.create_checkout_session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sub_id = uuid.uuid4()
    mock_sub = MagicMock()
    mock_sub.id = sub_id
    mock_sub.gateway_ref = None

    db = AsyncMock()
    db.refresh = AsyncMock(side_effect=lambda obj: None)

    mock_user = MagicMock()
    mock_user.id = uuid.uuid4()
    mock_tier = MagicMock()
    mock_tier.id = uuid.uuid4()
    mock_tier.name = "Pro"
    mock_tier.price_usd_month = 29.0

    mock_checkout = MagicMock()
    mock_checkout.session_id = "cs_test_123"
    mock_checkout.checkout_url = "https://checkout.stripe.com/test"

    gateway = AsyncMock()
    gateway.create_checkout_session = AsyncMock(return_value=mock_checkout)

    # Intercept Subscription() constructor to return our mock
    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "app.services.billing_service.Subscription", return_value=mock_sub
    ):
        subscription, checkout = await create_checkout(
            db=db,
            user=mock_user,
            tier=mock_tier,
            gateway=gateway,
            webhook_base_url="http://app:8000",
            app_base_url="http://app:6010",
            mode="payment",
            price_id="price_test_123",
        )

    gateway.create_checkout_session.assert_awaited_once()
    call_kwargs = gateway.create_checkout_session.call_args.kwargs
    assert call_kwargs["mode"] == "payment"
    assert call_kwargs["price_id"] == "price_test_123"
    assert mock_sub.gateway_ref == "cs_test_123"
    assert mock_sub.mode == "onetime"
    assert db.commit.await_count == 2


@pytest.mark.asyncio
async def test_cancel_stripe_subscription_calls_gateway_and_sets_cancelling() -> None:
    """cancel_stripe_subscription calls gateway.cancel_subscription and sets status to cancelling.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    mock_sub = MagicMock()
    mock_sub.stripe_subscription_id = "sub_test_123"
    mock_sub.status = "active"

    gateway = AsyncMock()
    gateway.cancel_subscription = AsyncMock()

    await cancel_stripe_subscription(db, mock_sub, gateway)

    gateway.cancel_subscription.assert_awaited_once_with("sub_test_123")
    assert mock_sub.status == "cancelling"
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_stripe_subscription_without_stripe_id_skips_gateway() -> None:
    """cancel_stripe_subscription skips gateway call when stripe_subscription_id is None.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    mock_sub = MagicMock()
    mock_sub.stripe_subscription_id = None
    mock_sub.status = "active"

    gateway = AsyncMock()
    gateway.cancel_subscription = AsyncMock()

    await cancel_stripe_subscription(db, mock_sub, gateway)

    gateway.cancel_subscription.assert_not_awaited()
    assert mock_sub.status == "cancelling"
