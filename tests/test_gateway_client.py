"""Tests for PaymentGatewayClient Protocol and MockGatewayClient.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import pytest

from app.services.gateway_client import (
    CheckoutSession,
    MockGatewayClient,
    NormalizedWebhookEvent,
    PaymentGatewayClient,
)

_SECRET = "whsec_test_secret"


def _make_sig(payload: bytes, secret: str) -> str:
    """Build X-Gateway-Signature header value.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N = len(payload)
    """
    mac = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def _build_payload(event: str = "payment.succeeded") -> bytes:
    """Build a minimal mock_payments webhook payload.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return json.dumps({
        "id": f"evt_{uuid.uuid4().hex}",
        "event": event,
        "session_id": f"pi_{uuid.uuid4().hex}",
    }).encode()


def test_mock_client_satisfies_protocol() -> None:
    """MockGatewayClient is a runtime-checkable PaymentGatewayClient.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    client = MockGatewayClient(base_url="http://mock:8000", webhook_secret=_SECRET)
    assert isinstance(client, PaymentGatewayClient)


def test_parse_webhook_event_valid_signature() -> None:
    """Valid X-Gateway-Signature → returns NormalizedWebhookEvent.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    payload = _build_payload("payment.succeeded")
    sig = _make_sig(payload, _SECRET)
    client = MockGatewayClient(base_url="http://mock:8000", webhook_secret=_SECRET)

    result = client.parse_webhook_event(payload, {"x-gateway-signature": sig})

    assert isinstance(result, NormalizedWebhookEvent)
    assert result.event_type == "payment.succeeded"
    assert result.session_id != ""


def test_parse_webhook_event_invalid_signature_raises() -> None:
    """Invalid X-Gateway-Signature → raises ValueError.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    payload = _build_payload()
    client = MockGatewayClient(base_url="http://mock:8000", webhook_secret=_SECRET)

    with pytest.raises(ValueError):
        client.parse_webhook_event(payload, {"x-gateway-signature": "sha256=badhash"})


def test_parse_webhook_event_missing_signature_raises() -> None:
    """Missing X-Gateway-Signature header → raises ValueError.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    payload = _build_payload()
    client = MockGatewayClient(base_url="http://mock:8000", webhook_secret=_SECRET)

    with pytest.raises(ValueError):
        client.parse_webhook_event(payload, {})


def test_checkout_session_dataclass() -> None:
    """CheckoutSession stores session_id and checkout_url.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    cs = CheckoutSession(session_id="cs_test", checkout_url="https://checkout.stripe.com/test")
    assert cs.session_id == "cs_test"
    assert cs.checkout_url == "https://checkout.stripe.com/test"
