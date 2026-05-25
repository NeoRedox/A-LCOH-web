# Catalog Privacy Backstop via Postgres Row-Level Security — Design

**Date:** 2026-05-25
**Status:** Approved (brainstorming)
**Builds on:** `docs/superpowers/specs/2026-05-25-private-catalysts-membranes-design.md` (the `owner_id` / `is_system` ownership model). Branch: `feat/catalog-rls-backstop` (off `feat/rest-api`).

## Problem

The private-catalysts/membranes feature added per-user private catalog items (`owner_id` set, `is_system=false`) alongside admin system items (`owner_id IS NULL`, `is_system=true`). The application layer scopes user-facing reads via `catalog_service.visible_clause` (system-by-tier OR own-private), and mutations via `assert_can_mutate`. This is correct today, but it is **enforced only in application code**: any present or future query that forgets to apply the scope can expose one user's private items to another. Two such queries already exist:

- `app/routers/wizard.py` steps-5/6 block: an unscoped `select(Membrane)` into `ctx["membranes"]`. Currently *dead* (no step-5/6 template renders it; the optimization modal uses hardcoded candidates), so not a live leak — but a latent one.
- `app/services/optimization_report_service.py`: `select(Membrane.name, ...).where(Membrane.name.in_(membrane_names))`. Currently safe only because optimization candidates are hardcoded *system* names and private items cannot shadow system names.

We want a **robust, structural** barrier so cross-user private exposure is impossible **by construction**, not by remembering to scope every query.

## Goal

Enforce the catalog **privacy/ownership** invariant at the **database layer** via Postgres Row-Level Security (RLS), as a defense-in-depth backstop beneath the existing application-layer scoping. A row of `catalysts`/`membranes` is visible/mutable to a connection iff:

```
is_system  OR  owner_id = <current app user>  OR  <admin, non-simulating>  OR  <trusted owner-role connection>
```

Non-goals:
- **Tier-gating stays in the application layer** (`visible_clause`). Which *system* items a free vs paid user sees is a product/upsell rule, not a privacy boundary; encoding dynamic tier ranks in a policy is brittle. RLS only enforces the cross-user privacy boundary.
- No change to the ownership data model (CHECK, partial unique indexes, `owner_id`) — that already exists.

## Design

### 1. Two-role model

| Role | Owns tables? | Subject to RLS? | Used by |
|---|---|---|---|
| `lcoh` (existing owner) | yes | **no** (owner bypass; RLS `ENABLE`, not `FORCE`) | migrations, seeds, worker/beat |
| `lcoh_app` (new, LOGIN, non-owner) | no | **yes** | web container (request handling) only |

`lcoh_app` receives `GRANT SELECT, INSERT, UPDATE, DELETE` on the application tables (at minimum `catalysts`, `membranes`, plus every other table the web app reads/writes — to be enumerated in the plan; the simplest correct grant is on all tables in `public`, with RLS policies only on `catalysts`/`membranes`). Because `lcoh_app` is **not** the table owner and we use `ENABLE ROW LEVEL SECURITY` (not `FORCE`), only `lcoh_app` is subject to the policies; `lcoh` (owner) continues to bypass them.

**Role provisioning is an operator step, per environment** (dev/hml/prod are separate Postgres instances). A self-contained script (per the project's "embed verification in scripts the user runs" convention) creates the role with a password sourced from env/secrets (never hardcoded) and applies the GRANTs. The Alembic migration handles the schema-level objects (`ENABLE RLS`, `CREATE POLICY`); GRANTs may live in either the script or the migration (plan decides), but the role must exist before grants/policies referencing it are applied.

### 2. Per-request identity propagation (GUCs)

The web role establishes a transaction-scoped context on each request via `set_config(name, value, is_local => true)` (equivalent to `SET LOCAL`; auto-resets at COMMIT/ROLLBACK, safe with connection pooling):

- `app.user_id` — current user's UUID, or `''` when anonymous.
- `app.is_admin` — `'true'` **iff `user.is_admin`** (the user's REAL admin status, independent of tier simulation).

  **Correction (final review):** the original spec said `user.is_admin AND NOT is_simulating`. This was wrong: (a) admin WRITE routes (`/admin/catalysts/save`, `/admin/membranes/save`, `/delete`, `delete_tier`) must keep working while an admin is previewing a lower tier, and (b) the tier-preview scoping for READS is enforced by the app-layer `visible_select`, not by RLS — so making RLS permissive for a real admin does not break the preview and does not leak (admins are authorized to see/manage all).

**Integration point:** `app/db.py:get_db` becomes RLS-aware. It reads the already-resolved identity from `request.state` (the billing middleware in `app/main.py` runs before route dependencies and resolves the user / simulation state) and issues the two `set_config(...)` statements on the session before yielding it. If no identity is present, `app.user_id` is `''` → the policy returns only `is_system` rows. **Failure mode is fail-closed** (missing context hides private rows; it never opens a leak).

`get_db` must gain access to `request.state` (e.g., `Request` parameter). The plan verifies the middleware populates a stable user-id on `request.state` (adding it if needed) and that ordering guarantees it is set before the first query of any catalog-touching route.

### 3. The policies (on `catalysts` and `membranes`, identical shape)

```sql
ALTER TABLE catalysts ENABLE ROW LEVEL SECURITY;  -- not FORCE: owner bypasses

CREATE POLICY catalysts_select ON catalysts FOR SELECT
  USING (
    current_setting('app.is_admin', true)::boolean IS TRUE
    OR is_system
    OR owner_id = nullif(current_setting('app.user_id', true), '')::uuid
  );

-- Writes: non-admin may only create/modify/delete their own non-system rows; admin anything.
CREATE POLICY catalysts_modify ON catalysts FOR ALL
  USING (
    current_setting('app.is_admin', true)::boolean IS TRUE
    OR (NOT is_system AND owner_id = nullif(current_setting('app.user_id', true), '')::uuid)
  )
  WITH CHECK (
    current_setting('app.is_admin', true)::boolean IS TRUE
    OR (NOT is_system AND owner_id = nullif(current_setting('app.user_id', true), '')::uuid)
  );
```

(Exact policy split — one `FOR ALL` vs separate SELECT/INSERT/UPDATE/DELETE — is a plan detail; the SELECT policy and the write USING/WITH CHECK semantics above are the contract.) `current_setting(name, true)` uses `missing_ok=true` so an unset GUC yields NULL rather than erroring; `nullif(...,'')::uuid` keeps an empty string from becoming a cast error and makes the ownership arm fail-closed. The write policies **duplicate `assert_can_mutate` at the DB layer** — intentional defense-in-depth.

Note: system items (`is_system=true`, `owner_id IS NULL`) are visible to everyone via the `is_system` arm; the existing app-layer `visible_clause` still applies tier-gating on top.

### 4. Connection wiring

- **Compose (dev/hml/prod):** the **web** service's `LCOH_DATABASE_URL` switches to `lcoh_app`; **worker** and **beat** keep `lcoh` (owner → bypass). The optimization report path (`optimization_report_service`) runs in the **web** context, so its `Membrane.name.in_(...)` query becomes RLS-filtered automatically — the latent risk closes itself with no code change there.
- **Migrations:** Alembic must run as the owner. Add `LCOH_MIGRATION_DATABASE_URL` (owner credentials); `alembic/env.py` prefers it and falls back to `database_url` when unset. This lets `alembic upgrade` run from the web container even though the runtime app connects as `lcoh_app`. The test-runner already connects as `lcoh_test` (owner of db-test tables), so its migrations are unaffected.

### 5. Testing strategy

- **Existing suite stays green, untouched.** The test-runner connects as `lcoh_test`, the **owner** of db-test tables, which bypasses RLS (ENABLE, not FORCE). All 777 current tests run exactly as before.
- **RLS is verified by new, dedicated tests** that open a separate engine/session connected as a non-owner `lcoh_app` role (created in db-test by the same provisioning script) and set the GUCs explicitly. Assertions:
  - user context (`app.user_id = A`, `is_admin=false`): sees `is_system` + own; does **not** see user B's private rows.
  - admin context (`is_admin=true`): sees all (incl. others' private).
  - no context (`app.user_id=''`): sees only `is_system`.
  - write policies: a user context cannot INSERT a row with another owner / `is_system=true`, cannot UPDATE/DELETE another user's row (RLS raises / affects zero rows).
  - EFTDD layer: security/isolation (§3.8).
- **App-layer cleanup (in the same change):** remove the dead unscoped `select(Membrane)` at `wizard.py` steps-5/6 (the list is never rendered); consolidate the thrice-duplicated "admin-bypass + allowed_slugs + visible_clause" pattern (`catalysts_page`, `membranes_page`, `wizard.view_step` step-2) into a single `catalog_service` helper (debt flagged by the feature's final review).

### 6. Risks & mitigations

- **Forgetting the GUC on a web path** → policy degrades to "system-only" for that request. Fails **closed**; no leak. (A surprised user seeing fewer items is the worst case, and is unlikely because `get_db` sets it centrally.)
- **Worker runs as owner (bypass RLS)** → acceptable: trusted server-side compute. Documented invariant: the worker must never emit another user's catalog data to a user-facing surface. (It currently consumes pre-resolved `_catalyst_db_data`/`_membrane_db_data` and hardcoded candidates, so it does not.)
- **Role not provisioned in an environment** → the web container cannot connect → caught at deploy/startup, not in production traffic.
- **Connection pooling** → `set_config(..., is_local=>true)` is transaction-scoped, so no leakage of one request's context into another's reused connection.
- **`lcoh_app` grants drift** (new tables added later without granting `lcoh_app`) → web errors on those tables; caught in dev/CI. Mitigation: grant on all `public` tables in the provisioning script, or add a startup/CI check.

## Self-Review

- **Placeholders:** none. Open plan-level details are explicitly marked as "plan decides" (policy split granularity; exact GRANT breadth; whether GRANTs live in script vs migration) — these are implementation choices, not unresolved requirements.
- **Internal consistency:** RLS enforces privacy only; tier-gating stays app-layer (§Goal, §3). Owner bypass (ENABLE not FORCE) is the single mechanism that both protects the existing test suite (§5) and frees migrations/worker (§1, §4) — consistent throughout.
- **Scope:** single cohesive change (one migration + role provisioning + connection wiring + `get_db` GUC + cleanup + RLS tests). Fits one implementation plan.
- **Ambiguity:** "trusted bypass" is concretely the owner role `lcoh`, not a GUC flag (two-role decision). "admin sees all" is concretely `is_admin` (real admin authority, independent of simulation — see §2 Correction). Both made explicit.
