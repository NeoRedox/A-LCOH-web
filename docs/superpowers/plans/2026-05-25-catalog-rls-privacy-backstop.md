# Catalog Privacy Backstop via Postgres RLS — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a database-layer Row-Level Security backstop so a user can never see or mutate another user's private catalyst/membrane, regardless of how a query is written — beneath the existing application-layer scoping.

**Architecture:** Two Postgres roles — the existing owner `lcoh` (used by migrations/seeds/worker, bypasses RLS) and a new non-owner `lcoh_app` (used by the web container, subject to RLS). RLS policies on `catalysts`/`membranes` key off two transaction-scoped GUCs (`app.user_id`, `app.is_admin`) that the web request sets via `get_db`. Tier-gating stays in the app layer; RLS enforces only the cross-user privacy boundary.

**Tech Stack:** PostgreSQL 16 RLS, SQLAlchemy async (asyncpg), Alembic, FastAPI, pytest. Spec: `docs/superpowers/specs/2026-05-25-catalog-rls-privacy-backstop-design.md`.

**Conventions (read before starting):**
- Run tests/migrations ONLY via the test-runner compose service (db-test), never `lcoh-web-1` (db-dev). See `project_alcoh_test_runner` memory.
- Every function gets cyclomatic + algorithmic complexity header comments. Strict typing. No hardcoded secrets (the `lcoh_app` password comes from `$LCOH_APP_DB_PASSWORD`). Browser-facing errors are 303 redirects. UI copy English; comments/commits Spanish OK.
- Alembic head is `a7b8c9d0e1f2` (verify: `docker compose -f docker-compose.dev.yml --profile test run --rm test-runner alembic heads`). Use it as `down_revision`.
- **Failure mode must be fail-closed:** unset/empty `app.user_id` ⇒ policy returns only `is_system` rows. Never let a missing context widen visibility.

---

## File Structure

**Create:**
- `scripts/provision_lcoh_app_role.sql` — idempotent role creation + GRANTs + default privileges (run by operator, per environment, as a DB superuser/owner).
- `scripts/provision_lcoh_app_role.sh` — wrapper that reads `$LCOH_APP_DB_PASSWORD` and a target DSN and applies the `.sql` via `psql`.
- `alembic/versions/<rev>_catalog_rls.py` — `ENABLE ROW LEVEL SECURITY` + policies on `catalysts`/`membranes`.
- `tests/security/test_catalog_rls.py` — policy behavior via a non-owner `lcoh_app` connection.
- `tests/security/test_rls_guc_propagation.py` — `get_db` applies the GUCs on every transaction.
- `docs/superpowers/runbooks/2026-05-25-rls-rollout.md` — operator rollout steps for dev/hml/prod.

**Modify:**
- `app/config.py` — add `migration_database_url` + `app_database_url` (test helper) settings.
- `alembic/env.py` — prefer `LCOH_MIGRATION_DATABASE_URL`.
- `app/db.py` — RLS-aware `get_db` + `after_begin` event listener that applies the GUCs.
- `app/main.py` — middleware stores `request.state.user_id` and `request.state.rls_is_admin`.
- `app/routers/wizard.py` — remove the dead unscoped steps-5/6 `select(Membrane)`.
- `app/services/catalog_service.py` — add `visible_select(model, *, user, request, db)` helper (consolidates the thrice-duplicated admin-bypass + allowed_slugs + visible_clause pattern).
- `app/routers/catalysts.py`, `app/routers/membranes.py`, `app/routers/wizard.py` — use the new helper.
- `docker-compose.dev.yml` — web→`lcoh_app`, add `LCOH_MIGRATION_DATABASE_URL` to web, add `LCOH_APP_DATABASE_URL` to test-runner, add `LCOH_APP_DB_PASSWORD`.

---

## Task 1: Provision the `lcoh_app` role (script) and apply to db-test

**Files:**
- Create: `scripts/provision_lcoh_app_role.sql`, `scripts/provision_lcoh_app_role.sh`

- [ ] **Step 1: Write the idempotent SQL**

Create `scripts/provision_lcoh_app_role.sql` (uses a psql variable `:'app_password'` so no secret is hardcoded):

```sql
-- Idempotent provisioning of the non-owner application role lcoh_app.
-- Subject to RLS (it does NOT own the tables). Run as the DB owner/superuser.
-- Usage: psql -v app_password="'<pw>'" -f provision_lcoh_app_role.sql <dsn>
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lcoh_app') THEN
        EXECUTE format('CREATE ROLE lcoh_app LOGIN PASSWORD %L', current_setting('myvars.app_password'));
    ELSE
        EXECUTE format('ALTER ROLE lcoh_app PASSWORD %L', current_setting('myvars.app_password'));
    END IF;
END
$$;

-- Schema + table privileges (broad on purpose: the web app touches many tables;
-- RLS policies — added by the migration — restrict only catalysts/membranes).
GRANT USAGE ON SCHEMA public TO lcoh_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO lcoh_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO lcoh_app;
-- Future tables/sequences created by the owner are auto-granted to lcoh_app.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO lcoh_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO lcoh_app;
```

Note: `current_setting('myvars.app_password')` is set by the wrapper via `-c "SET myvars.app_password = '...'"`; this keeps the password out of the file. (psql `-v` interpolation is an acceptable alternative — the wrapper in Step 2 uses the `SET` form.)

- [ ] **Step 2: Write the wrapper**

Create `scripts/provision_lcoh_app_role.sh`:

```bash
#!/usr/bin/env bash
# Provision the lcoh_app role on a target database.
# Requires: $LCOH_APP_DB_PASSWORD set; argument = owner DSN (e.g. for psql).
# Example (db-test, from the host):
#   LCOH_APP_DB_PASSWORD=lcoh_app \
#   ./scripts/provision_lcoh_app_role.sh "postgresql://lcoh_test:lcoh_test@<host>:<port>/lcoh_test"
set -euo pipefail

if [[ -z "${LCOH_APP_DB_PASSWORD:-}" ]]; then
    echo "ERROR: LCOH_APP_DB_PASSWORD must be set" >&2
    exit 1
fi
DSN="${1:?Usage: provision_lcoh_app_role.sh <owner-dsn>}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

psql "$DSN" \
    -v ON_ERROR_STOP=1 \
    -c "SET myvars.app_password = '${LCOH_APP_DB_PASSWORD}';" \
    -f "${HERE}/provision_lcoh_app_role.sql"

echo "OK: lcoh_app provisioned on ${DSN%%\?*}"
```

`chmod +x scripts/provision_lcoh_app_role.sh`.

- [ ] **Step 3: Apply to db-test and verify lcoh_app can connect but (pre-RLS) sees all rows**

The db-test container is `devel_a_lcoh-db-test-1`. Run the SQL inside it (psql is present in the postgres image):

```bash
docker exec -e PGPASSWORD=lcoh_test -e APP_PW=lcoh_app devel_a_lcoh-db-test-1 \
  psql -U lcoh_test -d lcoh_test -v ON_ERROR_STOP=1 \
  -c "SET myvars.app_password = '$(printf %s "$APP_PW")';" \
  -f - < scripts/provision_lcoh_app_role.sql
```
(If the heredoc/`-f -` form is awkward in your shell, `docker cp scripts/provision_lcoh_app_role.sql devel_a_lcoh-db-test-1:/tmp/ ` then `psql ... -f /tmp/provision_lcoh_app_role.sql`.)

Verify the role works and currently (no RLS yet) sees rows:
```bash
docker exec -e PGPASSWORD=lcoh_app devel_a_lcoh-db-test-1 \
  psql -U lcoh_app -d lcoh_test -c "SELECT count(*) FROM catalysts;"
```
Expected: a count (role can read; RLS not yet enabled).

- [ ] **Step 4: Commit**

```bash
git add scripts/provision_lcoh_app_role.sql scripts/provision_lcoh_app_role.sh
git commit -m "chore(rls): script de provisión del rol lcoh_app (no-owner, sujeto a RLS)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 2: RLS migration + policy behavior test (TDD)

**Files:**
- Create: `alembic/versions/<rev>_catalog_rls.py`, `tests/security/test_catalog_rls.py`
- Modify: `docker-compose.dev.yml` (add `LCOH_APP_DATABASE_URL` to the test-runner env so tests can open a non-owner connection)

- [ ] **Step 1: Give the test-runner an lcoh_app DSN**

In `docker-compose.dev.yml`, in the `test-runner` service `environment:` list, add (next to `LCOH_DATABASE_URL`):
```yaml
      - LCOH_APP_DATABASE_URL=postgresql+asyncpg://lcoh_app:lcoh_app@db-test:5432/lcoh_test
```
Leave `LCOH_DATABASE_URL` (owner `lcoh_test`) unchanged — the suite still runs as owner.

- [ ] **Step 2: Write the failing RLS test**

Create `tests/security/test_catalog_rls.py`. It seeds rows via the **owner** session (the standard `db_session`) and reads them back over a **non-owner** `lcoh_app` engine with GUCs set. Pre-migration this fails because lcoh_app sees everything.

```python
"""Security: Postgres RLS isolates private catalog items across users.

Seeds via the owner connection; reads via a non-owner lcoh_app connection
with app.user_id / app.is_admin GUCs set, asserting the policy.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.catalyst import Catalyst
from app.models.user import User

pytestmark = pytest.mark.security

_APP_URL = os.environ.get("LCOH_APP_DATABASE_URL", "")


@pytest.fixture
async def owner_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as s:
        yield s
        await s.rollback()
    await engine.dispose()


async def _seed(owner_session) -> tuple[uuid.UUID, uuid.UUID, str]:
    """Create users A,B + a system row + A-private + B-private. Returns (A_id, B_id, tag)."""
    tag = uuid.uuid4().hex[:8]
    a = User(email=f"a-{tag}@t.local", password_hash="x" * 60, is_active=True, is_admin=False)
    b = User(email=f"b-{tag}@t.local", password_hash="x" * 60, is_active=True, is_admin=False)
    owner_session.add_all([a, b])
    await owner_session.flush()

    def _cat(name, owner_id, is_system):
        return Catalyst(name=name, exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                        initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                        exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                        shutdown_degradation_factor=0.99, owner_id=owner_id, is_system=is_system)
    owner_session.add_all([
        _cat(f"sys-{tag}", None, True),
        _cat(f"mine-{tag}", a.id, False),
        _cat(f"theirs-{tag}", b.id, False),
    ])
    await owner_session.commit()  # committed so the separate lcoh_app connection sees them
    return a.id, b.id, tag


async def _names_visible_as(app_url: str, *, user_id: str, is_admin: str, tag: str) -> set[str]:
    engine = create_async_engine(app_url, echo=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT set_config('app.user_id', :u, true), set_config('app.is_admin', :a, true)"),
                {"u": user_id, "a": is_admin},
            )
            rows = (await conn.execute(
                text("SELECT name FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"}
            )).scalars().all()
        return set(rows)
    finally:
        await engine.dispose()


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_user_sees_system_and_own_not_others(owner_session) -> None:
    a_id, b_id, tag = await _seed(owner_session)
    try:
        names = await _names_visible_as(_APP_URL, user_id=str(a_id), is_admin="false", tag=tag)
        assert f"sys-{tag}" in names
        assert f"mine-{tag}" in names
        assert f"theirs-{tag}" not in names  # RLS hides user B's private row
    finally:
        await owner_session.execute(text("DELETE FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"})
        await owner_session.commit()


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_admin_flag_sees_all(owner_session) -> None:
    a_id, b_id, tag = await _seed(owner_session)
    try:
        names = await _names_visible_as(_APP_URL, user_id=str(a_id), is_admin="true", tag=tag)
        assert {f"sys-{tag}", f"mine-{tag}", f"theirs-{tag}"} <= names
    finally:
        await owner_session.execute(text("DELETE FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"})
        await owner_session.commit()


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_no_context_sees_only_system(owner_session) -> None:
    a_id, b_id, tag = await _seed(owner_session)
    try:
        names = await _names_visible_as(_APP_URL, user_id="", is_admin="false", tag=tag)
        assert names == {f"sys-{tag}"}  # fail-closed
    finally:
        await owner_session.execute(text("DELETE FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"})
        await owner_session.commit()
```

- [ ] **Step 3: Run it; verify it fails**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/security/test_catalog_rls.py -v
```
Expected: `test_user_sees_system_and_own_not_others` and `test_no_context_sees_only_system` FAIL (lcoh_app sees all three rows — no RLS yet). `test_admin_flag_sees_all` may pass coincidentally.

- [ ] **Step 4: Write the migration**

Create `alembic/versions/<rev>_catalog_rls.py` (fresh 12-char revision id; verify unused). `down_revision = "a7b8c9d0e1f2"`:

```python
"""enable RLS + ownership policies on catalysts/membranes

Revision ID: <rev>
Revises: a7b8c9d0e1f2
Create Date: 2026-05-25 00:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "<rev>"
down_revision: Union[str, None] = "a7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SELECT_USING = (
    "current_setting('app.is_admin', true)::boolean IS TRUE "
    "OR is_system "
    "OR owner_id = nullif(current_setting('app.user_id', true), '')::uuid"
)
_WRITE_PRED = (
    "current_setting('app.is_admin', true)::boolean IS TRUE "
    "OR (NOT is_system AND owner_id = nullif(current_setting('app.user_id', true), '')::uuid)"
)


def _enable(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    # NOTE: NOT 'FORCE' — the owner role (lcoh) must keep bypassing RLS so that
    # migrations, seeds, the worker, and the owner-connected test suite are unaffected.
    op.execute(f"CREATE POLICY {table}_rls_select ON {table} FOR SELECT USING ({_SELECT_USING})")
    op.execute(
        f"CREATE POLICY {table}_rls_modify ON {table} FOR ALL "
        f"USING ({_WRITE_PRED}) WITH CHECK ({_WRITE_PRED})"
    )


def _disable(table: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS {table}_rls_modify ON {table}")
    op.execute(f"DROP POLICY IF EXISTS {table}_rls_select ON {table}")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")


def upgrade() -> None:
    _enable("catalysts")
    _enable("membranes")


def downgrade() -> None:
    _disable("membranes")
    _disable("catalysts")
```

- [ ] **Step 5: Apply to db-test and re-run the test**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner alembic upgrade head
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/security/test_catalog_rls.py -v
```
Expected: all 3 PASS (lcoh_app now obeys the policy; owner-seeded rows are filtered for the non-owner reader).

- [ ] **Step 6: Confirm the owner still bypasses (existing suite unaffected)**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/integration/test_catalog_ownership.py tests/integration/test_catalyst_user_crud.py -q
```
Expected: PASS (these run as owner `lcoh_test`, bypassing RLS).

- [ ] **Step 7: Commit**

```bash
git add alembic/versions/*_catalog_rls.py tests/security/test_catalog_rls.py docker-compose.dev.yml
git commit -m "feat(rls): policies de privacidad en catalysts/membranes + test de aislamiento

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 3: Alembic uses an owner migration URL

**Files:**
- Modify: `app/config.py`, `alembic/env.py`
- Test: `tests/test_config.py` (extend)

- [ ] **Step 1: Write the failing config test**

Append to `tests/test_config.py`:

```python
def test_migration_database_url_falls_back_to_database_url(monkeypatch) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    from app.config import Settings
    monkeypatch.delenv("LCOH_MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("LCOH_DATABASE_URL", "postgresql+asyncpg://x:y@h/db")
    s = Settings()
    assert s.migration_database_url == s.database_url


def test_migration_database_url_prefers_env(monkeypatch) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    from app.config import Settings
    monkeypatch.setenv("LCOH_DATABASE_URL", "postgresql+asyncpg://app:app@h/db")
    monkeypatch.setenv("LCOH_MIGRATION_DATABASE_URL", "postgresql+asyncpg://owner:owner@h/db")
    s = Settings()
    assert "owner" in s.migration_database_url
```

- [ ] **Step 2: Run it; verify it fails**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/test_config.py -k migration_database_url -v
```
Expected: AttributeError (`migration_database_url` missing).

- [ ] **Step 3: Add the setting**

In `app/config.py`, in the `Settings` dataclass add a field after `database_url`:

```python
    migration_database_url: str = field(
        default_factory=lambda: os.environ.get(
            "LCOH_MIGRATION_DATABASE_URL",
            os.environ.get(
                "LCOH_DATABASE_URL",
                "postgresql+asyncpg://lcoh_user:lcoh_pass@db_postgres:5432/lcoh_db",
            ),
        )
    )
```

- [ ] **Step 4: Point alembic at it**

In `alembic/env.py`, change the URL override line (currently `config.set_main_option("sqlalchemy.url", settings.database_url)`) to:

```python
config.set_main_option("sqlalchemy.url", settings.migration_database_url)
```

- [ ] **Step 5: Run + commit**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/test_config.py -k migration_database_url -v
# sanity: migrations still resolve (test-runner has no LCOH_MIGRATION_DATABASE_URL → falls back to lcoh_test, the owner)
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner alembic current
git add app/config.py alembic/env.py tests/test_config.py
git commit -m "feat(rls): alembic usa LCOH_MIGRATION_DATABASE_URL (owner) con fallback

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 4: RLS-aware `get_db` + middleware identity

**Files:**
- Modify: `app/db.py`, `app/main.py`
- Test: `tests/security/test_rls_guc_propagation.py`

- [ ] **Step 1: Write the failing propagation test**

Create `tests/security/test_rls_guc_propagation.py`. It drives `get_db` with a fake `Request` carrying `state.user_id`/`state.rls_is_admin`, then asserts the GUCs are set on the yielded session AND survive a commit (proving the `after_begin` listener re-applies them).

```python
"""Security: get_db applies app.user_id / app.is_admin on every transaction.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.db import get_db

pytestmark = pytest.mark.security


def _fake_request(user_id: str | None, is_admin: bool):
    return SimpleNamespace(state=SimpleNamespace(user_id=user_id, rls_is_admin=is_admin))


async def _guc(session) -> tuple[str, str]:
    row = (await session.execute(
        text("SELECT current_setting('app.user_id', true), current_setting('app.is_admin', true)")
    )).one()
    return row[0], row[1]


async def test_get_db_sets_guc_and_survives_commit() -> None:
    uid = str(uuid.uuid4())
    gen = get_db(_fake_request(uid, False))  # async generator
    session = await gen.__anext__()
    try:
        assert await _guc(session) == (uid, "false")
        await session.commit()                      # new transaction afterwards
        assert await _guc(session) == (uid, "false")  # listener re-applied it
    finally:
        await gen.aclose()


async def test_get_db_anonymous_sets_empty_user() -> None:
    gen = get_db(_fake_request(None, False))
    session = await gen.__anext__()
    try:
        uid, adm = await _guc(session)
        assert uid == "" and adm == "false"
    finally:
        await gen.aclose()
```

- [ ] **Step 2: Run it; verify it fails**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/security/test_rls_guc_propagation.py -v
```
Expected: FAIL — `get_db` takes no `request` arg yet / GUC empty after commit.

- [ ] **Step 3: Make `get_db` RLS-aware with an `after_begin` listener**

Replace the body of `app/db.py` below the engine/factory definitions with:

```python
from typing import Optional

from fastapi import Request
from sqlalchemy import event, text
from sqlalchemy.orm import Session as _SyncSession


# Applies the per-request RLS context at the start of EVERY transaction on a
# session that carries it (set in session.info["rls"]). SET LOCAL is
# transaction-scoped, so it auto-resets and never leaks across pooled
# connections. Sessions without the key (owner-connected: tests, worker,
# migrations) are untouched.
# Cyclomatic complexity: 2
# Algorithmic complexity: O(1)
@event.listens_for(_SyncSession, "after_begin")
def _apply_rls_context(session, transaction, connection) -> None:
    ctx: Optional[dict[str, str]] = session.info.get("rls")
    if ctx is None:
        return
    connection.exec_driver_sql(
        "SELECT set_config('app.user_id', %s, true), set_config('app.is_admin', %s, true)",
        (ctx["user_id"], ctx["is_admin"]),
    )


async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield a DB session scoped to the current user via RLS GUCs.

    Stores the request's identity in session.info; the after_begin listener
    applies it on every transaction. Anonymous → empty user_id → policy
    returns only system rows (fail-closed).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    user_id = getattr(request.state, "user_id", None) or ""
    is_admin = "true" if getattr(request.state, "rls_is_admin", False) else "false"
    async with async_session_factory() as session:
        session.info["rls"] = {"user_id": str(user_id), "is_admin": is_admin}
        try:
            yield session
        finally:
            await session.close()
```

Keep the existing imports (`AsyncGenerator`, `AsyncSession`, `async_sessionmaker`, `create_async_engine`, `get_settings`) and the `engine`/`async_session_factory` definitions. Add the new imports at top.

NOTE on `exec_driver_sql` paramstyle: the asyncpg dialect uses `%s` positional formatting through `exec_driver_sql`. If execution errors on paramstyle, switch to `connection.execute(text("SELECT set_config('app.user_id', :u, true), set_config('app.is_admin', :a, true)"), {"u": ctx["user_id"], "a": ctx["is_admin"]})` — verify with the Step 4 test.

- [ ] **Step 4: Run the propagation test**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/security/test_rls_guc_propagation.py -v
```
Expected: PASS (both). (This runs as owner, but the GUC is still set and readable via `current_setting`; the listener firing on commit is what the second assertion proves.)

- [ ] **Step 5: Populate identity in the middleware**

In `app/main.py`, in `inject_sidebar_context`, after the three existing `request.state.*` defaults add:

```python
    request.state.user_id = None
    request.state.rls_is_admin = False
```

After `user_id = _uuid.UUID(user_id_str)` (inside the try), add:
```python
        request.state.user_id = user_id_str
```

In the admin branch, set the admin flag ONLY when not simulating. Concretely: right before `request.state.active_tier = await get_user_active_tier(db, user_id)` (the non-simulating tail), add inside the `if user_row and user_row.is_admin:` block (after the `simulated_slug` handling that early-returns when simulating):
```python
                request.state.rls_is_admin = True
```
Place it so it runs only when the admin is NOT simulating (the simulating path already `return`s earlier with `rls_is_admin` left False). Update the function's cyclomatic-complexity header (it gains no new branches — the assignments are unconditional within existing branches; verify and keep accurate).

- [ ] **Step 6: Run the full suite (still owner → unaffected) + commit**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest --ignore=tests/e2e/browser -p no:cacheprovider -q
```
Expected: all pass (777 + the new security tests). Note: existing route integration tests still pass because the test app uses the owner connection (bypass); `get_db` now requires a `Request`, which FastAPI injects in real requests and which the existing tests already provide via dependency overrides yielding their own session (those overrides replace `get_db` entirely, so the new signature does not affect them — verify none call `get_db` directly without a request).

```bash
git add app/db.py app/main.py tests/security/test_rls_guc_propagation.py
git commit -m "feat(rls): get_db setea app.user_id/app.is_admin por transacción (listener after_begin)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 5: Connection wiring (compose) + operator runbook

**Files:**
- Modify: `docker-compose.dev.yml`
- Create: `docs/superpowers/runbooks/2026-05-25-rls-rollout.md`

- [ ] **Step 1: Wire the dev compose**

In `docker-compose.dev.yml`:
- The **web** service (`lcoh-web`, the one serving HTTP): change `LCOH_DATABASE_URL` to `postgresql+asyncpg://lcoh_app:lcoh_app@db-dev:5432/lcoh_dev` and ADD `LCOH_MIGRATION_DATABASE_URL=postgresql+asyncpg://lcoh:lcoh@db-dev:5432/lcoh_dev`. Add `LCOH_APP_DB_PASSWORD=lcoh_app` if the entrypoint provisions the role (otherwise it's an operator step — see runbook).
- The **worker** and **beat** services: leave `LCOH_DATABASE_URL` as `lcoh` (owner → bypass).
- (test-runner already updated in Task 2.)

Identify the web service precisely (it has the HTTP port / uvicorn command) vs worker/beat (celery commands) before editing.

- [ ] **Step 2: Provision lcoh_app on db-dev**

```bash
LCOH_APP_DB_PASSWORD=lcoh_app ./scripts/provision_lcoh_app_role.sh \
  "postgresql://lcoh:lcoh@<db-dev-host>:<port>/lcoh_dev"
```
(Or `docker exec` the SQL into `devel_a_lcoh-db-dev-1` as in Task 1 Step 3.) Then apply the migration to db-dev as owner:
```bash
docker compose -f docker-compose.dev.yml run --rm -e LCOH_DATABASE_URL=postgresql+asyncpg://lcoh:lcoh@db-dev:5432/lcoh_dev lcoh-web alembic upgrade head
```
(Or rely on `LCOH_MIGRATION_DATABASE_URL` once set so the web container's normal `alembic upgrade` uses the owner.)

- [ ] **Step 3: Restart web; smoke-verify**

Recreate the web container and confirm it boots (connects as lcoh_app) and a paid user sees their own + system catalysts but not another user's private one. Manual smoke (browser) per the runbook.

- [ ] **Step 4: Write the operator runbook**

Create `docs/superpowers/runbooks/2026-05-25-rls-rollout.md` documenting, per environment (dev/hml/prod):
1. Set `LCOH_APP_DB_PASSWORD` (secret) and run `provision_lcoh_app_role.sh` against the env's DB as owner.
2. Set the env's web `LCOH_DATABASE_URL`→`lcoh_app`, add `LCOH_MIGRATION_DATABASE_URL`→owner; keep worker/beat as owner. (For hml/prod these live under `tenants/neoredox/{hml,prod}/a_lcoh/`.)
3. Run `alembic upgrade head` as owner.
4. Restart web; smoke-check cross-user isolation.
5. Rollback: `alembic downgrade -1` (drops policies; dev-only per safety.py) + revert compose.

- [ ] **Step 5: Commit**

```bash
git add docker-compose.dev.yml docs/superpowers/runbooks/2026-05-25-rls-rollout.md
git commit -m "chore(rls): cablea web→lcoh_app en dev + runbook de rollout por entorno

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 6: App-layer cleanup (dead query + helper consolidation)

**Files:**
- Modify: `app/routers/wizard.py`, `app/services/catalog_service.py`, `app/routers/catalysts.py`, `app/routers/membranes.py`
- Test: `tests/unit/test_catalog_service.py` (extend)

- [ ] **Step 1: Remove the dead steps-5/6 membrane query**

In `app/routers/wizard.py`, the `if step_number in (5, 6):` block loads `ctx["membranes"]` from an unscoped `select(Membrane)`. No step-5/6 template renders `membranes` (the optimization modal uses hardcoded candidates). Delete the `mem_rows = (await db.execute(sa_select(MembraneModel).order_by(...))).scalars().all()` line and the `ctx["membranes"] = mem_rows` assignment in THAT block only (keep the tier-cap logic that follows). Leave the step-2 block untouched.

- [ ] **Step 2: Add the consolidated visibility helper (failing unit test first)**

Append to `tests/unit/test_catalog_service.py`:

```python
def test_visible_select_admin_bypass_returns_unfiltered() -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    import uuid as _uuid
    from types import SimpleNamespace
    from app.models.catalyst import Catalyst
    user = SimpleNamespace(id=_uuid.uuid4(), is_admin=True)
    request = SimpleNamespace(state=SimpleNamespace(is_simulating=False, active_tier=None))
    stmt = cs.visible_select(Catalyst, user=user, request=request)
    compiled = str(stmt)
    assert "WHERE" not in compiled  # admin (non-simulating) → unfiltered
```
Run → fails (`visible_select` missing).

- [ ] **Step 3: Implement `visible_select`**

Add to `app/services/catalog_service.py`:

```python
from typing import Any as _Any  # if not already imported
from sqlalchemy import Select, select as _select


def visible_select(model: _Any, *, user: _Any, request: _Any, allowed_slugs: Sequence[str] | None = None):
    """Build an ownership-scoped SELECT over `model` for list/dropdown use.

    Admin (non-simulating) → unfiltered. Otherwise → visible_clause with the
    given allowed_slugs (tier-gating stays caller-provided). Centralizes the
    pattern duplicated across the catalysts/membranes list routes and the
    wizard step-2 block.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    is_simulating = getattr(request.state, "is_simulating", False)
    if getattr(user, "is_admin", False) and not is_simulating:
        return _select(model).order_by(model.name)
    slugs = allowed_slugs or []
    return _select(model).where(
        visible_clause(model, owner_id=user.id, allowed_slugs=slugs)
    ).order_by(model.name)
```

(Adjust imports: reuse the module's existing `select`/`Sequence` if already imported; don't duplicate.)

- [ ] **Step 4: Use the helper in the three call sites**

In `catalysts.py` `catalysts_page`, `membranes.py` `membranes_page`, and `wizard.py` step-2 block: replace the inline admin-branch/else-branch statement construction with `allowed_slugs` computed as today plus `stmt = cs.visible_select(Catalyst, user=user, request=request, allowed_slugs=allowed_slugs)`. Keep the `allowed_slugs` query (tier-gating) where the non-admin path needs it; for the admin path the helper ignores slugs. Preserve the existing `ctx`/template tails. Match each function's complexity header.

- [ ] **Step 5: Run + commit**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/unit/test_catalog_service.py tests/integration -q
```
Expected: pass (no behavior change; helper is equivalent to the inline code).

```bash
git add app/routers/wizard.py app/services/catalog_service.py app/routers/catalysts.py app/routers/membranes.py tests/unit/test_catalog_service.py
git commit -m "refactor(catalog): elimina query muerto en wizard + helper visible_select (DRY)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 7: Full regression + verification

**Files:** none (verification)

- [ ] **Step 1: Focused security + catalog suites**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest tests/security/test_catalog_rls.py tests/security/test_rls_guc_propagation.py tests/unit/test_catalog_service.py tests/integration/test_catalog_ownership.py tests/integration/test_catalyst_user_crud.py tests/integration/test_membrane_user_crud.py tests/integration/test_wizard_catalog_scoping.py tests/e2e/test_catalog_buttons_visible.py -v
```
Expected: all PASS (incl. the 3 RLS isolation tests + 2 GUC propagation tests).

- [ ] **Step 2: Full suite (owner connection → RLS bypassed, must be unchanged)**

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner pytest --ignore=tests/e2e/browser -p no:cacheprovider -q
```
Expected: no new failures vs the 777 baseline (now plus the new security tests).

- [ ] **Step 3: Manual cross-user smoke (recommended)**

After Task 5 wiring on db-dev: as paid user A create a private catalyst; as paid user B confirm it is absent from `/catalysts`, the wizard step-2 dropdown, and that `GET /catalysts/<A's id>/edit` redirects with `?error=...`. As admin confirm all are visible.

- [ ] **Step 4: Final commit (if cleanup)**

```bash
git add -A   # only if there is intentional leftover; otherwise skip
git commit -m "test(rls): regresión catálogo + RLS verde

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Self-Review (completed by plan author)

**Spec coverage:**
- Two-role model (`lcoh_app` non-owner, `lcoh` owner bypass) → Task 1 (role) + Task 5 (wiring). ✓
- RLS enforces privacy only; tier-gating stays app-layer → policies use `is_system`/`owner_id`/GUC only (Task 2); `visible_select` keeps `allowed_slugs` app-side (Task 6). ✓
- Per-request GUC via `get_db` + `after_begin` listener; fail-closed → Task 4. ✓
- `is_admin` = admin AND NOT simulating → Task 4 Step 5. ✓
- Migration uses owner URL → Task 3. ✓
- optimization_report query auto-protected (runs in web/lcoh_app) → consequence of Task 5; no code change needed (noted). ✓
- Existing 777 tests stay green (owner bypass); RLS proven via lcoh_app tests → Task 2/4/7. ✓
- Dead wizard query removed; visibility helper consolidated → Task 6. ✓
- Operator rollout per env → Task 5 runbook. ✓

**Placeholder scan:** `<rev>` is the only intentional placeholder (real revision id generated at implementation time; `down_revision` pinned to `a7b8c9d0e1f2`). The `exec_driver_sql` paramstyle note gives a concrete fallback verified by the Task 4 test. No TODO/TBD left.

**Type consistency:** GUC names `app.user_id`/`app.is_admin` and `session.info["rls"]` dict shape (`{"user_id", "is_admin"}`) are identical across Task 2 (test), Task 4 (get_db + listener). `visible_select(model, *, user, request, allowed_slugs)` signature consistent between Task 6 definition and call sites. `request.state.user_id`/`rls_is_admin` consistent between Task 4 middleware and get_db.

**Known follow-ups (out of scope):** worker runs as owner (bypass) — documented invariant, not enforced; granting `lcoh_app` on all `public` tables risks drift if future tables need different handling (mitigated by ALTER DEFAULT PRIVILEGES + startup check suggestion).
