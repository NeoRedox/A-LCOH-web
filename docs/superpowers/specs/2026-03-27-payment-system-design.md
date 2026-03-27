# Payment System Design — A_LCOH

**Date:** 2026-03-27
**Status:** Approved
**Scope:** Tier-based subscription system with a mock payment gateway

---

## 1. Context

A_LCOH is a PEM electrolysis LCOH calculation webapp. The `User` model already
has a `plan_type` field (currently unused, defaulting to `"free"`). This spec
designs a production-grade subscription tier system backed by an independent
mock payment gateway that can be swapped for a real provider (Stripe,
MercadoPago, etc.) with a new `GatewayClient` implementation and env var changes.

---

## 2. Goals

- Admin-configurable tiers (no code changes to add/edit plans)
- Route-level tier enforcement via a single `require_tier("slug")` dependency
- Mock payment gateway that simulates real webhook flows including HMAC signing
- Clean abstraction layer so the real payment provider swap requires only a new
  `GatewayClient` implementation — zero changes to A_LCOH routers or services
- Idempotent webhook handling (duplicate events are safe)
- Full audit trail of webhook events

---

## 3. Architecture

```
A_LCOH (port 6010)                  mock_payments (port 6011)
  │                                         │
  │  POST /api/v1/checkout/sessions         │
  │────────────────────────────────────────▶│  Creates PaymentIntent in own DB
  │◀────────────────────────────────────────│  Returns { session_id, checkout_url }
  │                                         │
  │  redirect user → checkout_url           │
  │────────────────────────────────────────▶│  Shows "bank" confirmation UI
  │                                         │  User confirms / cancels
  │                                         │
  │  POST /billing/webhook (HMAC-signed)    │
  │◀────────────────────────────────────────│  { event: "payment.succeeded", ... }
  │  Verifies HMAC signature                │
  │  Updates subscription + user tier       │
  │  Redirects user to success_url          │
```

**Key principle:** The `success_url` redirect is cosmetic only. The webhook is
the sole source of truth for tier activation. A manipulated redirect never
triggers a DB change.

---

## 4. Data Models

### 4.1 mock_payments (own PostgreSQL)

Both tables use the existing `TimestampMixin` pattern (`created_at`,
`updated_at` with `onupdate=func.now()`).

#### `payment_intents`
| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `external_ref` | Text unique | `subscription.id` from A_LCOH (see §6.4) |
| `amount_usd` | Numeric | |
| `description` | Text | e.g. "Pro Plan - monthly" |
| `status` | Text | `pending` \| `approved` \| `failed` \| `cancelled` |
| `webhook_url` | Text | Where to POST the event |
| `success_url` | Text | Redirect after approval |
| `cancel_url` | Text | Redirect after cancellation |
| `metadata` | JSONB | `{ user_id, tier_id, … }` |
| `created_at` | Timestamp | auto via TimestampMixin |
| `updated_at` | Timestamp | auto-updated on write |

#### `webhook_logs`
| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `payment_intent_id` | UUID FK | |
| `event_id` | Text unique | `evt_<uuid>` — idempotency key |
| `event_type` | Text | `payment.succeeded` \| `payment.failed` \| `payment.cancelled` |
| `payload` | JSONB | Full body sent |
| `http_status` | Integer nullable | Response code from A_LCOH (null if timeout/error) |
| `error_detail` | Text nullable | Network error message if delivery failed |
| `sent_at` | Timestamp | |

### 4.2 A_LCOH (new Alembic migration)

Both tables use the existing `TimestampMixin` (`created_at` + `updated_at`).

#### `tiers`
| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `slug` | Text unique | `free`, `pro`, `enterprise` |
| `name` | Text | Display name |
| `price_usd_month` | Numeric | 0 for free |
| `rank` | Integer unique | Hierarchy order. Higher = more privileged. free=0, pro=10, enterprise=20 |
| `max_scenarios` | Integer nullable | NULL = unlimited |
| `max_runs_month` | Integer nullable | NULL = unlimited |
| `is_active` | Boolean | Soft-disable without deleting |
| `created_at` / `updated_at` | Timestamp | TimestampMixin |

#### `subscriptions`
| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | Also used as `external_ref` in gateway calls |
| `user_id` | UUID FK → users | |
| `tier_id` | UUID FK → tiers | |
| `status` | Text | `pending` \| `active` \| `cancelled` \| `past_due` |
| `gateway_ref` | Text unique | `session_id` returned by gateway — unique constraint prevents double activation |
| `current_period_end` | Timestamp nullable | |
| `created_at` / `updated_at` | Timestamp | TimestampMixin |

#### Migration: `User.plan_type`

The `plan_type: Text` column on `users` is **dropped** in this migration. Any
references to it in the codebase (currently only the TODO in `user.py`) must be
removed in the same PR. Going forward, a user's effective tier is resolved by
querying: `subscriptions WHERE user_id=X AND status='active' ORDER BY created_at DESC LIMIT 1`.

---

## 5. API Contract (mock_payments)

### 5.1 Create checkout session

```
POST /api/v1/checkout/sessions
Content-Type: application/json

{
  "external_ref": "<subscription.id from A_LCOH>",
  "amount_usd": 29.00,
  "description": "Pro Plan - monthly",
  "webhook_url": "http://lcoh-web:8000/billing/webhook",
  "success_url":  "http://lcoh-web:8000/billing/success?ref=<subscription.id>",
  "cancel_url":   "http://lcoh-web:8000/billing/cancel?ref=<subscription.id>",
  "metadata": { "user_id": "...", "tier_id": "..." }
}

→ 201 { "session_id": "pi_abc123", "checkout_url": "http://mock:6011/checkout/pi_abc123" }
```

### 5.2 Query session status

```
GET /api/v1/checkout/sessions/{session_id}
→ 200 { "session_id": "...", "status": "pending|approved|failed|cancelled", "metadata": {...} }
```

### 5.3 Webhook payload (HMAC-signed)

```
POST <webhook_url>
Content-Type: application/json
X-Gateway-Signature: sha256=<hmac-sha256-hex>

{
  "id": "evt_<uuid>",
  "event": "payment.succeeded",
  "session_id": "pi_abc123",
  "external_ref": "<subscription.id>",
  "metadata": { "user_id": "...", "tier_id": "..." },
  "timestamp": "2026-03-27T12:00:00Z"
}
```

Signature: `HMAC-SHA256(body_bytes, GATEWAY_WEBHOOK_SECRET)` encoded as hex,
prefixed with `sha256=`. A_LCOH rejects requests where the header is absent or
the signature does not match — before any JSON parsing.

### 5.4 Admin panel routes (mock_payments UI)

All admin routes require HTTP Basic Auth (credentials from `MOCK_ADMIN_USER` /
`MOCK_ADMIN_PASSWORD` env vars). This is a hard requirement — the admin can
fire arbitrary `payment.succeeded` webhooks for any user.

```
GET  /admin/                          List all payment intents + delivery status
GET  /admin/intents/{id}              Detail: status, webhook logs, action buttons
POST /admin/intents/{id}/approve      Fire payment.succeeded webhook
POST /admin/intents/{id}/fail         Fire payment.failed webhook
POST /admin/intents/{id}/cancel       Fire payment.cancelled webhook
```

Failed webhook deliveries (timeout or non-200) are surfaced in the intent
detail page with the error detail from `webhook_logs.error_detail`.

### 5.5 Webhook dispatch behavior (mock_payments outbound)

Single attempt per admin action. Timeout: 5 seconds. No automatic retry (v1).
The result (HTTP status or error) is saved to `webhook_logs` regardless of
success/failure. The admin can re-trigger manually if delivery failed.

---

## 6. A_LCOH Changes

### 6.1 New files

```
app/
  models/
    tier.py              # Tier ORM model
    subscription.py      # Subscription ORM model
  services/
    billing_service.py   # create_checkout(), activate_subscription(), cancel()
    gateway_client.py    # PaymentGatewayClient Protocol + MockGatewayClient
  routers/
    billing.py           # /billing/upgrade, /billing/webhook, /billing/success, /billing/cancel
  dependencies/
    billing.py           # require_tier(slug) FastAPI dependency
```

### 6.2 Tier management (Admin UI)

The existing `/admin/*` router gains routes for tier CRUD:

```
GET  /admin/tiers               List all tiers
GET  /admin/tiers/new           Create form
POST /admin/tiers/save          Create or update
POST /admin/tiers/{id}/delete   Soft-delete (set is_active=False)
```

Seeding: an Alembic data migration seeds the initial `free` tier (rank=0,
max_scenarios=3, max_runs_month=10) so the app is functional immediately after
migration. No user has a subscription yet — they default to free-tier behavior
via the `require_tier` dependency (see §6.3).

### 6.3 Route protection

```python
@router.get("/export/pdf")
async def export_pdf(
    user: User = Depends(require_tier("pro")),
):
    ...
```

**`require_tier(slug)` behavior:**

1. Calls `get_current_user(request)` internally. If the user is not logged in,
   `AuthRedirectError` is raised → global handler redirects to `/auth/login`.
   Unauthenticated users never see a payment wall.
2. Queries the active subscription for the user. If none exists, the user is
   treated as `free` tier (rank=0).
3. Loads the required tier by slug, reads its `rank`.
4. If `user_tier.rank >= required_tier.rank` → passes through.
5. Otherwise → raises `HTTPException(402)` with a redirect header to
   `/billing/upgrade?required=<slug>`.

Tier rank is read from DB on every protected request (no caching in v1).

### 6.4 Checkout flow in `billing_service`

The **exact order** matters for race-safety:

```
1. Load tier by slug from DB
2. Create Subscription(user_id, tier_id, status="pending") → commit to DB
   ← subscription.id is now the external_ref
3. Call gateway_client.create_checkout_session(external_ref=subscription.id, ...)
   ← if this call fails, the pending subscription row is left in DB
     (harmless — it will never be activated without a webhook)
4. Update subscription.gateway_ref = session_id returned by gateway → commit
5. Redirect user to checkout_url
```

This order is race-safe: the Subscription row exists before the user reaches
the gateway, so the webhook can arrive at any time without missing a row.

**On `gateway_ref` NULL window:** between Step 2 (row created) and Step 4
(gateway_ref committed), the `gateway_ref` column is NULL. A webhook lookup by
`gateway_ref` during this window would find no row. This window is practically
unreachable: the webhook can only fire after the user acts on the checkout UI
— which requires receiving `checkout_url` from Step 5, which happens after
Step 4 commits. If Step 3 fails, `checkout_url` is never returned, the user is
never redirected, and no webhook fires. The race window is zero in normal operation.

### 6.5 Webhook handler

```
POST /billing/webhook

Implementation rules:
  - Declare parameter as Request only (not a Pydantic model)
  - Call body_bytes = await request.body() FIRST — raw bytes needed for HMAC
  - Do NOT let FastAPI/Pydantic consume the body before HMAC check
  - After HMAC verification, manually call json.loads(body_bytes)

Steps:
  1. Check Content-Type header == "application/json" → 400 if not
  2. body_bytes = await request.body()
  3. Verify X-Gateway-Signature header present → 400 if missing
  4. gateway_client.verify_webhook_signature(body_bytes, signature_header)
     → 400 if invalid (log the attempt)
  5. event = json.loads(body_bytes)
  6. Check webhook_logs (or processed set) for event["id"]
     → Already processed: return 200 immediately (idempotent, no DB change)
  7. Find Subscription by gateway_ref == event["session_id"] → 404 if missing
  8. Dispatch by event type:
       payment.succeeded  → subscription.status = "active"
       payment.failed     → subscription.status = "past_due"
       payment.cancelled  → subscription.status = "cancelled"
  9. Record event["id"] in processed events (prevents duplicate processing
     even across different event types for the same session)
  10. Commit, return 200
```

**Idempotency key:** `event["id"]` (the `evt_<uuid>` field), NOT subscription
status. This correctly handles duplicate webhooks of any event type.

To track processed event IDs, add a `processed_webhook_events` table to A_LCOH:

```
processed_webhook_events
  event_id    Text PK              -- evt_<uuid>
  received_at Timestamp NOT NULL   -- server_default=func.now(), no TimestampMixin needed
```

### 6.6 `/billing/success` and `/billing/cancel` handlers

```
GET /billing/success?ref=<subscription.id>
  - Requires auth (calls get_current_user)
  - Reads subscription by ID, verifies it belongs to current user
  - Renders a "thank you" page regardless of subscription status
    (webhook may not have arrived yet — do NOT activate tier here)
  - If subscription.status is already "active": show confirmation + link to dashboard
  - If subscription.status is still "pending": show "payment processing" message

GET /billing/cancel?ref=<subscription.id>
  - Requires auth (calls get_current_user)
  - Loads subscription by ID; verifies subscription.user_id == current_user.id → 403 if not
  - Sets subscription.status = "cancelled" if still "pending" (no-op if already cancelled)
  - Renders "payment cancelled" page with link back to /billing/upgrade
```

### 6.7 Gateway abstraction

```python
# app/services/gateway_client.py

class PaymentGatewayClient(Protocol):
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
```

Configured via env vars:

```
LCOH_GATEWAY_BASE_URL=http://mock_payments:6011      # dev
LCOH_GATEWAY_WEBHOOK_SECRET=whsec_dev_secret_here
```

**Real provider swap:** Implement `StripeGatewayClient` (or equivalent)
satisfying the same `Protocol`. Note: Stripe uses static webhook registration
(URLs registered in the Stripe dashboard, not passed per-session). This means
`webhook_url` in `create_checkout_session` will be a no-op parameter for Stripe.
The `Protocol` interface is intentionally a superset — Stripe's client simply
ignores that parameter. No changes are needed outside `gateway_client.py`.

---

## 7. Deployment

### mock_payments compose

```
/srv/docker/admin/mock_payments/
  app/
    main.py
    models/           payment_intent.py, webhook_log.py
    routers/          api.py, checkout.py, admin.py
    services/         webhook_dispatcher.py
    templates/        checkout/, admin/
  docker-compose.yml  (FastAPI + PostgreSQL, port 6011)
  Dockerfile
  .env.example
```

mock_payments is deployment-independent from A_LCOH. It runs on port 6011.

### Environment variables (A_LCOH `.env`)

```
LCOH_GATEWAY_BASE_URL=http://10.27.43.53:6011
LCOH_GATEWAY_WEBHOOK_SECRET=whsec_dev_secret_here
```

### Environment variables (mock_payments `.env`)

```
MOCK_GATEWAY_WEBHOOK_SECRET=whsec_dev_secret_here   # must match A_LCOH
MOCK_DATABASE_URL=postgresql+asyncpg://...
MOCK_SECRET_KEY=change-me
MOCK_ADMIN_USER=admin
MOCK_ADMIN_PASSWORD=change-me-in-dev
```

---

## 8. Security Checklist

| Risk | Mitigation |
|---|---|
| Forged webhook claiming payment succeeded | HMAC-SHA256 on raw bytes before JSON parse; reject missing/invalid signatures with 400 |
| Redirect manipulation to bypass payment | success_url redirect is cosmetic — webhook is sole activation trigger |
| Duplicate webhook activating tier twice | Idempotency on `event["id"]` via `processed_webhook_events` table |
| Tier checked from stale session data | Tier resolved from DB on every protected request |
| Race condition: webhook arrives before Subscription row | Subscription row created and committed before user redirected to checkout |
| MITM in dev | HTTP acceptable; production requires HTTPS termination at ingress |
| Mock admin panel fires arbitrary webhooks | HTTP Basic Auth on all `/admin/*` routes (credentials from env vars) |
| Raw body consumed before HMAC check | Webhook handler uses `await request.body()` before any JSON parsing |
| Content-Type spoofing | Check `Content-Type: application/json` header before processing |

---

## 9. Testing Strategy

### Unit tests (no network, no DB)
- `test_gateway_client.py` — `verify_webhook_signature()` valid and invalid cases
- `test_billing_service.py` — idempotency logic, tier activation, cancellation, rank comparison
- `test_require_tier.py` — unauthenticated → login redirect; free on free route → pass; free on pro route → 402; pro on pro route → pass

### Integration tests (mock_payments running)
- `test_checkout_flow.py` — full flow: create session → admin approves → webhook → tier active
- `test_webhook_duplicates.py` — same `event["id"]` twice → single DB change, both return 200
- `test_webhook_tampered.py` — wrong signature → 400, tier unchanged; missing signature → 400
- `test_webhook_content_type.py` — wrong Content-Type → 400

### mock_payments tests
- `test_mock_api.py` — POST /checkout/sessions → valid response shape
- `test_mock_admin_auth.py` — admin routes without credentials → 401
- `test_mock_admin.py` — admin approve → webhook dispatched → log saved with http_status
- `test_mock_signature.py` — HMAC generated correctly and verifiable by A_LCOH logic

---

## 10. Out of Scope (v1)

- Proration (upgrading mid-cycle)
- Multiple simultaneous active subscriptions per user
- Invoice / receipt emails
- Real payment provider integration (Stripe/MercadoPago)
- Subscription renewal automation (cron-based renewal is v2)
- Multi-user / team plans
- Webhook automatic retry (admin re-triggers manually)
- Subscription upgrade/downgrade within an active period (cancel + new checkout)
