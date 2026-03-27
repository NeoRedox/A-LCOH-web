"""Unit tests for PaymentGatewayClient and MockGatewayClient."""
from __future__ import annotations

import hashlib
import hmac
import inspect

from app.services.gateway_client import CheckoutSession, MockGatewayClient


def test_checkout_session_dataclass() -> None:
    """CheckoutSession has session_id and checkout_url fields."""
    cs = CheckoutSession(session_id="pi_abc", checkout_url="http://example.com/pay/pi_abc")
    assert cs.session_id == "pi_abc"
    assert cs.checkout_url == "http://example.com/pay/pi_abc"


def test_verify_webhook_signature_valid() -> None:
    """MockGatewayClient.verify_webhook_signature accepts a correct signature."""
    secret = "test-secret"
    client = MockGatewayClient(base_url="http://localhost", webhook_secret=secret)
    payload = b'{"event":"payment.succeeded"}'
    mac = hmac.new(secret.encode(), payload, hashlib.sha256)
    header = f"sha256={mac.hexdigest()}"
    assert client.verify_webhook_signature(payload, header) is True


def test_verify_webhook_signature_wrong_secret() -> None:
    """MockGatewayClient rejects signature made with a different secret."""
    client = MockGatewayClient(base_url="http://localhost", webhook_secret="correct")
    payload = b'{"event":"payment.succeeded"}'
    mac = hmac.new(b"wrong", payload, hashlib.sha256)
    header = f"sha256={mac.hexdigest()}"
    assert client.verify_webhook_signature(payload, header) is False


def test_verify_webhook_signature_empty_header() -> None:
    """MockGatewayClient rejects empty signature header."""
    client = MockGatewayClient(base_url="http://localhost", webhook_secret="secret")
    assert client.verify_webhook_signature(b"data", "") is False


def test_mock_gateway_client_is_protocol_compatible() -> None:
    """MockGatewayClient satisfies the PaymentGatewayClient Protocol."""
    from app.services.gateway_client import PaymentGatewayClient
    client = MockGatewayClient(base_url="http://localhost", webhook_secret="s")
    assert isinstance(client, PaymentGatewayClient)
    assert inspect.iscoroutinefunction(client.create_checkout_session)
    assert callable(client.verify_webhook_signature)
