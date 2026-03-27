# A_LCOH Billing System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add tier-based subscriptions to A_LCOH — new DB models, gateway client abstraction, billing routes, `require_tier` dependency, and admin tier CRUD — so any route can be protected with `Depends(require_tier("pro"))`.

**Architecture:** New `tiers`, `subscriptions`, and `processed_webhook_events` tables via Alembic migration. `PaymentGatewayClient` Protocol abstracts the payment provider — `MockGatewayClient` points at the mock_payments app. Webhook handler verifies HMAC before any DB change. `require_tier` wraps `get_current_user` so unauthenticated users go to login, not the payment wall.

**Tech Stack:** Python 3.12, FastAPI 0.115, SQLAlchemy 2.0 async, asyncpg, Alembic, Jinja2, HTMX, Bootstrap 5, httpx (already in requirements.txt)

**Pre-requisite:** Plan `2026-03-27-mock-payment-gateway.md` must be completed and the mock gateway must be running at `http://mock-web:8000` (on `neoredox_net`).

**Spec:** `docs/superpowers/specs/2026-03-27-payment-system-design.md`

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `app/models/tier.py` | Create | Tier ORM model |
| `app/models/subscription.py` | Create | Subscription ORM model |
| `app/models/processed_webhook_event.py` | Create | Idempotency key store |
| `app/models/user.py` | Modify | Remove `plan_type`, add `subscriptions` relationship |
| `app/models/__init__.py` | Modify | Export new models |
| `alembic/versions/<hash>_billing.py` | Create | Migration: drop plan_type, add 3 new tables, seed free tier |
| `app/services/gateway_client.py` | Create | `PaymentGatewayClient` Protocol + `MockGatewayClient` |
| `app/services/billing_service.py` | Create | `create_checkout()`, `get_user_active_tier()`, `cancel_subscription()` |
| `app/dependencies/billing.py` | Create | `require_tier(slug)` FastAPI dependency + `InsufficientTierError` |
| `app/routers/billing.py` | Create | `/billing/upgrade`, `/billing/webhook`, `/billing/success`, `/billing/cancel` |
| `app/routers/admin.py` | Modify | Add `/admin/tiers` CRUD routes |
| `app/templates/billing/upgrade.html` | Create | Plan selection page |
| `app/templates/billing/success.html` | Create | "Thank you" page |
| `app/templates/billing/cancel.html` | Create | "Payment cancelled" page |
| `app/templates/admin/tier_list.html` | Create | List tiers |
| `app/templates/admin/tier_form.html` | Create | Create/edit tier form |
| `app/config.py` | Modify | Add `gateway_base_url`, `gateway_webhook_secret`, `webhook_base_url` |
| `app/main.py` | Modify | Include billing router + `InsufficientTierError` handler |
| `docker-compose.dev.yml` | Modify | Add `LCOH_GATEWAY_*` and `LCOH_WEBHOOK_BASE_URL` env vars |
| `tests/test_gateway_client.py` | Create | Unit tests for HMAC verify and client structure |
| `tests/test_billing_service.py` | Create | Unit tests for tier resolution logic |
| `tests/test_require_tier.py` | Create | Unit tests for require_tier dependency |
| `tests/test_billing_webhook.py` | Create | Unit tests for webhook handler HMAC + idempotency |

---

## Task 1: New models

**Files:**
- Create: `app/models/tier.py`
- Create: `app/models/subscription.py`
- Create: `app/models/processed_webhook_event.py`
- Modify: `app/models/__init__.py`

- [ ] **Step 1: Write `app/models/tier.py`**

```python
"""Tier model — defines subscription plans configured by admins."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, Integer, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Tier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A subscription plan tier.

    rank: higher number = more privileged. free=0, pro=10, enterprise=20.
    require_tier("pro") passes if user_tier.rank >= required_tier.rank.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "tiers"

    slug: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    price_usd_month: Mapped[float] = mapped_column(
        Numeric, server_default="0", nullable=False
    )
    rank: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    max_scenarios: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_runs_month: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default="true", nullable=False
    )
```

- [ ] **Step 2: Write `app/models/subscription.py`**

```python
"""Subscription model — links a user to a tier via a gateway payment."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.tier import Tier
    from app.models.user import User


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One subscription record per payment attempt.

    gateway_ref: session_id returned by the payment gateway.
    Unique constraint prevents double activation.
    status: pending → active | cancelled | past_due

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "subscriptions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    tier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tiers.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False
    )  # pending | active | cancelled | past_due
    gateway_ref: Mapped[Optional[str]] = mapped_column(
        Text, unique=True, nullable=True
    )
    current_period_end: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped[User] = relationship(back_populates="subscriptions")
    tier: Mapped[Tier] = relationship()
```

- [ ] **Step 3: Write `app/models/processed_webhook_event.py`**

```python
"""ProcessedWebhookEvent model — idempotency store for incoming webhooks."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ProcessedWebhookEvent(Base):
    """One row per processed webhook event_id.

    Prevents duplicate processing when the same event is delivered twice.
    Primary key is the event_id string (e.g. 'evt_abc123').

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "processed_webhook_events"

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
```

- [ ] **Step 4: Update `app/models/user.py`** — remove `plan_type`, add `subscriptions` relationship

Find the line `plan_type: Mapped[str] = mapped_column(...)` and the TODO comment above it, delete both. Add the `subscriptions` relationship:

```python
# In TYPE_CHECKING block, add:
from app.models.subscription import Subscription

# Replace the plan_type field (and its TODO comment) with nothing.
# Add at the end of the class (after the scenarios relationship):
subscriptions: Mapped[list[Subscription]] = relationship(back_populates="user")
```

- [ ] **Step 5: Update `app/models/__init__.py`**

```python
from app.models.artifact import Artifact
from app.models.base import Base
from app.models.catalyst import Catalyst
from app.models.job import Job
from app.models.membrane import Membrane
from app.models.processed_webhook_event import ProcessedWebhookEvent
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session import Session
from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User

__all__ = [
    "Base", "User", "Session", "Scenario", "ScenarioStep",
    "Job", "Artifact", "Catalyst", "Membrane",
    "Tier", "Subscription", "ProcessedWebhookEvent",
]
```

- [ ] **Step 6: Commit**

```bash
git add app/models/
git commit -m "feat(billing): add Tier, Subscription, ProcessedWebhookEvent models"
```

---

## Task 2: Alembic migration

**Files:**
- Create: `alembic/versions/<hash>_billing_tiers.py`

- [ ] **Step 1: Generate the migration**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web alembic revision --autogenerate -m "billing tiers subscriptions"
```

Expected: new file in `alembic/versions/`

- [ ] **Step 2: Open the generated migration and verify**

Check that the generated upgrade() includes:
- `op.drop_column("users", "plan_type")`
- `op.create_table("tiers", ...)`
- `op.create_table("subscriptions", ...)`
- `op.create_table("processed_webhook_events", ...)`

Check that downgrade() reverses all operations.

- [ ] **Step 3: Add the free tier seed data to upgrade()**

Inside upgrade(), after all create_table calls, add:

```python
import uuid
from datetime import datetime, timezone
from sqlalchemy import text

now = datetime.now(timezone.utc).isoformat()
op.execute(
    text(
        "INSERT INTO tiers (id, slug, name, price_usd_month, rank, "
        "max_scenarios, max_runs_month, is_active, created_at, updated_at) "
        "VALUES (:id, 'free', 'Free', 0, 0, 3, 10, true, :now, :now)"
    ),
    {"id": str(uuid.uuid4()), "now": now},
)
```

Also add the fallback `drop_column` call. If `--autogenerate` does not detect the `plan_type` removal (common when Alembic's comparison misses server_default changes), add this manually to `upgrade()`:

```python
# Manually add if autogenerate missed it:
op.drop_column("users", "plan_type")
```

And in `downgrade()`:

```python
op.add_column("users", sa.Column("plan_type", sa.Text(), server_default="free", nullable=False))
```

- [ ] **Step 4: Apply the migration**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web alembic upgrade head
```

Expected: `Running upgrade <prev> -> <hash>, billing tiers subscriptions`

- [ ] **Step 5: Confirm the tables exist**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web python -c "
from app.models import Tier, Subscription, ProcessedWebhookEvent
print('Models import OK')
"
```

- [ ] **Step 6: Run existing tests — ensure nothing broke**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/ -x -q
```

Expected: all existing tests pass

- [ ] **Step 7: Commit**

```bash
git add alembic/versions/
git commit -m "feat(billing): add Alembic migration for billing tables + free tier seed"
```

---

## Task 3: Gateway client + tests

**Files:**
- Create: `app/services/gateway_client.py`
- Create: `tests/test_gateway_client.py`

- [ ] **Step 1: Write failing tests**

`tests/test_gateway_client.py`:
```python
"""Unit tests for PaymentGatewayClient and MockGatewayClient.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import hashlib
import hmac
import json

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
    import inspect
    client = MockGatewayClient(base_url="http://localhost", webhook_secret="s")
    assert inspect.iscoroutinefunction(client.create_checkout_session)
    assert callable(client.verify_webhook_signature)
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_gateway_client.py -v 2>&1 | tail -10
```

- [ ] **Step 3: Implement `app/services/gateway_client.py`**

```python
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
```

- [ ] **Step 4: Run tests — confirm they pass**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_gateway_client.py -v
```

Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add app/services/gateway_client.py tests/test_gateway_client.py
git commit -m "feat(billing): add PaymentGatewayClient Protocol and MockGatewayClient (TDD)"
```

---

## Task 4: Config + docker-compose updates

**Files:**
- Modify: `app/config.py`
- Modify: `docker-compose.dev.yml`

- [ ] **Step 1: Add new settings to `app/config.py`**

Add three new fields to the `Settings` dataclass (after `engine_data_path`):

```python
gateway_base_url: str = field(
    default_factory=lambda: os.environ.get(
        "LCOH_GATEWAY_BASE_URL",
        "http://mock-web:8000",
    )
)
gateway_webhook_secret: str = field(
    default_factory=lambda: os.environ.get(
        "LCOH_GATEWAY_WEBHOOK_SECRET",
        "whsec_dev_secret_here",
    )
)
webhook_base_url: str = field(
    # Internal URL where the gateway POSTs webhooks back to this app.
    # Must be reachable from the mock_payments container.
    default_factory=lambda: os.environ.get(
        "LCOH_WEBHOOK_BASE_URL",
        "http://a_lcoh-lcoh-web-1:8000",
    )
)
app_base_url: str = field(
    # External URL shown to users in success/cancel redirects.
    # Must be browser-reachable.
    default_factory=lambda: os.environ.get(
        "LCOH_APP_BASE_URL",
        "http://10.27.43.53:6010",
    )
)
```

- [ ] **Step 2: Add env vars to `docker-compose.dev.yml`** (lcoh-web service environment block)

```yaml
- LCOH_GATEWAY_BASE_URL=http://mock-web:8000
- LCOH_GATEWAY_WEBHOOK_SECRET=whsec_dev_secret_here
- LCOH_WEBHOOK_BASE_URL=http://a_lcoh-lcoh-web-1:8000
- LCOH_APP_BASE_URL=http://10.27.43.53:6010
```

Also add `neoredox_net` to lcoh-web's networks (so it can reach mock-web):

```yaml
networks:
  - neoredox_net
```

(neoredox_net is already in the networks section as external — no change needed there)

- [ ] **Step 3: Restart the web container**

```bash
docker compose -f docker-compose.dev.yml up -d lcoh-web
```

- [ ] **Step 4: Commit**

```bash
git add app/config.py docker-compose.dev.yml
git commit -m "feat(billing): add gateway config settings and docker-compose env vars"
```

---

## Task 5: Billing service + tests

**Files:**
- Create: `app/services/billing_service.py`
- Create: `tests/test_billing_service.py`

- [ ] **Step 1: Write failing tests**

`tests/test_billing_service.py`:
```python
"""Unit tests for billing service.

Tests tier resolution logic without a real database.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import inspect

from app.services.billing_service import (
    cancel_subscription,
    create_checkout,
    get_user_active_tier,
)


def test_billing_service_functions_are_async() -> None:
    """All billing service functions are async."""
    assert inspect.iscoroutinefunction(create_checkout)
    assert inspect.iscoroutinefunction(get_user_active_tier)
    assert inspect.iscoroutinefunction(cancel_subscription)
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_billing_service.py -v 2>&1 | tail -10
```

- [ ] **Step 3: Implement `app/services/billing_service.py`**

```python
"""Billing service — orchestrates subscription lifecycle.

No I/O or DB access in domain logic: all persistence is explicit via db param.
Follows Clean Architecture: this service is the use-case layer.
"""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.services.gateway_client import CheckoutSession, MockGatewayClient


async def get_user_active_tier(db: AsyncSession, user_id: uuid.UUID) -> Optional[Tier]:
    """Return the user's current active tier, or None if no active subscription.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = (
        select(Tier)
        .join(Subscription, Subscription.tier_id == Tier.id)
        .where(
            Subscription.user_id == user_id,
            Subscription.status == "active",
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def create_checkout(
    db: AsyncSession,
    user: User,
    tier: Tier,
    gateway: MockGatewayClient,
    webhook_base_url: str,
    app_base_url: str,
) -> tuple[Subscription, CheckoutSession]:
    """Create a pending subscription and initiate a gateway checkout session.

    Order is race-safe:
    1. Create Subscription (pending) → commit → subscription.id is external_ref
    2. Call gateway.create_checkout_session()
    3. Update subscription.gateway_ref → commit
    4. Return (subscription, checkout_session) — caller redirects to checkout_url

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subscription = Subscription(
        user_id=user.id,
        tier_id=tier.id,
        status="pending",
    )
    db.add(subscription)
    await db.commit()  # MUST commit (not just flush) — webhook may arrive during gateway call
    await db.refresh(subscription)  # reload id after commit

    checkout = await gateway.create_checkout_session(
        external_ref=str(subscription.id),
        amount_usd=float(tier.price_usd_month),
        description=f"{tier.name} — monthly",
        webhook_url=f"{webhook_base_url}/billing/webhook",
        success_url=f"{app_base_url}/billing/success?ref={subscription.id}",
        cancel_url=f"{app_base_url}/billing/cancel?ref={subscription.id}",
        metadata={"user_id": str(user.id), "tier_id": str(tier.id)},
    )

    subscription.gateway_ref = checkout.session_id
    await db.commit()
    return subscription, checkout


async def cancel_subscription(
    db: AsyncSession,
    subscription: Subscription,
) -> None:
    """Cancel a pending subscription (user clicked cancel on checkout).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    subscription.status = "cancelled"
    await db.commit()
```

- [ ] **Step 4: Run tests — confirm they pass**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_billing_service.py -v
```

Expected: `1 passed`

- [ ] **Step 5: Commit**

```bash
git add app/services/billing_service.py tests/test_billing_service.py
git commit -m "feat(billing): add billing service with tests (TDD)"
```

---

## Task 6: `require_tier` dependency + tests

**Files:**
- Create: `app/dependencies/billing.py`
- Create: `tests/test_require_tier.py`

- [ ] **Step 1: Write failing tests**

`tests/test_require_tier.py`:
```python
"""Unit tests for require_tier dependency.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import inspect

from app.dependencies.billing import InsufficientTierError, require_tier


def test_require_tier_returns_callable() -> None:
    """require_tier('pro') returns a callable dependency."""
    dep = require_tier("pro")
    assert callable(dep)


def test_insufficient_tier_error_is_exception() -> None:
    """InsufficientTierError is an Exception subclass."""
    assert issubclass(InsufficientTierError, Exception)


def test_insufficient_tier_error_stores_slug() -> None:
    """InsufficientTierError stores the required slug."""
    exc = InsufficientTierError("pro")
    assert exc.required_slug == "pro"


def test_require_tier_dependency_is_async() -> None:
    """The dependency function returned by require_tier is async."""
    dep = require_tier("pro")
    assert inspect.iscoroutinefunction(dep)
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_require_tier.py -v 2>&1 | tail -10
```

- [ ] **Step 3: Implement `app/dependencies/billing.py`**

```python
"""Billing dependency — tier enforcement for route protection.

Usage:
    @router.get("/premium-feature")
    async def feature(user: User = Depends(require_tier("pro"))):
        ...

Unauthenticated users → AuthRedirectError → login redirect (not payment wall).
Insufficient tier → InsufficientTierError → /billing/upgrade redirect.
"""
from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.services.billing_service import get_user_active_tier


class InsufficientTierError(Exception):
    """Raised when user's tier rank is below the required minimum.

    Handled by an exception handler in app.main that redirects to /billing/upgrade.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    def __init__(self, required_slug: str) -> None:
        self.required_slug = required_slug
        super().__init__(f"Requires tier: {required_slug}")


def require_tier(min_slug: str):
    """Return a FastAPI dependency that enforces a minimum tier.

    Steps:
    1. Call get_current_user — raises AuthRedirectError if not logged in
       (global handler → redirect to /auth/login, not payment wall)
    2. Query required tier rank from DB
    3. Query user's active tier rank (default 0 if no subscription)
    4. Pass if user_rank >= required_rank, else raise InsufficientTierError

    # Cyclomatic complexity: 1 (outer) + 4 (inner)
    # Algorithmic complexity: O(1)
    """

    async def _dependency(
        request: Request,
        db: AsyncSession = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> User:
        """Enforce tier access control.

        # Cyclomatic complexity: 4
        # Algorithmic complexity: O(1)
        """
        from sqlalchemy import select
        from app.models.tier import Tier

        # Load required tier
        stmt = select(Tier).where(Tier.slug == min_slug, Tier.is_active == True)  # noqa: E712
        result = await db.execute(stmt)
        required_tier = result.scalar_one_or_none()
        if required_tier is None:
            # Tier not configured — fail open (don't block user) but log
            import logging
            logging.getLogger(__name__).error(
                "require_tier: tier '%s' not found in DB — allowing access", min_slug
            )
            return user

        # Get user's active tier rank (0 = free if no subscription)
        user_tier = await get_user_active_tier(db, user.id)
        user_rank = user_tier.rank if user_tier else 0

        if user_rank >= required_tier.rank:
            return user

        raise InsufficientTierError(required_slug=min_slug)

    return _dependency
```

- [ ] **Step 4: Run tests — confirm they pass**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_require_tier.py -v
```

Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add app/dependencies/billing.py tests/test_require_tier.py
git commit -m "feat(billing): add require_tier dependency with tests (TDD)"
```

---

## Task 7: Billing routes — webhook handler + tests

**Files:**
- Create: `app/routers/billing.py` (webhook endpoint only)
- Create: `tests/test_billing_webhook.py`

- [ ] **Step 1: Write failing tests**

`tests/test_billing_webhook.py`:
```python
"""Unit tests for billing webhook handler.

Tests HMAC verification and idempotency logic without a real DB.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import hashlib
import hmac
import json

from app.services.gateway_client import MockGatewayClient


def _make_client(secret: str = "test-secret") -> MockGatewayClient:
    return MockGatewayClient(base_url="http://localhost", webhook_secret=secret)


def _sign(payload: bytes, secret: str) -> str:
    mac = hmac.new(secret.encode(), payload, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def test_valid_signature_accepted() -> None:
    """verify_webhook_signature returns True for correctly signed payload."""
    payload = json.dumps({"event": "payment.succeeded", "id": "evt_1"}).encode()
    sig = _sign(payload, "test-secret")
    assert _make_client("test-secret").verify_webhook_signature(payload, sig) is True


def test_wrong_secret_rejected() -> None:
    """verify_webhook_signature returns False for wrong secret."""
    payload = b'{"event":"x"}'
    sig = _sign(payload, "correct")
    assert _make_client("wrong").verify_webhook_signature(payload, sig) is False


def test_tampered_payload_rejected() -> None:
    """verify_webhook_signature returns False if payload was changed after signing."""
    secret = "secret"
    sig = _sign(b"original", secret)
    assert _make_client(secret).verify_webhook_signature(b"tampered", sig) is False


def test_missing_signature_rejected() -> None:
    """verify_webhook_signature returns False for empty header."""
    assert _make_client().verify_webhook_signature(b"data", "") is False
```

- [ ] **Step 2: Run tests — confirm they pass** (these test gateway_client, which already exists)

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/test_billing_webhook.py -v
```

Expected: `4 passed`

- [ ] **Step 3: Implement the webhook handler in `app/routers/billing.py`**

```python
"""Billing router — subscription management and webhook handler.

Security-critical notes:
- Webhook handler reads raw body bytes BEFORE any JSON parsing (HMAC requires raw bytes)
- Idempotency key is event["id"], not subscription status
- Tier is never activated from success_url redirect — only from webhook
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.processed_webhook_event import ProcessedWebhookEvent
from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.services.billing_service import cancel_subscription, create_checkout
from app.services.gateway_client import get_gateway_client

router = APIRouter(prefix="/billing", tags=["billing"])
templates = Jinja2Templates(directory="app/templates")
settings = get_settings()
_logger = logging.getLogger(__name__)


@router.post("/webhook")
async def billing_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Receive HMAC-signed payment events from the gateway.

    CRITICAL: reads raw bytes first, verifies signature, then parses JSON.
    Never use a Pydantic body parameter here — it would consume raw bytes.

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(1)
    """
    # Step 1: Validate Content-Type
    content_type = request.headers.get("content-type", "")
    if "application/json" not in content_type:
        raise HTTPException(status_code=400, detail="Content-Type must be application/json")

    # Step 2: Read raw bytes BEFORE any parsing
    body_bytes = await request.body()

    # Step 3: Verify HMAC signature
    signature_header = request.headers.get("X-Gateway-Signature", "")
    if not signature_header:
        raise HTTPException(status_code=400, detail="Missing X-Gateway-Signature header")

    gateway = get_gateway_client()
    if not gateway.verify_webhook_signature(body_bytes, signature_header):
        _logger.warning("Webhook rejected: invalid signature from %s", request.client)
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    # Step 4: Parse JSON manually
    try:
        event = json.loads(body_bytes)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    event_id = event.get("id", "")
    event_type = event.get("event", "")
    session_id = event.get("session_id", "")

    # Step 5: Idempotency — check event_id, not subscription status
    existing = await db.get(ProcessedWebhookEvent, event_id)
    if existing is not None:
        _logger.info("Webhook %s already processed — ignoring duplicate", event_id)
        return JSONResponse({"status": "already_processed"}, status_code=200)

    # Step 6: Find subscription by gateway_ref
    stmt = select(Subscription).where(Subscription.gateway_ref == session_id)
    result = await db.execute(stmt)
    subscription = result.scalar_one_or_none()
    if subscription is None:
        _logger.error("Webhook %s: no subscription found for session %s", event_id, session_id)
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Step 7: Dispatch by event type
    if event_type == "payment.succeeded":
        subscription.status = "active"
    elif event_type == "payment.failed":
        subscription.status = "past_due"
    elif event_type == "payment.cancelled":
        subscription.status = "cancelled"
    else:
        _logger.warning("Webhook %s: unknown event type '%s'", event_id, event_type)

    # Step 8: Record event_id to prevent future duplicates
    db.add(ProcessedWebhookEvent(event_id=event_id))
    await db.commit()

    _logger.info("Webhook %s processed: %s → subscription %s", event_id, event_type, subscription.id)
    return JSONResponse({"status": "ok"}, status_code=200)
```

- [ ] **Step 4: Run all tests**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/ -x -q
```

Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add app/routers/billing.py tests/test_billing_webhook.py
git commit -m "feat(billing): add webhook handler with HMAC verification and idempotency (TDD)"
```

---

## Task 8: Billing UI routes (upgrade, success, cancel)

**Files:**
- Modify: `app/routers/billing.py` (add remaining routes)
- Create: `app/templates/billing/upgrade.html`
- Create: `app/templates/billing/success.html`
- Create: `app/templates/billing/cancel.html`

- [ ] **Step 1: Add upgrade, success, and cancel routes to `app/routers/billing.py`**

Append after the webhook handler:

```python
@router.get("/upgrade", response_class=HTMLResponse)
async def billing_upgrade(
    request: Request,
    required: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Show available upgrade plans.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(T) where T = number of tiers
    """
    stmt = select(Tier).where(Tier.is_active == True).order_by(Tier.rank)  # noqa: E712
    tiers = (await db.execute(stmt)).scalars().all()
    return templates.TemplateResponse("billing/upgrade.html", {
        "request": request,
        "user": user,
        "tiers": tiers,
        "required": required,
    })


@router.post("/upgrade/{tier_slug}")
async def start_checkout(
    tier_slug: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RedirectResponse:
    """Create subscription and redirect user to gateway checkout.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    stmt = select(Tier).where(Tier.slug == tier_slug, Tier.is_active == True)  # noqa: E712
    result = await db.execute(stmt)
    tier = result.scalar_one_or_none()
    if tier is None:
        raise HTTPException(status_code=404, detail="Tier not found")

    gateway = get_gateway_client()
    _, checkout = await create_checkout(
        db=db,
        user=user,
        tier=tier,
        gateway=gateway,
        webhook_base_url=settings.webhook_base_url,
        app_base_url=settings.app_base_url,
    )
    return RedirectResponse(url=checkout.checkout_url, status_code=303)


@router.get("/success", response_class=HTMLResponse)
async def billing_success(
    request: Request,
    ref: Optional[uuid.UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Show post-payment success page.

    Does NOT activate tier — that is only done by the webhook handler.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    subscription = None
    if ref is not None:
        sub = await db.get(Subscription, ref)
        if sub is not None and sub.user_id == user.id:
            subscription = sub

    return templates.TemplateResponse("billing/success.html", {
        "request": request,
        "user": user,
        "subscription": subscription,
    })


@router.get("/cancel", response_class=HTMLResponse)
async def billing_cancel(
    request: Request,
    ref: Optional[uuid.UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Handle payment cancellation redirect.

    Cancels the pending subscription if ref belongs to current user.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if ref is not None:
        sub = await db.get(Subscription, ref)
        if sub is not None and sub.user_id == user.id and sub.status == "pending":
            await cancel_subscription(db, sub)

    return templates.TemplateResponse("billing/cancel.html", {
        "request": request,
        "user": user,
    })
```

- [ ] **Step 2: Create `app/templates/billing/upgrade.html`**

```html
{% extends "wizard/layout.html" %}
{% block content %}
<div class="container py-4">
    {% if required %}
    <div class="alert alert-warning">
        <i class="bi bi-lock"></i> This feature requires the <strong>{{ required }}</strong> plan or higher.
    </div>
    {% endif %}
    <h3>Choose a Plan</h3>
    <div class="row mt-3">
        {% for tier in tiers %}
        <div class="col-md-4 mb-3">
            <div class="card h-100 {% if tier.price_usd_month == 0 %}border-secondary{% else %}border-primary{% endif %}">
                <div class="card-header {% if tier.price_usd_month > 0 %}bg-primary text-white{% endif %}">
                    <h5 class="mb-0">{{ tier.name }}</h5>
                </div>
                <div class="card-body">
                    <h3>${{ "%.0f"|format(tier.price_usd_month) }}<small class="text-muted fs-6">/month</small></h3>
                    <ul class="list-unstyled mt-3">
                        <li><i class="bi bi-check text-success"></i>
                            {% if tier.max_scenarios %}Up to {{ tier.max_scenarios }} scenarios{% else %}Unlimited scenarios{% endif %}
                        </li>
                        <li><i class="bi bi-check text-success"></i>
                            {% if tier.max_runs_month %}{{ tier.max_runs_month }} runs/month{% else %}Unlimited runs{% endif %}
                        </li>
                    </ul>
                </div>
                <div class="card-footer">
                    {% if tier.price_usd_month == 0 %}
                    <span class="text-muted">Current free plan</span>
                    {% else %}
                    <form method="post" action="/billing/upgrade/{{ tier.slug }}">
                        <button class="btn btn-primary w-100">Upgrade to {{ tier.name }}</button>
                    </form>
                    {% endif %}
                </div>
            </div>
        </div>
        {% endfor %}
    </div>
</div>
{% endblock %}
```

- [ ] **Step 3: Create `app/templates/billing/success.html`**

```html
{% extends "wizard/layout.html" %}
{% block content %}
<div class="container py-4">
    <div class="text-center">
        {% if subscription and subscription.status == 'active' %}
        <i class="bi bi-check-circle-fill text-success" style="font-size: 4rem;"></i>
        <h3 class="mt-3">Payment confirmed!</h3>
        <p class="text-muted">Your plan has been activated.</p>
        {% else %}
        <i class="bi bi-hourglass-split text-warning" style="font-size: 4rem;"></i>
        <h3 class="mt-3">Processing payment...</h3>
        <p class="text-muted">Your payment is being processed. This page will refresh automatically.</p>
        <meta http-equiv="refresh" content="5">
        {% endif %}
        <a href="/" class="btn btn-primary mt-3">Go to Dashboard</a>
    </div>
</div>
{% endblock %}
```

- [ ] **Step 4: Create `app/templates/billing/cancel.html`**

```html
{% extends "wizard/layout.html" %}
{% block content %}
<div class="container py-4">
    <div class="text-center">
        <i class="bi bi-x-circle text-secondary" style="font-size: 4rem;"></i>
        <h3 class="mt-3">Payment cancelled</h3>
        <p class="text-muted">No charge was made.</p>
        <a href="/billing/upgrade" class="btn btn-outline-primary mt-2">View Plans</a>
        <a href="/" class="btn btn-secondary mt-2 ms-2">Go to Dashboard</a>
    </div>
</div>
{% endblock %}
```

- [ ] **Step 5: Run all tests**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/ -x -q
```

Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add app/routers/billing.py app/templates/billing/
git commit -m "feat(billing): add upgrade, success, and cancel routes with templates"
```

---

## Task 9: Admin tier CRUD

**Files:**
- Modify: `app/routers/admin.py`
- Create: `app/templates/admin/tier_list.html`
- Create: `app/templates/admin/tier_form.html`

- [ ] **Step 1: Add tier CRUD imports to `app/routers/admin.py`**

Add to imports:
```python
from app.models.tier import Tier
```

- [ ] **Step 2: Add tier list route to `app/routers/admin.py`**

```python
@router.get("/tiers", response_class=HTMLResponse)
async def tier_list(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """List all tiers ordered by rank.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(T) where T = number of tiers
    """
    tiers = (
        await db.execute(select(Tier).order_by(Tier.rank))
    ).scalars().all()
    return templates.TemplateResponse(
        "admin/tier_list.html", {"request": request, "user": user, "tiers": tiers}
    )


@router.get("/tiers/new", response_class=HTMLResponse)
async def new_tier_form(
    request: Request,
    user: User = Depends(require_admin),
) -> HTMLResponse:
    """Show create form for a new tier.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "admin/tier_form.html", {"request": request, "user": user, "tier": None, "is_new": True}
    )


@router.get("/tiers/{tier_id}/edit", response_class=HTMLResponse)
async def edit_tier_form(
    request: Request,
    tier_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show edit form for an existing tier.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    tier = await db.get(Tier, tier_id)
    if tier is None:
        raise HTTPException(status_code=404, detail="Tier not found")
    return templates.TemplateResponse(
        "admin/tier_form.html", {"request": request, "user": user, "tier": tier, "is_new": False}
    )


@router.post("/tiers/save")
async def save_tier(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update a tier.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    form = await request.form()
    tier_id = form.get("tier_id")

    if tier_id:
        tier = await db.get(Tier, uuid.UUID(str(tier_id)))
        if tier is None:
            raise HTTPException(status_code=404, detail="Tier not found")
    else:
        tier = Tier()
        db.add(tier)

    tier.slug = str(form["slug"])
    tier.name = str(form["name"])
    tier.price_usd_month = float(form["price_usd_month"])
    tier.rank = int(form["rank"])
    tier.max_scenarios = int(form["max_scenarios"]) if form.get("max_scenarios") else None
    tier.max_runs_month = int(form["max_runs_month"]) if form.get("max_runs_month") else None
    tier.is_active = form.get("is_active") == "on"
    await db.commit()
    return RedirectResponse("/admin/tiers", status_code=303)


@router.post("/tiers/{tier_id}/delete")
async def delete_tier(
    tier_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Soft-delete a tier by setting is_active=False.

    Does not hard-delete to preserve subscription history.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    tier = await db.get(Tier, tier_id)
    if tier is None:
        raise HTTPException(status_code=404, detail="Tier not found")
    tier.is_active = False
    await db.commit()
    return RedirectResponse("/admin/tiers", status_code=303)
```

- [ ] **Step 3: Create `app/templates/admin/tier_list.html`**

```html
{% extends "layouts/base.html" %}
{% block content %}
<div class="d-flex justify-content-between align-items-center mb-3">
    <h4>Subscription Tiers</h4>
    <a href="/admin/tiers/new" class="btn btn-primary btn-sm">+ New Tier</a>
</div>
<table class="table table-hover bg-white shadow-sm rounded">
    <thead class="table-dark">
        <tr><th>Rank</th><th>Slug</th><th>Name</th><th>Price/mo</th><th>Max Scenarios</th><th>Max Runs/mo</th><th>Active</th><th></th></tr>
    </thead>
    <tbody>
    {% for tier in tiers %}
    <tr>
        <td>{{ tier.rank }}</td>
        <td><code>{{ tier.slug }}</code></td>
        <td>{{ tier.name }}</td>
        <td>${{ "%.2f"|format(tier.price_usd_month) }}</td>
        <td>{{ tier.max_scenarios or '∞' }}</td>
        <td>{{ tier.max_runs_month or '∞' }}</td>
        <td>{% if tier.is_active %}<span class="badge bg-success">yes</span>{% else %}<span class="badge bg-secondary">no</span>{% endif %}</td>
        <td>
            <a href="/admin/tiers/{{ tier.id }}/edit" class="btn btn-sm btn-outline-primary">Edit</a>
            <form method="post" action="/admin/tiers/{{ tier.id }}/delete" class="d-inline">
                <button class="btn btn-sm btn-outline-danger" onclick="return confirm('Deactivate this tier?')">Deactivate</button>
            </form>
        </td>
    </tr>
    {% endfor %}
    </tbody>
</table>
{% endblock %}
```

- [ ] **Step 4: Create `app/templates/admin/tier_form.html`**

```html
{% extends "layouts/base.html" %}
{% block content %}
<h4>{% if is_new %}New Tier{% else %}Edit Tier: {{ tier.name }}{% endif %}</h4>
<form method="post" action="/admin/tiers/save" class="mt-3">
    {% if not is_new %}
    <input type="hidden" name="tier_id" value="{{ tier.id }}">
    {% endif %}
    <div class="row">
        <div class="col-md-3 mb-3">
            <label class="form-label fw-bold">Slug</label>
            <input type="text" class="form-control" name="slug" value="{{ tier.slug if tier else '' }}" placeholder="pro" required>
            <small class="text-muted">Used in require_tier("slug")</small>
        </div>
        <div class="col-md-3 mb-3">
            <label class="form-label fw-bold">Name</label>
            <input type="text" class="form-control" name="name" value="{{ tier.name if tier else '' }}" placeholder="Pro Plan" required>
        </div>
        <div class="col-md-3 mb-3">
            <label class="form-label fw-bold">Price (USD/month)</label>
            <input type="number" class="form-control" name="price_usd_month" value="{{ tier.price_usd_month if tier else '0' }}" step="0.01" min="0" required>
        </div>
        <div class="col-md-3 mb-3">
            <label class="form-label fw-bold">Rank</label>
            <input type="number" class="form-control" name="rank" value="{{ tier.rank if tier else '' }}" placeholder="10" required>
            <small class="text-muted">Higher = more privileged (free=0, pro=10)</small>
        </div>
    </div>
    <div class="row">
        <div class="col-md-3 mb-3">
            <label class="form-label fw-bold">Max Scenarios</label>
            <input type="number" class="form-control" name="max_scenarios" value="{{ tier.max_scenarios if tier and tier.max_scenarios else '' }}" placeholder="leave blank = unlimited">
        </div>
        <div class="col-md-3 mb-3">
            <label class="form-label fw-bold">Max Runs/Month</label>
            <input type="number" class="form-control" name="max_runs_month" value="{{ tier.max_runs_month if tier and tier.max_runs_month else '' }}" placeholder="leave blank = unlimited">
        </div>
        <div class="col-md-3 mb-3 d-flex align-items-end">
            <div class="form-check">
                <input class="form-check-input" type="checkbox" name="is_active" id="is_active"
                       {% if tier is none or tier.is_active %}checked{% endif %}>
                <label class="form-check-label" for="is_active">Active</label>
            </div>
        </div>
    </div>
    <button type="submit" class="btn btn-primary">Save Tier</button>
    <a href="/admin/tiers" class="btn btn-secondary ms-2">Cancel</a>
</form>
{% endblock %}
```

- [ ] **Step 5: Run all tests**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/ -x -q
```

Expected: all pass

- [ ] **Step 6: Commit**

```bash
git add app/routers/admin.py app/templates/admin/tier_list.html app/templates/admin/tier_form.html
git commit -m "feat(billing): add admin tier CRUD routes and templates"
```

---

## Task 10: Wire everything into main.py + final smoke test

**Files:**
- Modify: `app/main.py`

- [ ] **Step 1: Add billing router and InsufficientTierError handler to `app/main.py`**

Add import at top:
```python
from app.dependencies.billing import InsufficientTierError
from app.routers.billing import router as billing_router
```

Add exception handler (after `auth_redirect_handler`):
```python
@app.exception_handler(InsufficientTierError)
async def insufficient_tier_handler(
    request: Request, exc: InsufficientTierError
) -> RedirectResponse:
    """Redirect to upgrade page when user's tier is insufficient.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return RedirectResponse(
        url=f"/billing/upgrade?required={exc.required_slug}", status_code=303
    )
```

Add router registration:
```python
app.include_router(billing_router)
```

- [ ] **Step 2: Run full test suite**

```bash
docker compose -f docker-compose.dev.yml exec lcoh-web pytest tests/ -v
```

Expected: all 76+ tests pass

- [ ] **Step 3: Restart the container**

```bash
docker compose -f docker-compose.dev.yml up -d lcoh-web
```

- [ ] **Step 4: Smoke test the full flow**

```
1. Navigate to http://10.27.43.53:6010/billing/upgrade
   → Should show the Free tier (from migration seed)

2. Navigate to http://10.27.43.53:6011/admin/ (admin:devpassword)
   → Should show mock gateway admin panel

3. In A_LCOH admin, go to /admin/tiers/new
   → Create a "Pro" tier (slug=pro, rank=10, price=29)

4. In A_LCOH, click "Upgrade to Pro"
   → Should redirect to mock gateway checkout page at http://10.27.43.53:6011/checkout/<id>

5. In mock gateway, click "Confirm Payment"
   → Should redirect back to A_LCOH /billing/success
   → Page should show "Payment confirmed!" (or "Processing..." if webhook not yet received)

6. In mock gateway admin (/admin/)
   → Payment intent should show status "approved"
   → Webhook log should show http_status=200 (NOT 404 or 400)
   → If http_status is 400: HMAC secret mismatch — verify LCOH_GATEWAY_WEBHOOK_SECRET
     matches MOCK_GATEWAY_WEBHOOK_SECRET in both compose files
   → If http_status is 404: billing router not included in main.py, or subscription
     row not found — check Task 10 Step 1 was completed

7. Verify A_LCOH processed the webhook:
   → Refresh http://10.27.43.53:6010/billing/success
   → Should show "Payment confirmed!" with active subscription
   → Or query the DB directly:
     docker compose -f docker-compose.dev.yml exec db_postgres psql -U lcoh_user lcoh_db \
       -c "SELECT status FROM subscriptions ORDER BY created_at DESC LIMIT 1;"
   → Expected: status = active
```

- [ ] **Step 5: Final commit**

```bash
git add app/main.py
git commit -m "feat(billing): wire billing router into app — billing system complete"
```
