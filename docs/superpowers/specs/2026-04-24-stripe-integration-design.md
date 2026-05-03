# Stripe Payment Integration Design — A_LCOH

**Date:** 2026-04-24
**Status:** Approved
**Scope:** Replace `MockGatewayClient` with a real Stripe implementation, adding one-time and recurring subscription modes with full UX suite.

---

## 1. Context

A_LCOH already has a complete billing infrastructure backed by `mock_payments`, a local FastAPI gateway. The existing `PaymentGatewayClient` Protocol was designed explicitly for this swap. The spec `2026-03-27-payment-system-design.md` established: *"the real provider swap requires only a new GatewayClient implementation — zero changes to A_LCOH routers or services."*

This spec completes that promise with Stripe, adding two payment modes (one-time and recurring) and a comprehensive UX for plan selection, activation feedback, and subscription management.

---

## 2. Goals

- Replace `MockGatewayClient` with `StripeGatewayClient` satisfying the existing Protocol
- Support two payment modes per tier: one-time (30-day access) and recurring (auto-renew monthly)
- User selects mode at checkout on the "Choose a Plan" page
- In-app cancellation of recurring subscriptions (`cancel_at_period_end=True`)
- HTMX polling on success page until webhook confirms activation
- My Account page shows live subscription state with correct labels per mode
- Email notifications at all lifecycle events
- Single additive Alembic migration — no destructive changes

---

## 3. Architecture

### Protocol extension

The `PaymentGatewayClient` Protocol gains two new methods:

```python
@dataclass
class NormalizedWebhookEvent:
    event_id: str
    event_type: str   # see §5 for allowed values
    session_id: str   # value stored in Subscription.gateway_ref (see §4 note)

class PaymentGatewayClient(Protocol):
    async def create_checkout_session(
        self, external_ref, amount_usd, description,
        webhook_url, success_url, cancel_url, metadata,
        mode: Literal["payment", "subscription"],
        price_id: str,
    ) -> CheckoutSession: ...

    def parse_webhook_event(
        self, raw_body: bytes, headers: dict[str, str]
    ) -> NormalizedWebhookEvent: ...
    # Raises ValueError if signature is invalid.
    # billing.py catches ValueError and returns JSONResponse({"detail": "invalid signature"}, status_code=400).

    async def cancel_subscription(
        self, stripe_subscription_id: str
    ) -> None: ...
```

`verify_webhook_signature` is absorbed into `parse_webhook_event` — signature verification and payload parsing happen atomically inside the gateway client. `billing.py` webhook handler calls `gateway.parse_webhook_event(raw_body, dict(request.headers))` and acts on the normalized result.

### Factory

`get_gateway_client()` in `gateway_client.py` returns `StripeGatewayClient` when `LCOH_STRIPE_SECRET_KEY` is set, otherwise falls back to `MockGatewayClient`. No feature flag needed.

### Flow diagram

```
User → /account/ → "Change plan" → /billing/upgrade
     → chooses tier + mode (toggle) → POST /billing/upgrade
     → create_checkout_session(mode, price_id) → Stripe API
     → redirect to checkout.stripe.com
     → payment done → redirect to /billing/success?ref=<subscription_id>
     → success page polls GET /billing/activation-status?ref=<id> every 2s
     ← Stripe fires POST /billing/webhook
     → gateway.parse_webhook_event() → NormalizedWebhookEvent
     → subscription activated in DB
     → polling returns active=true → page shows tier + expiry
```

---

## 4. Data Model Changes

### `tiers` table (additive migration)

| Column | Type | Notes |
|---|---|---|
| `stripe_price_id_onetime` | Text nullable | Stripe Price ID for one-time payment |
| `stripe_price_id_recurring` | Text nullable | Stripe Price ID for monthly subscription |

A tier with only `stripe_price_id_onetime` does not show the recurring option. A tier with only `stripe_price_id_recurring` does not show the one-time option. The toggle is hidden if only one mode is available.

### `subscriptions` table (additive migration)

| Column | Type | Notes |
|---|---|---|
| `mode` | Text nullable | `"onetime"` \| `"recurring"` |
| `stripe_customer_id` | Text nullable | Stripe Customer ID (recurring only) |
| `stripe_subscription_id` | Text unique nullable | Stripe Subscription ID (recurring only, used for cancellation) |

### `gateway_ref` field — what is stored

For **one-time** payments: `gateway_ref` stores the Stripe Checkout Session ID (`cs_...`). The `checkout.session.completed` webhook matches by this ID.

For **recurring** subscriptions: `gateway_ref` stores the Stripe Subscription ID (`sub_...`), extracted from `checkout.session.completed` payload (`session.subscription`). Subsequent `invoice.paid` / `customer.subscription.deleted` events carry this same `subscription_id` for matching.

`stripe_subscription_id` on `Subscription` mirrors `gateway_ref` for recurring rows; it is the field passed to `cancel_subscription()`.

### Polling endpoint (no new model)

`GET /billing/activation-status?ref=<subscription_id>` queries the existing `subscriptions` table and returns JSON:

```json
{ "active": true, "tier_name": "ULTRA", "expires_at": "2026-05-24T22:00:00Z" }
```

This is a JSON endpoint (consumed by HTMX, not browser-direct), so `raise HTTPException` is correct.

### Migration

One additive-only Alembic migration. All new columns are nullable with no server default required. No `op.drop_*` operations. No destructive risk.

---

## 5. Webhook Event Mapping

`StripeGatewayClient.parse_webhook_event()` verifies the `Stripe-Signature` header using `stripe.Webhook.construct_event()` and maps Stripe event types to internal event types:

| Stripe event | Internal `event_type` | Triggered by |
|---|---|---|
| `checkout.session.completed` | `payment.succeeded` | One-time or first recurring payment |
| `checkout.session.expired` | `payment.cancelled` | Session timeout or user abandonment |
| `invoice.paid` | `subscription.renewed` | Monthly auto-renewal |
| `invoice.payment_failed` | `payment.failed` | Card declined on renewal |
| `customer.subscription.deleted` | `subscription.deleted` | User cancelled or Stripe cancelled |

`billing.py` webhook handler dispatches on these five internal event types:

- `payment.succeeded` → activate subscription, set `current_period_end = now + 30d`
- `payment.cancelled` → mark `cancelled`
- `payment.failed` → mark `past_due`, send payment failure email
- `subscription.renewed` → set `current_period_end` from Stripe's `invoice.lines.data[0].period.end` (Unix timestamp in payload) — do not calculate locally
- `subscription.deleted` → mark `cancelled`, send cancellation confirmation email

All events are recorded in `ProcessedWebhookEvent` for idempotency (existing pattern, unchanged).

---

## 6. Billing UX

### `/billing/upgrade` — Choose a Plan page (aligned with Figma `myaccount/change-plan`)

- Grid of tier cards: Free / Pro / Plus / Ultra (or whatever tiers are in DB, ordered by rank)
- Each card shows: tier name, price, feature list (scenarios + runs/month), CTA button
- CTA button state:
  - Tiers below current: `Lower plan` (outlined)
  - Current tier: `Current plan` (teal filled, disabled)
  - Tiers above current: `Upgrade plan` (orange)
- Mode toggle above the grid: `Pago único` / `Suscripción automática` — hidden per-card if tier only supports one mode
- Confirmation modal (HTMX-driven, no page reload): "Do you wish to proceed with the plan change?" → Confirm (orange) / Cancel
- `Return to my account` link at bottom

**Lower plan behavior:** Clicking `Lower plan` initiates checkout for the selected tier — same Stripe checkout flow as upgrade. User's current access continues until `current_period_end`; new subscription activates after payment.

### `/billing/success` — Activation polling page

- On load: spinner + "Activando tu cuenta..."
- HTMX polls `GET /billing/activation-status?ref=<id>` every 2 seconds
- On `active: true`: replace spinner with "✓ ¡Cuenta activada! Plan {tier} activo hasta {date}." + "Ir al dashboard" button
- Timeout after 30 seconds: show static message "El pago fue recibido. Tu cuenta se activará en segundos. [Recargar página]"

### `/account/` — My Account page (Subscription panel, aligned with Figma `myaccount`)

Subscription section shows depending on state:

| State | Display |
|---|---|
| No subscription | "Free plan. [Change plan]" |
| One-time active | Plan name + price + "Access expires: {date}" + "Change plan" button |
| Recurring active | Plan name + price + "Next billing: {date}" + "Access expires: {date}" + "Change plan" button + "Cancel subscription" link |
| Expiring ≤5 days | Same + orange badge "Expira pronto" |
| Cancelled | "Plan cancelled. Access until {date}." |
| Past due | "Payment issue — please update your payment method." |

`Cancel subscription` is an orange text link that triggers an HTMX confirmation modal (no page reload):

> "¿Cancelar tu suscripción {tier}? Mantendrás acceso hasta {date}. A partir de esa fecha tu cuenta volverá al plan Free."
> [Cancelar suscripción] [Volver]

Confirming sends `POST /billing/cancel` which calls `gateway.cancel_subscription(stripe_subscription_id)` with `cancel_at_period_end=True`, marks `subscription.status = "cancelled"`, and redirects to `/account/?info=cancelled`.

---

## 7. Email Notifications

Using the existing `email_service`. All emails are sent from within the webhook handler or the ARQ daily worker.

| Trigger | Template | Notes |
|---|---|---|
| `payment.succeeded` | `subscription_activated` | Tier name, expiry date |
| `subscription.renewed` | `subscription_renewed` | New expiry date |
| `payment.failed` | `payment_failed` | Prompt to update card |
| `subscription.deleted` | `subscription_cancelled` | Access-until date |
| 5 days before `current_period_end` | `expiry_reminder` | Daily ARQ job checks all active subs |

---

## 8. Configuration

### New env vars (`config.py`)

```
LCOH_STRIPE_SECRET_KEY          sk_live_... / sk_test_...
LCOH_STRIPE_WEBHOOK_SECRET      whsec_...
LCOH_STRIPE_PUBLISHABLE_KEY     pk_live_... / pk_test_...
```

`LCOH_GATEWAY_BASE_URL` and `LCOH_GATEWAY_WEBHOOK_SECRET` remain for mock fallback.

### New dependency

`stripe` Python SDK. Only new external dependency.

### Stripe setup (one-time ops, not in code)

1. Create Products + Prices in Stripe dashboard for each tier (one-time and/or recurring)
2. Enter the resulting Price IDs into `tiers.stripe_price_id_onetime` / `tiers.stripe_price_id_recurring` via admin
3. Register webhook endpoint in Stripe dashboard pointing to `{app_base_url}/billing/webhook`
4. For dev: use Stripe CLI `stripe listen --forward-to http://localhost:6010/billing/webhook`

---

## 9. Out of Scope

- Stripe Customer Portal (replaced by in-app cancellation)
- Stripe Payment Element / embedded checkout (Stripe Checkout hosted is sufficient)
- Prorated billing on mid-cycle plan changes
- Multiple concurrent active subscriptions per user
- Invoice PDF download
