# Stripe Payment Integration — A_LCOH Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `MockGatewayClient` with `StripeGatewayClient`, adding one-time and recurring subscription modes with a complete UX for plan selection, activation feedback, and subscription management.

**Architecture:** The existing `PaymentGatewayClient` Protocol is extended with `parse_webhook_event` and `cancel_subscription`; `verify_webhook_signature` is absorbed into `parse_webhook_event`. `StripeGatewayClient` satisfies this Protocol. `get_gateway_client()` returns Stripe when `LCOH_STRIPE_SECRET_KEY` is set, otherwise falls back to `MockGatewayClient`. An additive Alembic migration adds 5 nullable columns — zero destructive risk.

**Tech Stack:** Python `stripe` SDK, FastAPI, SQLAlchemy async, Alembic, Jinja2, Bootstrap 5, Celery beat

**Design deviation from spec — subscription cancellation status:**
The spec says `POST /billing/cancel` sets `status = "cancelled"` immediately. This would revoke access at once, contradicting the spec's own "Plan cancelled. Access until {date}" account display. This plan uses `status = "cancelling"` instead: user retains access until `current_period_end`, and the `customer.subscription.deleted` webhook (fired by Stripe at period end) sets `status = "cancelled"`. `get_user_active_tier` and `get_user_active_subscription` are updated to treat "cancelling" as active.

---

## File Map

**Create:**
- `app/services/stripe_client.py` — StripeGatewayClient + `_normalize_stripe_event`
- `alembic/versions/<rev>_add_stripe_billing_columns.py` — additive migration
- `tests/test_stripe_client.py` — unit tests for StripeGatewayClient
- `app/tasks/expiry_reminder.py` — daily Celery task for expiry emails

**Modify:**
- `requirements.txt` — add `stripe`
- `app/services/gateway_client.py` — Protocol extension, `NormalizedWebhookEvent`, `MockGatewayClient` update, factory update
- `app/config.py` — 3 new Stripe env var fields
- `app/models/tier.py` — add `stripe_price_id_onetime`, `stripe_price_id_recurring`
- `app/models/subscription.py` — add `mode`, `stripe_customer_id`, `stripe_subscription_id`
- `app/services/billing_service.py` — update `create_checkout`, add `cancel_stripe_subscription`, update active queries to include "cancelling", add `get_user_display_subscription`
- `app/routers/billing.py` — rewrite webhook handler, update upgrade POST, update success GET, add `activation-status`, add `cancel-subscription`
- `app/routers/account.py` — use `get_user_display_subscription`, pass `now` to template
- `app/services/email_service.py` — add 5 billing email functions
- `app/worker.py` — add expiry reminder to Celery beat schedule
- `app/templates/billing/upgrade.html` — mode toggle + Bootstrap confirmation modal
- `app/templates/billing/success.html` — JS activation polling
- `app/templates/account/index.html` — rich subscription panel + cancel modal
- `tests/test_gateway_client.py` — update for new MockGatewayClient interface
- `tests/test_billing_webhook.py` — update for new webhook handler
- `tests/test_billing_service.py` — update for new `create_checkout` signature

---

## Task 1: Add stripe dependency

**Files:**
- Modify: `requirements.txt`

- [ ] **Step 1: Add stripe to requirements.txt**

In `requirements.txt`, after the `httpx==0.28.*` line, add:

```
stripe>=7.0.0
```

- [ ] **Step 2: Rebuild the Docker image**

```bash
docker compose -f docker-compose.dev.yml build lcoh-web
```

Expected: build succeeds, `stripe` package installed.

- [ ] **Step 3: Verify import works**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web python -c "import stripe; print(stripe.__version__)"
```

Expected: prints a version number like `7.x.x`.

- [ ] **Step 4: Commit**

```bash
git add requirements.txt
git commit -m "deps: add stripe>=7.0.0"
```

---

## Task 2: Extend PaymentGatewayClient Protocol + update MockGatewayClient

**Files:**
- Modify: `app/services/gateway_client.py`
- Modify: `tests/test_gateway_client.py`

- [ ] **Step 1: Write failing tests for the new MockGatewayClient interface**

Replace the content of `tests/test_gateway_client.py` with:

```python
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
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_gateway_client.py -v
```

Expected: FAIL — `NormalizedWebhookEvent` does not exist, `parse_webhook_event` not found.

- [ ] **Step 3: Rewrite `app/services/gateway_client.py`**

Replace the entire file with:

```python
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
```

- [ ] **Step 4: Run tests — expect pass**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_gateway_client.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Run full test suite to check for regressions**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest -v 2>&1 | tail -30
```

Expected: tests that previously called `verify_webhook_signature` or passed the old `create_checkout_session` signature will now FAIL. Those tests live in `test_billing_webhook.py` and `test_billing_service.py` — they will be fixed in Tasks 9 and 7 respectively.

- [ ] **Step 6: Commit**

```bash
git add app/services/gateway_client.py tests/test_gateway_client.py
git commit -m "feat: extend PaymentGatewayClient Protocol with parse_webhook_event + cancel_subscription"
```

---

## Task 3: Add Stripe config fields

**Files:**
- Modify: `app/config.py`

- [ ] **Step 1: Write a failing test for Stripe config fields**

In `tests/test_config.py`, add these three test cases (insert after the existing gateway tests):

```python
def test_stripe_secret_key_defaults_empty() -> None:
    """LCOH_STRIPE_SECRET_KEY defaults to empty string.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import os
    os.environ.pop("LCOH_STRIPE_SECRET_KEY", None)
    from app.config import get_settings
    assert get_settings().stripe_secret_key == ""


def test_stripe_webhook_secret_defaults_empty() -> None:
    """LCOH_STRIPE_WEBHOOK_SECRET defaults to empty string.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import os
    os.environ.pop("LCOH_STRIPE_WEBHOOK_SECRET", None)
    from app.config import get_settings
    assert get_settings().stripe_webhook_secret == ""


def test_stripe_publishable_key_defaults_empty() -> None:
    """LCOH_STRIPE_PUBLISHABLE_KEY defaults to empty string.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import os
    os.environ.pop("LCOH_STRIPE_PUBLISHABLE_KEY", None)
    from app.config import get_settings
    assert get_settings().stripe_publishable_key == ""
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_config.py -k "stripe" -v
```

Expected: AttributeError — `Settings` has no attribute `stripe_secret_key`.

- [ ] **Step 3: Add the three fields to `app/config.py`**

After the `email_from` field (line ~120), insert:

```python
    stripe_secret_key: str = field(
        default_factory=lambda: os.environ.get("LCOH_STRIPE_SECRET_KEY", "")
    )
    stripe_webhook_secret: str = field(
        default_factory=lambda: os.environ.get("LCOH_STRIPE_WEBHOOK_SECRET", "")
    )
    stripe_publishable_key: str = field(
        default_factory=lambda: os.environ.get("LCOH_STRIPE_PUBLISHABLE_KEY", "")
    )
```

- [ ] **Step 4: Run tests — expect pass**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_config.py -k "stripe" -v
```

Expected: all 3 PASS.

- [ ] **Step 5: Commit**

```bash
git add app/config.py tests/test_config.py
git commit -m "feat: add Stripe env var fields to Settings"
```

---

## Task 4: Create StripeGatewayClient

**Files:**
- Create: `app/services/stripe_client.py`
- Create: `tests/test_stripe_client.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_stripe_client.py`:

```python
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
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_stripe_client.py -v
```

Expected: ModuleNotFoundError — `stripe_client` does not exist yet.

- [ ] **Step 3: Create `app/services/stripe_client.py`**

```python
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
```

- [ ] **Step 4: Run tests — expect pass**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_stripe_client.py -v
```

Expected: all 8 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add app/services/stripe_client.py tests/test_stripe_client.py
git commit -m "feat: add StripeGatewayClient implementing PaymentGatewayClient Protocol"
```

---

## Task 5: DB migration + model updates

**Files:**
- Create: `alembic/versions/<rev>_add_stripe_billing_columns.py`
- Modify: `app/models/tier.py`
- Modify: `app/models/subscription.py`

- [ ] **Step 1: Generate the migration file**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web alembic revision \
  --autogenerate -m "add_stripe_billing_columns"
```

This generates a new file under `alembic/versions/`. Autogenerate detects no schema changes yet (models unchanged). Open the generated file and replace `upgrade()` and `downgrade()` with the content below.

- [ ] **Step 2: Write the migration body**

In the generated `alembic/versions/*_add_stripe_billing_columns.py`, replace the upgrade/downgrade functions with:

```python
import sqlalchemy as sa


def upgrade() -> None:
    op.add_column("tiers", sa.Column("stripe_price_id_onetime", sa.Text(), nullable=True))
    op.add_column("tiers", sa.Column("stripe_price_id_recurring", sa.Text(), nullable=True))
    op.add_column("subscriptions", sa.Column("mode", sa.Text(), nullable=True))
    op.add_column("subscriptions", sa.Column("stripe_customer_id", sa.Text(), nullable=True))
    op.add_column("subscriptions", sa.Column("stripe_subscription_id", sa.Text(), nullable=True))
    op.create_unique_constraint(
        "uq_subscriptions_stripe_subscription_id",
        "subscriptions",
        ["stripe_subscription_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_subscriptions_stripe_subscription_id", "subscriptions", type_="unique"
    )
    op.drop_column("subscriptions", "stripe_subscription_id")
    op.drop_column("subscriptions", "stripe_customer_id")
    op.drop_column("subscriptions", "mode")
    op.drop_column("tiers", "stripe_price_id_recurring")
    op.drop_column("tiers", "stripe_price_id_onetime")
```

- [ ] **Step 3: Update `app/models/tier.py` — add two columns**

After the `is_active` mapped column, add:

```python
    stripe_price_id_onetime: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
    stripe_price_id_recurring: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
```

The import at the top already has `Optional` (check; add `from typing import Optional` if missing).

- [ ] **Step 4: Update `app/models/subscription.py` — add three columns**

After the `current_period_end` mapped column, add:

```python
    mode: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # "onetime" | "recurring"
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
    stripe_subscription_id: Mapped[Optional[str]] = mapped_column(
        Text, unique=True, nullable=True
    )
```

- [ ] **Step 5: Run the migration**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web alembic upgrade head
```

Expected: migration runs, 5 columns added, unique constraint created.

- [ ] **Step 6: Verify columns exist**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web python -c "
from sqlalchemy import create_engine, inspect
from app.config import get_settings
s = get_settings()
url = s.database_url.replace('postgresql+asyncpg', 'postgresql+psycopg2')
engine = create_engine(url)
inspector = inspect(engine)
cols = {c['name'] for c in inspector.get_columns('subscriptions')}
assert 'mode' in cols and 'stripe_subscription_id' in cols, cols
print('OK:', cols)
"
```

Expected: prints OK with column names including new ones.

- [ ] **Step 7: Commit**

```bash
git add alembic/versions/ app/models/tier.py app/models/subscription.py
git commit -m "feat: additive migration — add Stripe billing columns to tiers and subscriptions"
```

---

## Task 6: Update billing_service

**Files:**
- Modify: `app/services/billing_service.py`
- Modify: `tests/test_billing_service.py`

- [ ] **Step 1: Write failing tests for the updated service**

In `tests/test_billing_service.py`, locate the `test_create_checkout_*` tests and update them to pass `mode` and `price_id`. Also add tests for new functions. Replace the file with:

```python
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
```

- [ ] **Step 2: Run tests — expect failures**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_billing_service.py -v
```

Expected: failures on `create_checkout` (wrong signature) and missing `cancel_stripe_subscription` / `get_user_display_subscription`.

- [ ] **Step 3: Rewrite `app/services/billing_service.py`**

Replace the entire file:

```python
"""Billing use cases: checkout creation, subscription queries, cancellation.

All database I/O is explicit via the db parameter.
No I/O in domain logic — follows Clean Architecture.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.services.gateway_client import CheckoutSession, PaymentGatewayClient


async def get_user_active_tier(
    db: AsyncSession, user_id: uuid.UUID
) -> Optional[Tier]:
    """Return the user's current active or cancelling non-expired tier, or None.

    Treats 'cancelling' as active so users retain access until current_period_end.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(tz=timezone.utc)
    stmt = (
        select(Tier)
        .join(Subscription, Subscription.tier_id == Tier.id)
        .where(
            Subscription.user_id == user_id,
            Subscription.status.in_(["active", "cancelling"]),
            Subscription.current_period_end > now,
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_active_subscription(
    db: AsyncSession, user_id: uuid.UUID
) -> Optional[Subscription]:
    """Return the user's current active or cancelling non-expired Subscription, or None.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(tz=timezone.utc)
    stmt = (
        select(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.status.in_(["active", "cancelling"]),
            Subscription.current_period_end > now,
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_display_subscription(
    db: AsyncSession, user_id: uuid.UUID
) -> Optional[Subscription]:
    """Return the most recent non-expired subscription for account-page display.

    Same as get_user_active_subscription — provided as an explicit alias to make
    the intent at call sites clear.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return await get_user_active_subscription(db, user_id)


async def create_checkout(
    db: AsyncSession,
    user: User,
    tier: Tier,
    gateway: PaymentGatewayClient,
    webhook_base_url: str,
    app_base_url: str,
    mode: Literal["payment", "subscription"],
    price_id: str,
) -> tuple[Subscription, CheckoutSession]:
    """Create a pending Subscription and initiate a gateway checkout session.

    Order is race-safe:
    1. Create Subscription (pending) → commit → id is external_ref
    2. Call gateway.create_checkout_session()
    3. Update subscription.gateway_ref → commit

    mode "payment" stores "onetime" in subscription.mode; "subscription" stores "recurring".

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    db_mode = "recurring" if mode == "subscription" else "onetime"
    subscription = Subscription(
        user_id=user.id,
        tier_id=tier.id,
        status="pending",
        mode=db_mode,
    )
    db.add(subscription)
    await db.commit()
    await db.refresh(subscription)

    description = (
        f"{tier.name} — mensual" if mode == "subscription" else f"{tier.name} — pago único"
    )
    checkout = await gateway.create_checkout_session(
        external_ref=str(subscription.id),
        amount_usd=float(tier.price_usd_month),
        description=description,
        webhook_url=f"{webhook_base_url}/billing/webhook",
        success_url=f"{app_base_url}/billing/success?ref={subscription.id}",
        cancel_url=f"{app_base_url}/billing/cancel?ref={subscription.id}",
        metadata={"user_id": str(user.id), "tier_id": str(tier.id)},
        mode=mode,
        price_id=price_id,
    )

    subscription.gateway_ref = checkout.session_id
    await db.commit()
    return subscription, checkout


async def cancel_subscription(
    db: AsyncSession,
    subscription: Subscription,
) -> None:
    """Cancel a pending or active subscription (local-only, no gateway call).

    Used for mock-gateway flows where no Stripe subscription exists.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subscription.status = "cancelled"
    await db.commit()


async def cancel_stripe_subscription(
    db: AsyncSession,
    subscription: Subscription,
    gateway: PaymentGatewayClient,
) -> None:
    """Cancel via Stripe (cancel_at_period_end) and set status to 'cancelling'.

    Status becomes 'cancelling' so the user retains access until current_period_end.
    The 'customer.subscription.deleted' webhook sets it to 'cancelled' at period end.
    If stripe_subscription_id is None (mock mode), skips the gateway call.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    if subscription.stripe_subscription_id:
        await gateway.cancel_subscription(subscription.stripe_subscription_id)
    subscription.status = "cancelling"
    await db.commit()
```

- [ ] **Step 4: Run tests — expect pass**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_billing_service.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add app/services/billing_service.py tests/test_billing_service.py
git commit -m "feat: update billing_service — create_checkout accepts mode/price_id, add cancel_stripe_subscription"
```

---

## Task 7: Add billing email functions

**Files:**
- Modify: `app/services/email_service.py`

- [ ] **Step 1: Append 5 email functions to `app/services/email_service.py`**

At the end of the file, after `send_password_reset_email`, add:

```python
async def send_subscription_activated_email(
    to: str, tier_name: str, expires_at: datetime
) -> None:
    """Send subscription activation confirmation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime  # already imported at module level; here for clarity
    exp_str = expires_at.strftime("%Y-%m-%d")
    subject = "¡Tu suscripción Calicat está activa!"
    html_body = (
        f"<p>Tu suscripción al plan <strong>{tier_name}</strong> está activa.</p>"
        f"<p>Acceso hasta: <strong>{exp_str}</strong></p>"
        f'<p><a href="{_settings.app_base_url}/dashboard">Ir al dashboard →</a></p>'
    )
    text_body = f"Tu suscripción {tier_name} está activa. Acceso hasta: {exp_str}."
    await send_email(to, subject, html_body, text_body)


async def send_subscription_renewed_email(
    to: str, tier_name: str, expires_at: datetime
) -> None:
    """Send subscription renewal confirmation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    exp_str = expires_at.strftime("%Y-%m-%d")
    subject = f"Tu suscripción {tier_name} fue renovada"
    html_body = (
        f"<p>Tu suscripción al plan <strong>{tier_name}</strong> fue renovada.</p>"
        f"<p>Próxima renovación: <strong>{exp_str}</strong></p>"
    )
    text_body = f"Tu suscripción {tier_name} fue renovada. Próxima renovación: {exp_str}."
    await send_email(to, subject, html_body, text_body)


async def send_payment_failed_email(to: str, tier_name: str) -> None:
    """Send payment failure alert.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subject = "Problema con tu pago — Calicat"
    html_body = (
        f"<p>No pudimos procesar el pago de tu plan <strong>{tier_name}</strong>.</p>"
        "<p>Por favor actualiza tu método de pago para mantener tu acceso.</p>"
    )
    text_body = f"No pudimos procesar el pago de tu plan {tier_name}. Actualiza tu método de pago."
    await send_email(to, subject, html_body, text_body)


async def send_subscription_cancelled_email(
    to: str, tier_name: str, access_until: datetime
) -> None:
    """Send subscription cancellation confirmation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    until_str = access_until.strftime("%Y-%m-%d")
    subject = f"Tu suscripción {tier_name} fue cancelada"
    html_body = (
        f"<p>Tu suscripción al plan <strong>{tier_name}</strong> fue cancelada.</p>"
        f"<p>Tienes acceso hasta: <strong>{until_str}</strong></p>"
        "<p>Después de esa fecha, tu cuenta volverá al plan Free.</p>"
    )
    text_body = f"Tu suscripción {tier_name} fue cancelada. Acceso hasta: {until_str}."
    await send_email(to, subject, html_body, text_body)


async def send_expiry_reminder_email(
    to: str, tier_name: str, expires_at: datetime
) -> None:
    """Send 5-day expiry reminder.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    exp_str = expires_at.strftime("%Y-%m-%d")
    subject = f"Tu plan {tier_name} vence en 5 días"
    html_body = (
        f"<p>Tu plan <strong>{tier_name}</strong> vence el <strong>{exp_str}</strong>.</p>"
        "<p>Renueva tu suscripción para no perder el acceso.</p>"
        f'<p><a href="{_settings.app_base_url}/billing/upgrade">Renovar plan →</a></p>'
    )
    text_body = (
        f"Tu plan {tier_name} vence el {exp_str}. "
        f"Renueva en: {_settings.app_base_url}/billing/upgrade"
    )
    await send_email(to, subject, html_body, text_body)
```

Note: `email_service.py` uses a module-level `_settings = get_settings()`. Ensure `datetime` is imported at the top — it already is for `send_password_reset_email`.

- [ ] **Step 2: Verify import is clean**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web python -c "
from app.services.email_service import (
    send_subscription_activated_email,
    send_subscription_renewed_email,
    send_payment_failed_email,
    send_subscription_cancelled_email,
    send_expiry_reminder_email,
)
print('imports OK')
"
```

Expected: `imports OK`.

- [ ] **Step 3: Commit**

```bash
git add app/services/email_service.py
git commit -m "feat: add billing email functions (activated, renewed, failed, cancelled, expiry)"
```

---

## Task 8: Rewrite billing webhook handler + add new routes

**Files:**
- Modify: `app/routers/billing.py`
- Modify: `tests/test_billing_webhook.py`

- [ ] **Step 1: Write updated failing webhook tests**

Replace `tests/test_billing_webhook.py` with:

```python
"""Tests for the billing webhook endpoint and new billing routes.

Uses FastAPI dependency_overrides + patching get_gateway_client.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import json
import uuid
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.db import get_db
from app.models.processed_webhook_event import ProcessedWebhookEvent
from app.routers.billing import router as billing_router
from app.services.gateway_client import NormalizedWebhookEvent


def _make_app(mock_db: AsyncMock) -> FastAPI:
    """Build minimal FastAPI app with billing router and DB override.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-key")
    app.include_router(billing_router)

    async def _db_override() -> AsyncGenerator[AsyncMock, None]:
        yield mock_db

    app.dependency_overrides[get_db] = _db_override
    return app


def _mock_db_for_webhook(
    subscription: MagicMock | None,
    tier: MagicMock | None = None,
    user: MagicMock | None = None,
) -> AsyncMock:
    """Build mock DB with execute side_effect for webhook handler queries.

    Query order: idempotency check, subscription fetch, tier fetch, user fetch.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    db.add = MagicMock()

    idempotency_result = MagicMock()
    idempotency_result.scalar_one_or_none.return_value = None

    sub_result = MagicMock()
    sub_result.scalar_one_or_none.return_value = subscription

    tier_result = MagicMock()
    tier_result.scalar_one_or_none.return_value = tier

    user_result = MagicMock()
    user_result.scalar_one_or_none.return_value = user

    db.execute.side_effect = [idempotency_result, sub_result, tier_result, user_result]
    return db


def test_webhook_payment_succeeded_activates_subscription() -> None:
    """payment.succeeded → subscription.status = 'active', ProcessedWebhookEvent added.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    session_id = f"cs_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "pending"
    mock_sub.stripe_subscription_id = None

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.succeeded",
        session_id=session_id,
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post(
            "/billing/webhook",
            content=b"payload",
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert mock_sub.status == "active"
    assert mock_sub.current_period_end is not None
    add_calls = db.add.call_args_list
    assert any(isinstance(c.args[0], ProcessedWebhookEvent) for c in add_calls)


def test_webhook_invalid_signature_returns_400() -> None:
    """parse_webhook_event raises ValueError → 400 response.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.side_effect = ValueError("bad sig")

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 400
    assert response.json()["detail"] == "invalid signature"


def test_webhook_duplicate_event_returns_200_without_processing() -> None:
    """Duplicate event_id → 200 without touching subscription.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    db = AsyncMock()
    existing_event = MagicMock()
    idempotency_result = MagicMock()
    idempotency_result.scalar_one_or_none.return_value = existing_event
    db.execute.return_value = idempotency_result

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.succeeded",
        session_id="cs_test",
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    db.commit.assert_not_awaited()


def test_webhook_payment_cancelled_sets_cancelled() -> None:
    """payment.cancelled → subscription.status = 'cancelled'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    session_id = f"cs_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "pending"

    db = _mock_db_for_webhook(mock_sub)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.cancelled",
        session_id=session_id,
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.status == "cancelled"


def test_webhook_payment_failed_sets_past_due() -> None:
    """payment.failed → subscription.status = 'past_due'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "active"

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.failed",
        session_id="sub_fail",
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_gateway_client", return_value=mock_gateway),
        patch("app.routers.billing.send_payment_failed_email", new=AsyncMock()),
    ):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.status == "past_due"


def test_webhook_subscription_renewed_updates_period_end() -> None:
    """subscription.renewed → current_period_end updated from event.period_end.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone, timedelta

    event_id = f"evt_{uuid.uuid4().hex}"
    new_end = datetime.now(tz=timezone.utc) + timedelta(days=30)

    mock_sub = MagicMock()
    mock_sub.status = "active"
    mock_sub.current_period_end = datetime.now(tz=timezone.utc)

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="subscription.renewed",
        session_id="sub_abc",
        period_end=new_end,
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_gateway_client", return_value=mock_gateway),
        patch("app.routers.billing.send_subscription_renewed_email", new=AsyncMock()),
    ):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.current_period_end == new_end


def test_webhook_subscription_deleted_sets_cancelled() -> None:
    """subscription.deleted → subscription.status = 'cancelled'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone

    event_id = f"evt_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "cancelling"
    mock_sub.current_period_end = datetime.now(tz=timezone.utc)

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="subscription.deleted",
        session_id="sub_del",
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_gateway_client", return_value=mock_gateway),
        patch("app.routers.billing.send_subscription_cancelled_email", new=AsyncMock()),
    ):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.status == "cancelled"
```

- [ ] **Step 2: Run tests — expect failures**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_billing_webhook.py -v
```

Expected: failures because `billing.py` still uses old `MockGatewayClient` directly and missing new event handlers.

- [ ] **Step 3: Rewrite `app/routers/billing.py`**

Replace the entire file:

```python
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
```

- [ ] **Step 4: Run webhook tests — expect pass**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest tests/test_billing_webhook.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Run full test suite**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest -v 2>&1 | tail -20
```

Expected: all previously-passing tests still pass.

- [ ] **Step 6: Commit**

```bash
git add app/routers/billing.py tests/test_billing_webhook.py
git commit -m "feat: rewrite billing webhook handler — add 5-event dispatch, activation-status, cancel-subscription endpoints"
```

---

## Task 9: Update account router

**Files:**
- Modify: `app/routers/account.py`

- [ ] **Step 1: Update `account_page` to use `get_user_display_subscription` and pass `now`**

In `app/routers/account.py`:

1. Add `from datetime import datetime, timezone` to the imports if not present.
2. Add `get_user_display_subscription` to the import from `billing_service`.
3. Update `account_page`:

```python
@router.get("", response_class=HTMLResponse)
async def account_page(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the user account page with profile and subscription info.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone
    active_tier = await get_user_active_tier(db, user.id)
    active_subscription = await get_user_display_subscription(db, user.id)
    return templates.TemplateResponse(
        "account/index.html",
        {
            "request": request,
            "user": user,
            "active_tier": active_tier,
            "active_subscription": active_subscription,
            "now": datetime.now(tz=timezone.utc),
            "pw_error": request.query_params.get("pw_error"),
        },
    )
```

- [ ] **Step 2: Run existing account tests (if any)**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-web pytest -k "account" -v
```

Expected: tests pass. If no account tests exist, the step is a no-op.

- [ ] **Step 3: Commit**

```bash
git add app/routers/account.py
git commit -m "feat: account router uses get_user_display_subscription, passes now to template"
```

---

## Task 10: Expiry reminder Celery task

**Files:**
- Create: `app/tasks/expiry_reminder.py`
- Modify: `app/worker.py`

- [ ] **Step 1: Create `app/tasks/expiry_reminder.py`**

```python
"""Daily Celery task: send expiry reminder emails for subscriptions expiring in 5 days.

Runs at 09:00 UTC daily. Checks a ±1h window around the 5-day mark to avoid
double-sending if the task fires slightly early or late.

Cyclomatic complexity: send_expiry_reminders=3, _send_emails=2
Algorithmic complexity: O(N) where N = subscriptions expiring in window
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

_logger = logging.getLogger(__name__)

_REMINDER_DAYS_BEFORE = 5
_WINDOW_HOURS = 1


@celery_app.task(name="send_expiry_reminders")
def send_expiry_reminders() -> None:
    """Find subscriptions expiring in ~5 days and send reminder emails.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N = matching subscriptions
    """
    now = datetime.now(tz=timezone.utc)
    window_start = now + timedelta(days=_REMINDER_DAYS_BEFORE) - timedelta(hours=_WINDOW_HOURS)
    window_end = now + timedelta(days=_REMINDER_DAYS_BEFORE) + timedelta(hours=_WINDOW_HOURS)

    session = _get_sync_session()
    try:
        rows = (
            session.query(Subscription, User, Tier)
            .join(User, User.id == Subscription.user_id)
            .join(Tier, Tier.id == Subscription.tier_id)
            .filter(
                Subscription.status.in_(["active", "cancelling"]),
                Subscription.current_period_end >= window_start,
                Subscription.current_period_end <= window_end,
            )
            .all()
        )
    finally:
        session.close()

    _logger.info("send_expiry_reminders: %d subscriptions in window", len(rows))
    asyncio.run(_send_emails(rows))


async def _send_emails(
    rows: list[tuple[Subscription, User, Tier]],
) -> None:
    """Send reminder emails for each expiring subscription.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N = len(rows)
    """
    from app.services.email_service import send_expiry_reminder_email

    for subscription, user, tier in rows:
        try:
            await send_expiry_reminder_email(
                to=user.email,
                tier_name=tier.name,
                expires_at=subscription.current_period_end,
            )
        except Exception as exc:
            _logger.error(
                "send_expiry_reminders: email to %s failed: %s", user.email, exc
            )
```

- [ ] **Step 2: Add task to Celery beat schedule in `app/worker.py`**

In the `beat_schedule` dict, add:

```python
        "send-expiry-reminders-daily": {
            "task": "send_expiry_reminders",
            "schedule": crontab(hour="9", minute="0"),
        },
```

- [ ] **Step 3: Verify the task imports cleanly**

```bash
docker compose -f docker-compose.dev.yml run --rm lcoh-worker python -c "
from app.tasks.expiry_reminder import send_expiry_reminders
print('task registered:', send_expiry_reminders.name)
"
```

Expected: `task registered: send_expiry_reminders`.

- [ ] **Step 4: Commit**

```bash
git add app/tasks/expiry_reminder.py app/worker.py
git commit -m "feat: add daily expiry reminder Celery beat task"
```

---

## Task 11: Template — billing/upgrade.html

**Files:**
- Modify: `app/templates/billing/upgrade.html`

- [ ] **Step 1: Replace `app/templates/billing/upgrade.html` with the new version**

```html
{% extends "layouts/base.html" %}

{% block title %}Elegir plan — Calicat{% endblock %}

{% block breadcrumb %}
<li><span class="separator">/</span></li>
<li><a href="/billing">Billing</a></li>
<li><span class="separator">/</span></li>
<li><span class="current">Elegir plan</span></li>
{% endblock %}

{% block content %}
<div class="row justify-content-center">
  <div class="col-md-11">

    {% if request.query_params.get('error') == 'scenario_limit' %}
    <div class="alert alert-warning d-flex align-items-center gap-3 mb-4">
      <i class="bi bi-exclamation-triangle-fill fs-5 flex-shrink-0"></i>
      <div>
        <strong>Límite de escenarios alcanzado</strong> — tu plan actual permite hasta
        {{ request.query_params.get('limit') }} escenario{{ 's' if request.query_params.get('limit') != '1' else '' }}.
        Actualiza para crear más.
      </div>
    </div>
    {% endif %}

    {% if request.query_params.get('error') %}
    <div class="alert alert-danger mb-4">
      Error al procesar el pago. Por favor intenta nuevamente.
    </div>
    {% endif %}

    <h2 class="mb-2">Elegir plan</h2>

    <!-- Mode toggle -->
    <div class="d-flex align-items-center gap-3 mb-4">
      <div class="btn-group" role="group" aria-label="Modo de pago">
        <input type="radio" class="btn-check" name="mode_select" id="mode-onetime" value="payment" checked>
        <label class="btn btn-outline-primary" for="mode-onetime">Pago único</label>
        <input type="radio" class="btn-check" name="mode_select" id="mode-recurring" value="subscription">
        <label class="btn btn-outline-primary" for="mode-recurring">Suscripción automática</label>
      </div>
      <small class="text-muted">
        <span id="mode-hint-onetime">Acceso por 30 días, sin renovación automática.</span>
        <span id="mode-hint-recurring" class="d-none">Se renueva mensualmente. Cancela en cualquier momento.</span>
      </small>
    </div>

    <!-- Tier grid -->
    <div class="row row-cols-1 row-cols-md-4 g-4 mb-4">
      {% for tier in tiers %}
      <div class="col">
        <div class="card h-100 shadow-sm {% if active_tier and active_tier.id == tier.id %}border-success border-2{% endif %}"
             data-has-onetime="{{ 'true' if tier.stripe_price_id_onetime or tier.price_usd_month == 0 else 'false' }}"
             data-has-recurring="{{ 'true' if tier.stripe_price_id_recurring else 'false' }}">
          <div class="card-header d-flex justify-content-between align-items-center">
            <h5 class="mb-0">{{ tier.name }}</h5>
            {% if active_tier and active_tier.id == tier.id %}
            <span class="badge bg-success">Actual</span>
            {% endif %}
          </div>
          <div class="card-body">
            <p class="card-text fs-4 fw-bold mb-3">
              {% if tier.price_usd_month == 0 %}
                <span class="price-display">Gratis</span>
              {% else %}
                <span class="price-display price-onetime">
                  ${{ "%.0f"|format(tier.price_usd_month) }}<span class="fs-6 fw-normal text-muted">/único</span>
                </span>
                <span class="price-display price-recurring d-none">
                  ${{ "%.0f"|format(tier.price_usd_month) }}<span class="fs-6 fw-normal text-muted">/mes</span>
                </span>
              {% endif %}
            </p>
            <ul class="list-unstyled">
              <li class="mb-1">
                <i class="bi bi-check-circle-fill text-success me-2"></i>
                {% if tier.max_scenarios is none %}Escenarios ilimitados{% else %}Hasta {{ tier.max_scenarios }} escenario{% if tier.max_scenarios != 1 %}s{% endif %}{% endif %}
              </li>
              <li class="mb-1">
                <i class="bi bi-check-circle-fill text-success me-2"></i>
                {% if tier.max_runs_month is none %}Corridas ilimitadas{% else %}{{ tier.max_runs_month }} corrida{% if tier.max_runs_month != 1 %}s{% endif %}/mes{% endif %}
              </li>
            </ul>
          </div>
          <div class="card-footer bg-transparent">
            {% if tier.price_usd_month == 0 %}
              <button class="btn btn-outline-secondary w-100" disabled>Free / Predeterminado</button>
            {% elif active_tier and active_tier.id == tier.id %}
              <button class="btn btn-success w-100" disabled>Plan actual</button>
            {% elif active_tier and tier.rank < active_tier.rank %}
              <button class="btn btn-outline-secondary w-100 tier-cta-btn"
                      data-tier-slug="{{ tier.slug }}"
                      data-tier-name="{{ tier.name }}"
                      onclick="openConfirmModal(this)">
                Bajar plan
              </button>
            {% else %}
              <button class="btn btn-warning text-white w-100 tier-cta-btn"
                      data-tier-slug="{{ tier.slug }}"
                      data-tier-name="{{ tier.name }}"
                      onclick="openConfirmModal(this)">
                Actualizar a {{ tier.name }}
              </button>
            {% endif %}
          </div>
        </div>
      </div>
      {% endfor %}
    </div>

    <p class="text-center">
      <a href="{{ request.url_for('account_page') }}" class="text-muted">← Volver a mi cuenta</a>
    </p>

  </div>
</div>

<!-- Shared hidden upgrade form (submitted via JS from modal) -->
<form id="upgrade-form" method="post" action="{{ request.url_for('billing_upgrade_post') }}">
  <input type="hidden" id="form-tier-slug" name="tier_slug" value="">
  <input type="hidden" id="form-mode" name="mode" value="payment">
</form>

<!-- Confirmation modal -->
<div class="modal fade" id="confirm-modal" tabindex="-1" aria-labelledby="confirm-modal-label" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h5 class="modal-title" id="confirm-modal-label">Confirmar cambio de plan</h5>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Cerrar"></button>
      </div>
      <div class="modal-body">
        ¿Deseas continuar con el cambio al plan <strong id="modal-tier-name"></strong>?
        <p class="text-muted small mt-2" id="modal-mode-hint"></p>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancelar</button>
        <button type="button" class="btn btn-warning text-white" id="modal-confirm-btn">Confirmar</button>
      </div>
    </div>
  </div>
</div>

<script>
(function () {
  const modeOnetime = document.getElementById('mode-onetime');
  const modeRecurring = document.getElementById('mode-recurring');

  function applyMode() {
    const isRecurring = modeRecurring.checked;
    document.querySelectorAll('.price-onetime').forEach(e => e.classList.toggle('d-none', isRecurring));
    document.querySelectorAll('.price-recurring').forEach(e => e.classList.toggle('d-none', !isRecurring));
    document.getElementById('mode-hint-onetime').classList.toggle('d-none', isRecurring);
    document.getElementById('mode-hint-recurring').classList.toggle('d-none', !isRecurring);

    // Disable CTA for tiers that don't support the selected mode
    document.querySelectorAll('.card[data-has-onetime]').forEach(function (card) {
      const hasMode = isRecurring
        ? card.dataset.hasRecurring === 'true'
        : card.dataset.hasOnetime === 'true';
      const btn = card.querySelector('.tier-cta-btn');
      if (btn) btn.disabled = !hasMode;
    });
  }

  modeOnetime.addEventListener('change', applyMode);
  modeRecurring.addEventListener('change', applyMode);
  applyMode();

  window.openConfirmModal = function (btn) {
    const tierSlug = btn.dataset.tierSlug;
    const tierName = btn.dataset.tierName;
    const isRecurring = modeRecurring.checked;

    document.getElementById('modal-tier-name').textContent = tierName;
    document.getElementById('modal-mode-hint').textContent = isRecurring
      ? 'Suscripción automática mensual. Cancela en cualquier momento.'
      : 'Pago único. Acceso por 30 días.';
    document.getElementById('form-tier-slug').value = tierSlug;
    document.getElementById('form-mode').value = isRecurring ? 'subscription' : 'payment';

    document.getElementById('modal-confirm-btn').onclick = function () {
      document.getElementById('upgrade-form').submit();
    };

    new bootstrap.Modal(document.getElementById('confirm-modal')).show();
  };
})();
</script>
{% endblock %}
```

- [ ] **Step 2: Verify the page renders (smoke test)**

```bash
docker compose -f docker-compose.dev.yml up -d lcoh-web
```

Open `http://<server-ip>:6010/billing/upgrade` in a browser logged in as a test user. Confirm:
- Mode toggle renders and switches price display
- Tier cards show CTA buttons in correct states
- Clicking "Actualizar a X" opens the confirmation modal
- Confirming the modal submits the upgrade form

- [ ] **Step 3: Commit**

```bash
git add app/templates/billing/upgrade.html
git commit -m "feat: billing/upgrade.html — mode toggle + Bootstrap confirmation modal"
```

---

## Task 12: Template — billing/success.html

**Files:**
- Modify: `app/templates/billing/success.html`

- [ ] **Step 1: Replace `app/templates/billing/success.html`**

```html
{% extends "layouts/base.html" %}

{% block title %}Procesando pago — Calicat{% endblock %}

{% block breadcrumb %}
<li><span class="separator">/</span></li>
<li><span class="current">Activación</span></li>
{% endblock %}

{% block content %}
<div class="row justify-content-center">
  <div class="col-md-6 text-center py-5">
    <div id="activation-status" class="py-4">
      <div class="d-flex justify-content-center align-items-center gap-3 mb-3">
        <div class="spinner-border text-primary" role="status">
          <span class="visually-hidden">Cargando...</span>
        </div>
        <span class="fs-5">Activando tu cuenta...</span>
      </div>
      <p class="text-muted small">Estamos confirmando tu pago con Stripe. Esto tarda solo unos segundos.</p>
    </div>
  </div>
</div>

{% if subscription_id %}
<script>
(function () {
  var attempts = 0;
  var maxAttempts = 15;
  var ref = {{ subscription_id | tojson }};
  var el = document.getElementById('activation-status');

  function poll() {
    attempts++;
    fetch('/billing/activation-status?ref=' + encodeURIComponent(ref))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.active) {
          var d = '';
          if (data.expires_at) {
            d = new Date(data.expires_at).toLocaleDateString('es-CL', {
              year: 'numeric', month: 'long', day: 'numeric'
            });
          }
          el.innerHTML =
            '<div class="text-success mb-3"><i class="bi bi-check-circle-fill" style="font-size:3rem"></i></div>' +
            '<h4 class="text-success">¡Cuenta activada!</h4>' +
            '<p class="text-muted">Plan <strong>' + data.tier_name + '</strong>' +
            (d ? ' activo hasta <strong>' + d + '</strong>' : '') + '.</p>' +
            '<a href="/dashboard" class="btn btn-primary mt-2">Ir al dashboard</a>';
          return;
        }
        if (attempts < maxAttempts) {
          setTimeout(poll, 2000);
        } else {
          el.innerHTML =
            '<p class="text-muted">El pago fue recibido. Tu cuenta se activará en segundos.</p>' +
            '<a href="" class="btn btn-outline-primary" onclick="location.reload(); return false;">Recargar página</a>';
        }
      })
      .catch(function () {
        if (attempts < maxAttempts) { setTimeout(poll, 2000); }
      });
  }

  setTimeout(poll, 2000);
})();
</script>
{% endif %}
{% endblock %}
```

- [ ] **Step 2: Smoke test the success page**

After a test checkout, visit `http://<server-ip>:6010/billing/success?ref=<some-uuid>`. Confirm spinner displays and JS starts polling (visible in DevTools Network tab every 2s).

- [ ] **Step 3: Commit**

```bash
git add app/templates/billing/success.html
git commit -m "feat: billing/success.html — JS polling for subscription activation"
```

---

## Task 13: Template — account/index.html

**Files:**
- Modify: `app/templates/account/index.html`

- [ ] **Step 1: Replace the Subscription card in `app/templates/account/index.html`**

Replace lines 34–76 (the `<!-- Subscription -->` div) with:

```html
  <!-- Subscription -->
  <div class="col-lg-4 col-md-6">
    <div class="card shadow-sm h-100">
      <div class="card-header">
        <i class="bi bi-credit-card me-2 text-primary"></i><strong>Suscripción</strong>
      </div>
      <div class="card-body">
        {% set sub = active_subscription %}
        {% set tier = active_tier %}

        {% if request.query_params.get('info') == 'cancelled' %}
        <div class="alert alert-info py-2 small mb-3">
          Tu suscripción fue cancelada. Mantendrás acceso hasta el vencimiento.
        </div>
        {% endif %}

        {% if tier and sub %}
          <p class="mb-1 text-muted small">Plan actual</p>
          <p class="mb-1 fs-5 fw-semibold">{{ tier.name }}</p>

          {% if tier.price_usd_month %}
          <p class="text-muted mb-2">
            ${{ "%.0f"|format(tier.price_usd_month) }}/{{ "mes" if sub.mode == "recurring" else "único" }}
          </p>
          {% else %}
          <p class="text-muted mb-2">Gratis</p>
          {% endif %}

          {% if sub.current_period_end %}
            {% set days_left = (sub.current_period_end - now).days %}
            {% if sub.status == "cancelling" %}
              <span class="badge bg-warning text-dark mb-2">Cancelada</span>
              <p class="small text-muted mb-3">
                Acceso hasta: {{ sub.current_period_end.strftime('%Y-%m-%d') }}
              </p>
            {% elif sub.mode == "recurring" %}
              <p class="small text-muted mb-1">
                Próxima facturación: {{ sub.current_period_end.strftime('%Y-%m-%d') }}
              </p>
              <p class="small text-muted mb-2">
                Acceso expira: {{ sub.current_period_end.strftime('%Y-%m-%d') }}
                {% if days_left <= 5 %}
                <span class="badge bg-warning text-dark ms-1">Expira pronto</span>
                {% endif %}
              </p>
            {% else %}
              <p class="small text-muted mb-2">
                Acceso expira: {{ sub.current_period_end.strftime('%Y-%m-%d') }}
                {% if days_left <= 5 %}
                <span class="badge bg-warning text-dark ms-1">Expira pronto</span>
                {% endif %}
              </p>
            {% endif %}
          {% endif %}

          <a href="{{ request.url_for('billing_upgrade_get') }}" class="btn btn-primary btn-sm me-2">
            Cambiar plan
          </a>

          {% if tier.price_usd_month and sub.mode == "recurring" and sub.status == "active" %}
          <button type="button"
                  class="btn btn-link btn-sm ps-0 text-danger text-decoration-none"
                  data-bs-toggle="modal"
                  data-bs-target="#cancel-modal">
            Cancelar suscripción
          </button>
          {% endif %}

        {% elif sub and sub.status == "past_due" %}
          <p class="text-danger mb-3">
            Problema con tu pago — por favor actualiza tu método de pago.
          </p>
          <a href="{{ request.url_for('billing_upgrade_get') }}" class="btn btn-primary btn-sm">
            Cambiar plan
          </a>
        {% else %}
          <p class="mb-1 text-muted small">Plan actual</p>
          <p class="mb-3 fs-5 fw-semibold">Free</p>
          <a href="{{ request.url_for('billing_upgrade_get') }}" class="btn btn-primary btn-sm">
            Actualizar plan
          </a>
        {% endif %}

      </div>
    </div>
  </div>
```

- [ ] **Step 2: Add the cancel confirmation modal before `{% endblock %}`**

Before the closing `{% endblock %}`, append:

```html
{% if active_subscription and active_subscription.mode == "recurring" and active_subscription.status == "active" %}
<div class="modal fade" id="cancel-modal" tabindex="-1" aria-labelledby="cancel-modal-label" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h5 class="modal-title" id="cancel-modal-label">¿Cancelar tu suscripción?</h5>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Cerrar"></button>
      </div>
      <div class="modal-body">
        <p>¿Cancelar tu suscripción <strong>{{ active_tier.name if active_tier else "" }}</strong>?</p>
        <p class="text-muted small">
          Mantendrás acceso hasta
          <strong>{{ active_subscription.current_period_end.strftime('%Y-%m-%d') if active_subscription.current_period_end else "la fecha de vencimiento" }}</strong>.
          A partir de esa fecha tu cuenta volverá al plan Free.
        </p>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Volver</button>
        <form method="post" action="{{ request.url_for('billing_cancel_subscription') }}" class="d-inline">
          <button type="submit" class="btn btn-danger">Cancelar suscripción</button>
        </form>
      </div>
    </div>
  </div>
</div>
{% endif %}
```

- [ ] **Step 3: Smoke test the account page**

Open `http://<server-ip>:6010/account/` in a browser.

Check each scenario:
- No active subscription → "Free / Actualizar plan" shown
- Active one-time → plan name, "Acceso expira:", "Cambiar plan"
- Active recurring → plan name, "Próxima facturación:", "Cancelar suscripción" link
- Clicking "Cancelar suscripción" opens modal with correct tier name and access date
- After cancelling, page shows the `?info=cancelled` banner

- [ ] **Step 4: Commit**

```bash
git add app/templates/account/index.html
git commit -m "feat: account/index.html — rich subscription panel with mode-aware labels and cancel modal"
```

---

## Post-implementation checklist

- [ ] **Stripe setup (one-time ops, not in code):**
  1. Create Products + Prices in Stripe Dashboard for each tier (one-time and/or monthly)
  2. Enter the resulting Price IDs into `tiers.stripe_price_id_onetime` / `tiers.stripe_price_id_recurring` via the admin tier editor
  3. Register webhook endpoint in Stripe Dashboard pointing to `{app_base_url}/billing/webhook` for events: `checkout.session.completed`, `checkout.session.expired`, `invoice.paid`, `invoice.payment_failed`, `customer.subscription.deleted`
  4. For dev: `stripe listen --forward-to http://localhost:6010/billing/webhook`

- [ ] **Set env vars in `docker-compose.dev.yml` compose-env:**

  ```
  LCOH_STRIPE_SECRET_KEY=sk_test_...
  LCOH_STRIPE_WEBHOOK_SECRET=whsec_...
  LCOH_STRIPE_PUBLISHABLE_KEY=pk_test_...
  ```

- [ ] **End-to-end test one-time flow:**
  1. Log in as a non-admin user → go to `/billing/upgrade`
  2. Select a paid tier, select "Pago único", click CTA → modal → confirm
  3. Complete test card (`4242 4242 4242 4242`) → redirect to `/billing/success?ref=<id>`
  4. Spinner shows → webhook fires → spinner replaced with success message
  5. Visit `/account/` → shows correct tier, expiry date, no "Cancelar" link

- [ ] **End-to-end test recurring flow:**
  1. Select a paid tier, select "Suscripción automática" → complete checkout
  2. Verify `/account/` shows "Próxima facturación" label and "Cancelar suscripción" link
  3. Click "Cancelar suscripción" → modal → confirm → status becomes "cancelling"
  4. Visit `/account/` → shows "Cancelada" badge and access-until date
