# Private catalysts & membranes for paid users — Design

**Date:** 2026-05-25
**App:** A_LCOH (Calicat LCOH webapp)
**Status:** Design approved, pending implementation plan

## Problem

A user (Roberto) reported he cannot see the "New Catalyst" / "New Membrane"
buttons, while the admin (Pablo) can. Investigation showed this is **current
behavior, not a defect**: both buttons — and the entire catalyst/membrane
create/edit/delete surface — are gated behind `user.is_admin`
(`catalysts/index.html:14`, `membranes/index.html:14`, `routers/catalysts.py:44`,
`dependencies/admin.py:20`).

However, this gate is **wrong relative to the intended product design**:

- **Free users:** cannot create (consume system catalogs only). Unchanged — the
  catalog list pages are already `require_paid`.
- **Paid (non-free) users:** create their own **private** catalysts/membranes.
- **Admins:** create **system** catalysts/membranes, available to everyone.

The models already carry `is_system` (platform-shipped vs. user-created) and
`min_tier_slug` (tier gating), but there is **no per-user ownership** — so
"user-created" items are currently global, not private. `catalyst.py` even
imports `ForeignKey` without using it: an owner FK was anticipated and never
built.

## Goals

1. Any paid user can create/edit/delete/use their **own private**
   catalysts/membranes.
2. Admins create **system** items (visible to all, tier-gated via
   `min_tier_slug`).
3. A user sees system items allowed by their tier **plus** their own private
   items — in the catalog pages **and** in the wizard dropdowns.
4. No data loss; ships through the normal dev→hml→prod pipeline.

## Non-goals (YAGNI)

- No per-tier or global **quota** on private items (unlimited for now).
- No **sharing** of private items between users.
- No change to free-user behavior (they remain paywalled on these pages).
- No granular "catalog editor" role separate from admin.

## Decisions (from brainstorming)

| # | Decision |
|---|---|
| Lifecycle | Owner has full CRUD over their own private items + uses them in their own simulations. Cannot see others' private items. System items are read-only to non-admins. |
| Uniqueness | `(owner_id, name)` unique for private items; system names globally unique; **a user cannot reuse a system item's name** (cross-partition rule, enforced at app level). |
| Limits | None (unlimited private items per paid user). |
| Route org | Approach A: dedicated user-facing CRUD routes + shared parse/validation service; `/admin/*` retained for system items. |

## Data model & migration

Add to **both** `Catalyst` and `Membrane`:

```python
owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
    ForeignKey("users.id", ondelete="CASCADE"), nullable=True, default=None,
    comment="NULL = system item (admin-created). Set = private to this user."
)
```

**Invariant:** `is_system = True ⇔ owner_id IS NULL`. Enforced by a DB `CHECK`:

```
(is_system AND owner_id IS NULL) OR (NOT is_system AND owner_id IS NOT NULL)
```

**Uniqueness** (replaces the current global `unique=True` on `name`):

- Partial unique index on `name WHERE is_system = True` → system names globally unique.
- Partial unique index on `(owner_id, name) WHERE is_system = False` → private names unique per owner.
- "User can't reuse a *system* name" is cross-partition → enforced at the
  application layer with a friendly error (no single Postgres constraint without
  a trigger).

**`min_tier_slug`:** meaningful only for system items. For private items it is
forced `NULL` (the owner always sees their own).

**Migration (additive, no data loss):**

1. Add nullable `owner_id` column + FK + the two partial unique indexes + CHECK.
2. Drop the old global unique constraint on `name`.
3. Backfill: set every existing row to `is_system = True, owner_id = NULL`
   (today all catalog rows are admin-created, so they become system items).
   Show before/after counts.

Runs through dev→hml→prod gates. **Not** executed manually against PROD
(`neoredox_prod_a_lcoh-db`).

**Accepted edge:** admin creating a system item only checks collision against
other *system* names. If a user already has a private item with that name, both
can coexist; the "private can't shadow system" rule is enforced going forward at
private-create time, not retroactively.

## Visibility & permission matrix

| Actor | List / use sees | Create | Edit / Delete |
|---|---|---|---|
| Free user | (paywalled today — unchanged) | ✗ | ✗ |
| Paid user | system items allowed by tier **+ own private** | private only (`owner_id=self`, `is_system=False`) | own private only |
| Admin | everything | system **and** (via `/admin`) any | system items + any (superuser) |

**Single visibility predicate**, extracted to one shared query builder reused by
the catalog pages and the wizard dropdowns:

```
(is_system = True AND (min_tier_slug IS NULL OR min_tier_slug IN allowed_slugs))
OR (owner_id = current_user.id)
```

Admin (non-simulating) bypasses to "all"; admin simulating behaves as the
simulated tier + own private.

## Routes (Approach A)

**New user-facing CRUD** on the existing `catalysts`/`membranes` routers, all
`require_paid`:

| Route | Behavior |
|---|---|
| `GET /catalysts/new`, `/catalysts/{id}/edit` | User form (no `is_system`/`min_tier_slug` controls) |
| `POST /catalysts/save` | Create → forces `owner_id=user.id`, `is_system=False`, `min_tier_slug=None`. Edit → ownership guard; name-collision check (vs. system names + user's own). |
| `POST /catalysts/{id}/delete` | Ownership guard, then delete |
| (identical set for `membranes`) | |

**Admin routes** (`/admin/catalysts/*`, `require_admin`) unchanged in purpose:
system items (`is_system` + `min_tier_slug` controls); admin retains superuser
control over any record.

**Shared helpers (DRY, Clean Architecture):**

- `parse_catalyst_form(form) -> dict` / `parse_membrane_form(form) -> dict`:
  pure parsing/validation (the ~10 `float(form[...])` fields), raises
  `ValidationError`. No DB I/O. Shared by admin and user routes.
- `assert_can_mutate(record, user) -> None`: raises domain `ForbiddenError`
  when a non-admin targets a record that isn't their own private item. Mapped to
  a friendly redirect (`?error=forbidden`).
- The name-collision lookup (needs DB) stays in the route/application layer, not
  the pure parser.

## Wizard ownership-awareness

The wizard currently loads catalysts/membranes **unfiltered** and resolves the
chosen item **by name only** — both break once names repeat per owner.

- **Dropdown query** (`wizard.py:447-459`): replace the unfiltered select with
  the shared visibility query builder, so step-2 dropdowns show system-by-tier +
  the user's own private items.
- **By-name resolution** (`wizard.py:671-701`): scope to the user's visible set —
  `WHERE name == X AND (is_system OR owner_id == user.id)`, take `.first()`.
- The resolved `_catalyst_db_data` / `_membrane_db_data` is snapshotted into
  `step2_inputs` before the worker runs, so the worker needs no change.
  **Verify** the worker does not independently re-query catalysts/membranes by
  name (risk item for the plan).

## Templates / UI

- `catalysts/index.html` & `membranes/index.html`: page is already paid-only, so
  **everyone gets a "New Catalyst" button** → `/catalysts/new` (private). Admin
  *additionally* sees **"New System Catalyst"** → `/admin/catalysts/new`.
- Per-row Actions gated by
  `can_edit = user.is_admin or (not row.is_system and row.owner_id == user.id)`.
- "Mine / System" indicator: reuse the existing "System" column + a Bootstrap
  badge (no new CSS).
- New user-facing form template reuses the field markup from
  `admin/catalyst_form.html` minus the admin-only controls.
- Browser-facing errors follow the CLAUDE.md rule: redirect with `?error=code`
  and render inline in the destination page — never raw JSON.
- All UI copy in English.

## Testing (TDD — failing tests first)

- **Unit:** `parse_*_form` validation; visibility query builder;
  `assert_can_mutate`; name-collision logic.
- **Integration:** create sets `owner_id`+`is_system=False`; user A cannot
  edit/delete user B's or a system item; per-owner duplicate names allowed;
  private name colliding with a system name rejected; CHECK constraint rejects
  inconsistent rows.
- **E2E http:** paid user creates & sees their catalyst; free user hits paywall;
  admin creates system → visible to all; wizard dropdown scoping.
- **Migration test:** backfill sets existing rows `is_system=True/owner NULL`;
  indexes + CHECK hold.

## Files touched (anticipated)

- `app/models/catalyst.py`, `app/models/membrane.py` — `owner_id`, constraints.
- `alembic/versions/*` — migration + backfill.
- `app/routers/catalysts.py`, `app/routers/membranes.py` — user CRUD + shared visibility.
- `app/routers/admin.py` — unchanged purpose (system items); verify still consistent.
- `app/routers/wizard.py` — ownership-aware dropdowns + by-name resolution.
- `app/services/` — `parse_*_form`, `assert_can_mutate`, visibility query builder.
- `app/templates/catalysts/index.html`, `membranes/index.html` — buttons + row actions.
- New user-facing form templates (catalyst/membrane).
- `tests/` — per the testing section.
