"""Stripe payment gateway client.

Implements PaymentGatewayClient Protocol for Stripe Checkout.
Signature verification and payload parsing happen atomically in parse_webhook_event.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

import stripe

from app.services.gateway_client import CheckoutSession, NormalizedWebhookEvent

_logger = logging.getLogger(__name__)

_EVENT_TYPE_MAP: dict[str, str] = {
    "checkout.session.completed": "payment.succeeded",
    "checkout.session.expired": "payment.cancelled",
    "invoice.paid": "subscription.renewed",
    "invoice.payment_failed": "payment.failed",
    "customer.subscription.deleted": "subscription.deleted",
}


class StripeGatewayClient:
    """PaymentGatewayClient implementation backed by Stripe Checkout.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1) per operation
    """

    def __init__(self, api_key: str, webhook_secret: str) -> None:
        stripe.api_key = api_key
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
        """Create a Stripe Checkout Session.

        amount_usd and description are unused (price determined by price_id).

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        session = await asyncio.to_thread(
            stripe.checkout.Session.create,
            mode=mode,
            line_items=[{"price": price_id, "quantity": 1}],
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={**metadata, "external_ref": external_ref},
            client_reference_id=external_ref,
        )
        return CheckoutSession(session_id=session.id, checkout_url=session.url)

    def parse_webhook_event(
        self, raw_body: bytes, headers: dict[str, str]
    ) -> NormalizedWebhookEvent:
        """Verify Stripe-Signature and parse event into NormalizedWebhookEvent.

        Raises ValueError if signature verification fails.

        # Cyclomatic complexity: 2
        # Algorithmic complexity: O(N) where N = len(raw_body)
        """
        sig_header = headers.get("stripe-signature", "")
        try:
            event = stripe.Webhook.construct_event(
                raw_body, sig_header, self._webhook_secret
            )
        except stripe.error.SignatureVerificationError as exc:
            raise ValueError(f"Invalid Stripe signature: {exc}") from exc
        return _normalize_stripe_event(event)

    async def cancel_subscription(self, stripe_subscription_id: str) -> None:
        """Set cancel_at_period_end=True on the Stripe subscription.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        await asyncio.to_thread(
            stripe.Subscription.modify,
            stripe_subscription_id,
            cancel_at_period_end=True,
        )


def _normalize_stripe_event(event: Any) -> NormalizedWebhookEvent:
    """Map a Stripe event to a NormalizedWebhookEvent.

    For checkout.session.completed: session_id = cs_... (matches initial gateway_ref).
    The billing webhook handler updates gateway_ref → sub_... for recurring after activation.
    For invoice/subscription events: session_id = sub_... (matches updated gateway_ref).

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(1)
    """
    internal_type = _EVENT_TYPE_MAP.get(event.type, event.type)
    data = event.data.object

    if event.type == "checkout.session.completed":
        return NormalizedWebhookEvent(
            event_id=event.id,
            event_type=internal_type,
            session_id=data.id,
            stripe_subscription_id=data.get("subscription") or None,
            stripe_customer_id=data.get("customer") or None,
            mode=data.mode,
        )
    if event.type in ("invoice.paid", "invoice.payment_failed"):
        period_end: datetime | None = None
        if event.type == "invoice.paid":
            lines = data.lines.data
            if lines:
                period_end = datetime.fromtimestamp(
                    lines[0].period.end, tz=timezone.utc
                )
        return NormalizedWebhookEvent(
            event_id=event.id,
            event_type=internal_type,
            session_id=data.subscription,
            period_end=period_end,
        )
    if event.type == "customer.subscription.deleted":
        return NormalizedWebhookEvent(
            event_id=event.id,
            event_type=internal_type,
            session_id=data.id,
        )
    if event.type == "checkout.session.expired":
        return NormalizedWebhookEvent(
            event_id=event.id,
            event_type=internal_type,
            session_id=data.id,
        )
    return NormalizedWebhookEvent(
        event_id=event.id,
        event_type=internal_type,
        session_id="",
    )
