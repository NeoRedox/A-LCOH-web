"""Payment gateway client abstraction.

PaymentGatewayClient is a Protocol — implement it for any provider.
MockGatewayClient talks to the mock_payments app.
To swap for Stripe: implement StripeGatewayClient satisfying the same Protocol.
Change LCOH_GATEWAY_BASE_URL env var to point at Stripe. Zero other changes.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import httpx


@dataclass
class CheckoutSession:
    """Result of creating a gateway checkout session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    session_id: str
    checkout_url: str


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
    ) -> CheckoutSession: ...

    def verify_webhook_signature(
        self, payload: bytes, signature_header: str
    ) -> bool: ...


class MockGatewayClient:
    """PaymentGatewayClient implementation for the local mock_payments app.

    # Cyclomatic complexity: 2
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
    ) -> CheckoutSession:
        """POST to mock gateway to create a payment session.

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
                },
            )
            resp.raise_for_status()
            data = resp.json()
        return CheckoutSession(
            session_id=data["session_id"],
            checkout_url=data["checkout_url"],
        )

    def verify_webhook_signature(
        self, payload: bytes, signature_header: str
    ) -> bool:
        """Verify HMAC-SHA256 signature from X-Gateway-Signature header.

        Uses hmac.compare_digest to prevent timing attacks.

        # Cyclomatic complexity: 2
        # Algorithmic complexity: O(N) where N = len(payload)
        """
        if not signature_header:
            return False
        mac = hmac.new(
            self._webhook_secret.encode("utf-8"), payload, hashlib.sha256
        )
        expected = f"sha256={mac.hexdigest()}"
        return hmac.compare_digest(expected, signature_header)


def get_gateway_client() -> MockGatewayClient:
    """Return a configured gateway client from app settings.

    Swap implementation here when integrating a real provider.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.config import get_settings
    s = get_settings()
    return MockGatewayClient(
        base_url=s.gateway_base_url,
        webhook_secret=s.gateway_webhook_secret,
    )
