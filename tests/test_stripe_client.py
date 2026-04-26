"""Tests for StripeGatewayClient and _normalize_stripe_event.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
import stripe

from app.services.gateway_client import NormalizedWebhookEvent


def test_parse_webhook_event_invalid_signature_raises_value_error() -> None:
    """Invalid Stripe-Signature → raises ValueError.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import StripeGatewayClient

    client = StripeGatewayClient(api_key="sk_test_123", webhook_secret="whsec_test")
    with patch(
        "stripe.Webhook.construct_event",
        side_effect=stripe.error.SignatureVerificationError("bad", "hdr"),
    ):
        with pytest.raises(ValueError, match="Invalid Stripe signature"):
            client.parse_webhook_event(b"payload", {"stripe-signature": "bad"})


def test_parse_webhook_event_valid_returns_normalized() -> None:
    """Valid Stripe-Signature → returns NormalizedWebhookEvent.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import StripeGatewayClient

    client = StripeGatewayClient(api_key="sk_test_123", webhook_secret="whsec_test")
    mock_event = MagicMock()
    mock_event.id = "evt_abc"
    mock_event.type = "checkout.session.completed"
    mock_event.data.object.id = "cs_test"
    mock_event.data.object.get.side_effect = lambda k: {"subscription": None, "customer": "cus_1"}.get(k)
    mock_event.data.object.mode = "payment"

    with patch("stripe.Webhook.construct_event", return_value=mock_event):
        result = client.parse_webhook_event(b"payload", {"stripe-signature": "t=1,v1=sig"})

    assert result.event_id == "evt_abc"
    assert result.event_type == "payment.succeeded"
    assert result.session_id == "cs_test"
    assert result.mode == "payment"


def test_normalize_checkout_session_completed_payment() -> None:
    """checkout.session.completed (mode=payment) → payment.succeeded, no stripe_subscription_id.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import _normalize_stripe_event

    event = MagicMock()
    event.id = "evt_1"
    event.type = "checkout.session.completed"
    event.data.object.id = "cs_abc"
    event.data.object.get.side_effect = lambda k: {"subscription": None, "customer": "cus_x"}.get(k)
    event.data.object.mode = "payment"

    result = _normalize_stripe_event(event)

    assert result.event_type == "payment.succeeded"
    assert result.session_id == "cs_abc"
    assert result.stripe_subscription_id is None
    assert result.mode == "payment"


def test_normalize_checkout_session_completed_subscription() -> None:
    """checkout.session.completed (mode=subscription) → payment.succeeded with stripe_subscription_id.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import _normalize_stripe_event

    event = MagicMock()
    event.id = "evt_2"
    event.type = "checkout.session.completed"
    event.data.object.id = "cs_xyz"
    event.data.object.get.side_effect = lambda k: {"subscription": "sub_123", "customer": "cus_1"}.get(k)
    event.data.object.mode = "subscription"

    result = _normalize_stripe_event(event)

    assert result.event_type == "payment.succeeded"
    assert result.session_id == "cs_xyz"
    assert result.stripe_subscription_id == "sub_123"
    assert result.mode == "subscription"


def test_normalize_invoice_paid_extracts_period_end() -> None:
    """invoice.paid → subscription.renewed with period_end from invoice lines.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import _normalize_stripe_event

    event = MagicMock()
    event.id = "evt_3"
    event.type = "invoice.paid"
    event.data.object.subscription = "sub_abc"
    line = MagicMock()
    line.period.end = 1748736000  # 2025-06-01T00:00:00Z
    event.data.object.lines.data = [line]

    result = _normalize_stripe_event(event)

    assert result.event_type == "subscription.renewed"
    assert result.session_id == "sub_abc"
    assert result.period_end is not None
    assert result.period_end.tzinfo == timezone.utc


def test_normalize_subscription_deleted() -> None:
    """customer.subscription.deleted → subscription.deleted.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import _normalize_stripe_event

    event = MagicMock()
    event.id = "evt_4"
    event.type = "customer.subscription.deleted"
    event.data.object.id = "sub_del"

    result = _normalize_stripe_event(event)

    assert result.event_type == "subscription.deleted"
    assert result.session_id == "sub_del"


def test_normalize_checkout_session_expired() -> None:
    """checkout.session.expired → payment.cancelled with cs_... as session_id.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import _normalize_stripe_event

    event = MagicMock()
    event.id = "evt_5"
    event.type = "checkout.session.expired"
    event.data.object.id = "cs_expired"

    result = _normalize_stripe_event(event)

    assert result.event_type == "payment.cancelled"
    assert result.session_id == "cs_expired"


def test_normalize_invoice_payment_failed() -> None:
    """invoice.payment_failed → payment.failed with sub_... as session_id.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.stripe_client import _normalize_stripe_event

    event = MagicMock()
    event.id = "evt_6"
    event.type = "invoice.payment_failed"
    event.data.object.subscription = "sub_fail"
    event.data.object.lines.data = []

    result = _normalize_stripe_event(event)

    assert result.event_type == "payment.failed"
    assert result.session_id == "sub_fail"
