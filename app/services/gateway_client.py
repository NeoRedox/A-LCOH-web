"""Payment gateway client abstraction.

PaymentGatewayClient is a Protocol — implement it for any provider.
MockGatewayClient talks to the mock_payments app.
get_gateway_client() returns StripeGatewayClient when LCOH_STRIPE_SECRET_KEY is set,
otherwise falls back to MockGatewayClient.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional, Protocol, runtime_checkable

import httpx


@dataclass
class CheckoutSession:
    """Result of creating a gateway checkout session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    session_id: str
    checkout_url: str


@dataclass
class NormalizedWebhookEvent:
    """Provider-agnostic webhook event returned by parse_webhook_event.

    session_id: primary DB lookup key.
      - For checkout.session.completed: the Checkout Session ID (cs_...) — matches
        initial gateway_ref. The handler updates gateway_ref to sub_... for recurring
        after activation using stripe_subscription_id.
      - For invoice.paid, invoice.payment_failed, customer.subscription.deleted:
        the Subscription ID (sub_...) — matches the updated gateway_ref.
    stripe_subscription_id: sub_... for recurring checkout.session.completed; None otherwise.
    stripe_customer_id: cus_... for recurring checkout.session.completed; None otherwise.
    mode: "payment" or "subscription" — populated for payment.succeeded events.
    period_end: new current_period_end — populated for subscription.renewed events.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    event_id: str
    event_type: str
    session_id: str
    stripe_subscription_id: Optional[str] = field(default=None)
    stripe_customer_id: Optional[str] = field(default=None)
    mode: Optional[str] = field(default=None)
    period_end: Optional[datetime] = field(default=None)


@runtime_checkable
class PaymentGatewayClient(Protocol):
    """Interface that all payment gateway clients must satisfy.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    async def create_checkout_session(
        self,
        external_ref: str,
        amount_usd: float,
        description: str,
        webhook_url: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        mode: str,
        price_id: str,
    ) -> CheckoutSession: ...

    def parse_webhook_event(
        self, raw_body: bytes, headers: dict[str, str]
    ) -> NormalizedWebhookEvent: ...
    # Raises ValueError if signature is invalid or missing.

    async def cancel_subscription(
        self, stripe_subscription_id: str
    ) -> None: ...


class MockGatewayClient:
    """PaymentGatewayClient implementation for the local mock_payments app.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """

    def __init__(self, base_url: str, webhook_secret: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._webhook_secret = webhook_secret

    async def create_checkout_session(
        self,
        external_ref: str,
        amount_usd: float,
        description: str,
        webhook_url: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        mode: str,
        price_id: str,
    ) -> CheckoutSession:
        """POST to mock gateway to create a payment session.

        mode and price_id are forwarded to the mock but ignored by it.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{self._base_url}/api/v1/checkout/sessions",
                json={
                    "external_ref": external_ref,
                    "amount_usd": amount_usd,
                    "description": description,
                    "webhook_url": webhook_url,
                    "success_url": success_url,
                    "cancel_url": cancel_url,
                    "metadata": metadata,
                    "mode": mode,
                    "price_id": price_id,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        return CheckoutSession(
            session_id=data["session_id"],
            checkout_url=data["checkout_url"],
        )

    def parse_webhook_event(
        self, raw_body: bytes, headers: dict[str, str]
    ) -> NormalizedWebhookEvent:
        """Verify HMAC-SHA256 from X-Gateway-Signature and parse mock payload.

        Raises ValueError if signature is missing or invalid.

        # Cyclomatic complexity: 3
        # Algorithmic complexity: O(N) where N = len(raw_body)
        """
        sig_header = headers.get("x-gateway-signature", "")
        if not sig_header:
            raise ValueError("Missing X-Gateway-Signature header")
        mac = hmac.new(
            self._webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
        )
        expected = f"sha256={mac.hexdigest()}"
        if not hmac.compare_digest(expected, sig_header):
            raise ValueError("Invalid HMAC signature")
        payload: dict[str, Any] = json.loads(raw_body)
        return NormalizedWebhookEvent(
            event_id=payload["id"],
            event_type=payload["event"],
            session_id=payload.get("session_id", ""),
        )

    async def cancel_subscription(self, stripe_subscription_id: str) -> None:
        """No-op for mock gateway — cancellations are simulated via webhooks.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """


def get_gateway_client() -> PaymentGatewayClient:
    """Return a configured gateway client.

    Returns StripeGatewayClient when LCOH_STRIPE_SECRET_KEY is set,
    otherwise falls back to MockGatewayClient.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    from app.config import get_settings
    s = get_settings()
    if s.stripe_secret_key:
        from app.services.stripe_client import StripeGatewayClient
        return StripeGatewayClient(
            api_key=s.stripe_secret_key,
            webhook_secret=s.stripe_webhook_secret,
        )
    return MockGatewayClient(
        base_url=s.gateway_base_url,
        webhook_secret=s.gateway_webhook_secret,
    )
