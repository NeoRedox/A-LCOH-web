# RLS Rollout Runbook — A_LCOH catalog privacy backstop

**Date:** 2026-05-25
**Branch:** feat/catalog-rls-backstop
**Migration head:** f3e4d5c6b7a8 (RLS policies on `catalysts` + `membranes`)
**Scope:** per-environment operator steps; do NOT skip the verification gates.

---

## Architecture recap

| Service | DB role | RLS behaviour |
|---------|---------|---------------|
| `lcoh-web` (uvicorn) | `lcoh_app` (non-owner) | Subject to RLS — sees only rows matching current user GUC |
| `lcoh-worker` (celery worker) | `lcoh` (owner) | Bypasses RLS — safe because worker uses pre-resolved data, never surfaces another user's rows |
| `lcoh-beat` (celery beat) | `lcoh` (owner) | Bypasses RLS — only schedules tasks |
| migrations (`alembic upgrade`) | `lcoh` (owner) via `LCOH_MIGRATION_DATABASE_URL` | Owner always bypasses RLS |

**Critical safety invariant:** `lcoh_app` must be `rolsuper=f, rolbypassrls=f`. If either flag is true, the RLS backstop is silently void. The rollout script prints this; verify before finishing.

---

## Pre-conditions (all environments)

- `scripts/provision_lcoh_app_role.sh` + `provision_lcoh_app_role.sql` are present (Task 1).
- RLS migration `f3e4d5c6b7a8` is in `alembic/versions/` (Task 2).
- `alembic/env.py` reads `LCOH_MIGRATION_DATABASE_URL` for the owner connection (Task 3).
- `docker-compose.dev.yml` already has `lcoh-web` wired to `lcoh_app` (Task 5 — this runbook).

---

## Environment: dev

### 1. Password

For dev the password is `lcoh_app` (non-secret, committed to compose). No secrets file needed.

### 2. Run the rollout script (from inside the web container or a host with psql + alembic)

```bash
docker exec -it devel_a_lcoh-lcoh-web-1 bash
# inside the container:
LCOH_APP_DB_PASSWORD=lcoh_app \
  ./scripts/rls_rollout.sh \
    postgresql://lcoh:lcoh@db-dev:5432/lcoh_dev \
    postgresql+asyncpg://lcoh:lcoh@db-dev:5432/lcoh_dev \
    postgresql://lcoh_app:lcoh_app@db-dev:5432/lcoh_dev
```

The script:
1. Calls `provision_lcoh_app_role.sh` → creates the role if absent, grants required privileges.
2. Runs `alembic upgrade head` as owner (via `LCOH_MIGRATION_DATABASE_URL`) → applies migration `f3e4d5c6b7a8`.
3. Prints and checks: `relrowsecurity=t` for both tables; `lcoh_app` `rolsuper=f, rolbypassrls=f`; `private_visible_without_context=0`.

### 3. Compose wiring (already done)

`docker-compose.dev.yml` `lcoh-web` already has:
- `LCOH_DATABASE_URL=postgresql+asyncpg://lcoh_app:lcoh_app@db-dev:5432/lcoh_dev`
- `LCOH_MIGRATION_DATABASE_URL=postgresql+asyncpg://lcoh:lcoh@db-dev:5432/lcoh_dev`

Worker and beat remain on owner `lcoh:lcoh`. No further edits needed for dev.

### 4. Recreate only the web container

```bash
docker compose -f /srv/docker/devel/a_lcoh/docker-compose.dev.yml \
  up -d --no-deps --force-recreate lcoh-web
docker compose -f /srv/docker/devel/a_lcoh/docker-compose.dev.yml \
  logs --tail=30 lcoh-web
```

Confirm it boots cleanly (no `OperationalError`, no `role "lcoh_app" does not exist`).

### 5. Browser smoke tests

1. Log in as **paid user A**. Create a private catalyst. Note its ID.
2. Log in as **paid user B**. Go to `/catalogs/catalysts` — confirm A's catalyst is absent. Go to the wizard step-2 dropdown — confirm A's catalyst is absent.
3. As **user B**, visit `/catalogs/catalysts/<A-catalyst-id>/edit` directly — confirm redirect with `?error=...` (not a 500).
4. Log in as **admin**. Go to `/catalogs/catalysts` — confirm all catalysts including A's are visible.

### 6. Critical safety check (rollout script prints this — review before signing off)

```
rolname   | rolsuper | rolbypassrls
----------+----------+-------------
lcoh_app  | f        | f
```

Both must be `f`. If either is `t`, the RLS backstop is void — drop and re-provision the role correctly.

---

## Environment: hml

### 1. Password

Choose a real password (do **not** reuse `lcoh_app`). Store it in:

```
/srv/docker/tenants/neoredox/hml/a_lcoh/secrets/lcoh_app.env
```

```bash
# lcoh_app.env (chmod 600, never commit)
LCOH_APP_DB_PASSWORD=<strong-random-password>
```

### 2. Run the rollout script

From the HML web container (which has `psql` + `alembic`):

```bash
docker exec -it <hml-web-container-name> bash
# inside:
source /run/secrets/lcoh_app.env   # or export LCOH_APP_DB_PASSWORD manually
LCOH_APP_DB_PASSWORD="$LCOH_APP_DB_PASSWORD" \
  ./scripts/rls_rollout.sh \
    postgresql://lcoh:<owner-pw>@db-hml:5432/lcoh_hml \
    postgresql+asyncpg://lcoh:<owner-pw>@db-hml:5432/lcoh_hml \
    postgresql://lcoh_app:<lcoh_app-pw>@db-hml:5432/lcoh_hml
```

### 3. Edit the HML compose

In `tenants/neoredox/hml/a_lcoh/docker-compose.yml`, for the **web service only**:

```yaml
environment:
  - LCOH_DATABASE_URL=postgresql+asyncpg://lcoh_app:<pw>@db-hml:5432/lcoh_hml
  - LCOH_MIGRATION_DATABASE_URL=postgresql+asyncpg://lcoh:<owner-pw>@db-hml:5432/lcoh_hml
  # worker + beat remain on lcoh (owner)
```

Do not expose the password in the compose file — use `env_file: secrets/lcoh_app.env` or Docker secrets.

### 4. Recreate only the web container (same pattern as dev)

### 5 + 6. Same smoke and safety checks as dev.

---

## Environment: prod

Same as hml with these differences:

- Use a **different**, stronger password from hml.
- Secrets file: `/srv/docker/tenants/neoredox/prod/a_lcoh/secrets/lcoh_app.env` (chmod 600, git-ignored).
- Compose: `tenants/neoredox/prod/a_lcoh/docker-compose.yml`.
- DB host/port per `ZEROTIER_MAP.json` for the neoredox prod network.
- Run the smoke with real production users (or a dedicated QA account) — do not use demo data.
- Confirm no smoke-test activity appears in Stripe live dashboard (it shouldn't — catalyst creation has no Stripe call).

---

## Rollback procedure

If the web container fails to start or smoke fails after the switch:

```bash
# 1. Revert web service LCOH_DATABASE_URL to owner (quick — no DB change needed)
# Edit docker-compose (or compose-env/lcoh.env for the relevant env):
#   LCOH_DATABASE_URL=postgresql+asyncpg://lcoh:<owner-pw>@<db-host>:<port>/<db-name>
# Remove LCOH_MIGRATION_DATABASE_URL (or leave it — harmless).

# 2. Recreate web container
docker compose -f <compose-file> up -d --no-deps --force-recreate <web-service>

# 3. Optionally drop RLS policies (dev only — safety.py blocks this on hml/prod):
#    LCOH_MIGRATION_DATABASE_URL=... alembic downgrade -1
#    ⚠️ DESTRUCTIVE — drops policies. Requires explicit confirmation per server CLAUDE.md.
```

The `lcoh_app` role can remain in the DB after rollback — it does no harm if the web service no longer connects as it.

---

## Notes on worker (owner bypass — by design)

The worker runs as `lcoh` (owner), which bypasses RLS. This is intentional:

- The worker processes LCOH compute jobs identified by `task_id`, not by user session.
- It reads pre-resolved scenario parameters and hardcoded candidate lists — it never performs a query that could expose another user's catalog rows to a user-facing response.
- If the worker ever gains a query that uses user-context filtering (e.g., resolving catalog items per user), it must either set the GUC itself or switch to a non-owner role with explicit RLS policy for workers.

This decision should be revisited if the worker's DB access patterns change significantly.
