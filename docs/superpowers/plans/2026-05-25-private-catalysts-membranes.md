# Private Catalysts & Membranes for Paid Users — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let any paid (non-free) user create/edit/delete and use their own *private* catalysts/membranes, while admins create *system* ones visible to everyone.

**Architecture:** Add a nullable `owner_id` FK to `catalysts`/`membranes` with the invariant `is_system ⇔ owner_id IS NULL`. A shared catalog service holds pure form-parsing, the visibility filter, and ownership/name-availability checks. New user-facing CRUD routes (`require_paid`) own private items; existing `/admin/*` routes keep owning system items. The wizard's catalyst/membrane lookups become ownership-aware.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, PostgreSQL, Jinja2 + HTMX + Bootstrap 5, pytest (pytest-asyncio auto mode), httpx AsyncClient.

**Spec:** `docs/superpowers/specs/2026-05-25-private-catalysts-membranes-design.md`

**Conventions in this codebase (read before starting):**
- Every function gets a header comment with cyclomatic + algorithmic complexity (CLAUDE.md).
- Browser-facing errors → `RedirectResponse(url="/x?error=code", 303)`, never raw JSON. The destination template reads `request.query_params.get('error')`.
- UI copy in English; code comments/commits in Spanish are fine.
- Strict typing on all signatures.
- No hardcoded literals; reuse existing helpers/patterns; no duplicated logic.
- Alembic head is **`f1g2h3i4j5k6`** (verify with `docker exec devel_a_lcoh-lcoh-web-1 alembic heads` before writing the migration; use the current head as `down_revision`).

**Test execution environment:** tests run against the **test** DB. Apply migrations to db-test before running DB-backed tests:
```bash
docker exec devel_a_lcoh-db-test-1 true   # sanity: container up
docker exec devel_a_lcoh-lcoh-web-1 sh -lc 'ALEMBIC_TARGET=test alembic upgrade head' 2>/dev/null \
  || docker exec devel_a_lcoh-lcoh-web-1 alembic upgrade head
```
If the test suite has its own migrate step (check `tests/conftest.py` / CI), prefer that. Run pytest inside the web container:
```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest <path> -v
```

---

## File Structure

**Create:**
- `alembic/versions/<rev>_catalog_owner_id.py` — owner_id column, drop global unique on `name`, partial unique indexes, CHECK constraint, backfill.
- `app/services/catalog_service.py` — pure parsers (`parse_catalyst_form`, `parse_membrane_form`), `visible_clause`, `assert_can_mutate`, `assert_name_available`, error types.
- `app/templates/catalysts/form.html` — user-facing catalyst create/edit form (no admin-only controls).
- `app/templates/membranes/form.html` — user-facing membrane create/edit form.
- `tests/unit/test_catalog_service.py` — parsers, visible_clause, assert_can_mutate.
- `tests/integration/test_catalog_ownership.py` — DB constraints + name availability.
- `tests/integration/test_catalyst_user_crud.py` — user catalyst routes.
- `tests/integration/test_membrane_user_crud.py` — user membrane routes.
- `tests/integration/test_wizard_catalog_scoping.py` — wizard ownership-aware lookups.

**Modify:**
- `app/models/catalyst.py` — add `owner_id`, `__table_args__`, drop `unique=True` on `name`.
- `app/models/membrane.py` — same.
- `app/routers/catalysts.py` — visibility filter via service; add `new`/`edit`/`save`/`delete` user routes.
- `app/routers/membranes.py` — same.
- `app/routers/wizard.py:447-459` and `:671-708` — ownership-aware dropdown + by-name resolution.
- `app/templates/catalysts/index.html` — buttons + per-row edit/delete gating.
- `app/templates/membranes/index.html` — same.

---

## Task 1: Schema — `owner_id`, constraints, backfill migration

**Files:**
- Modify: `app/models/catalyst.py`, `app/models/membrane.py`
- Create: `alembic/versions/<rev>_catalog_owner_id.py`
- Test: `tests/integration/test_catalog_ownership.py`

- [ ] **Step 1: Write the failing integration test**

Create `tests/integration/test_catalog_ownership.py`:

```python
"""Integration tests for catalyst/membrane ownership schema.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.catalyst import Catalyst
from app.models.user import User


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


def _catalyst(name: str, *, owner_id, is_system: bool) -> Catalyst:
    return Catalyst(
        name=name, exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
        initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
        exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
        shutdown_degradation_factor=0.99, owner_id=owner_id, is_system=is_system,
    )


async def _make_user(db) -> User:
    u = User(
        email=f"own-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def test_same_private_name_allowed_across_owners(db_session) -> None:
    a, b = await _make_user(db_session), await _make_user(db_session)
    db_session.add(_catalyst("MyCat", owner_id=a.id, is_system=False))
    db_session.add(_catalyst("MyCat", owner_id=b.id, is_system=False))
    await db_session.flush()  # must NOT raise


async def test_duplicate_private_name_same_owner_rejected(db_session) -> None:
    a = await _make_user(db_session)
    db_session.add(_catalyst("Dup", owner_id=a.id, is_system=False))
    await db_session.flush()
    db_session.add(_catalyst("Dup", owner_id=a.id, is_system=False))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_check_constraint_rejects_inconsistent_rows(db_session) -> None:
    # is_system=True but owner set → must violate CHECK
    a = await _make_user(db_session)
    db_session.add(_catalyst("Bad", owner_id=a.id, is_system=True))
    with pytest.raises(IntegrityError):
        await db_session.flush()
```

- [ ] **Step 2: Run it; verify it fails**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_catalog_ownership.py -v`
Expected: errors/failures — `Catalyst` has no `owner_id` kwarg / column does not exist.

- [ ] **Step 3: Add `owner_id` + `__table_args__` to the Catalyst model**

In `app/models/catalyst.py`:
- Add imports: `import uuid`, and extend SQLAlchemy import to `from sqlalchemy import Boolean, CheckConstraint, Float, Index, Text, ForeignKey`. Add `from sqlalchemy.dialects.postgresql import UUID as PG_UUID` only if the project uses it elsewhere — otherwise reuse the project's UUID type from `app.models.base` (check `UUIDPrimaryKeyMixin` for the column type it uses and match it).
- Change the `name` column: remove `unique=True` (keep `Text, nullable=False`).
- Append the new column + table args:

```python
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True, default=None,
        comment="NULL = system item (admin-created). Set = private to this user.",
    )

    __table_args__ = (
        CheckConstraint(
            "(is_system AND owner_id IS NULL) OR (NOT is_system AND owner_id IS NOT NULL)",
            name="ck_catalysts_is_system_owner",
        ),
        Index(
            "uq_catalysts_system_name", "name",
            unique=True, postgresql_where=text("is_system"),
        ),
        Index(
            "uq_catalysts_owner_name", "owner_id", "name",
            unique=True, postgresql_where=text("NOT is_system"),
        ),
    )
```
Add `from sqlalchemy import text` to imports. Match `owner_id`'s Python/SQL type to whatever `users.id` uses (inspect `app/models/user.py` + `UUIDPrimaryKeyMixin`); if the mixin uses a custom UUID type, use that type explicitly on `owner_id` instead of bare `uuid.UUID`.

- [ ] **Step 4: Mirror the change in the Membrane model**

In `app/models/membrane.py`: same edits (remove `unique=True` on `name`; add `owner_id`; add `__table_args__` with `ck_membranes_is_system_owner`, `uq_membranes_system_name`, `uq_membranes_owner_name`). Add the same imports.

- [ ] **Step 5: Write the migration**

Create `alembic/versions/<rev>_catalog_owner_id.py` (use a fresh revision id; set `down_revision = "f1g2h3i4j5k6"` or the verified current head):

```python
"""add owner_id to catalysts/membranes; per-owner uniqueness; backfill system

Revision ID: <rev>
Revises: f1g2h3i4j5k6
Create Date: 2026-05-25 00:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "<rev>"
down_revision: Union[str, None] = "f1g2h3i4j5k6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _upgrade_table(table: str) -> None:
    # 1) Backfill: todo lo existente es catálogo admin → system, sin dueño.
    op.add_column(table, sa.Column("owner_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        f"fk_{table}_owner", table, "users",
        ["owner_id"], ["id"], ondelete="CASCADE",
    )
    op.execute(f"UPDATE {table} SET is_system = true, owner_id = NULL")

    # 2) Reemplazar unicidad global de name por índices parciales.
    op.drop_constraint(f"{table}_name_key", table, type_="unique")
    op.create_index(
        f"uq_{table}_system_name", table, ["name"],
        unique=True, postgresql_where=sa.text("is_system"),
    )
    op.create_index(
        f"uq_{table}_owner_name", table, ["owner_id", "name"],
        unique=True, postgresql_where=sa.text("NOT is_system"),
    )

    # 3) Invariante is_system ⇔ owner_id NULL.
    op.create_check_constraint(
        f"ck_{table}_is_system_owner", table,
        "(is_system AND owner_id IS NULL) OR (NOT is_system AND owner_id IS NOT NULL)",
    )


def _downgrade_table(table: str) -> None:
    op.drop_constraint(f"ck_{table}_is_system_owner", table, type_="check")
    op.drop_index(f"uq_{table}_owner_name", table_name=table)
    op.drop_index(f"uq_{table}_system_name", table_name=table)
    op.create_unique_constraint(f"{table}_name_key", table, ["name"])
    op.drop_constraint(f"fk_{table}_owner", table, type_="foreignkey")
    op.drop_column(table, "owner_id")


def upgrade() -> None:
    _upgrade_table("catalysts")
    _upgrade_table("membranes")


def downgrade() -> None:
    _downgrade_table("membranes")
    _downgrade_table("catalysts")
```

NOTE: the `UUID(as_uuid=True)` type must match the `id` column type on `users`. If `UUIDPrimaryKeyMixin` uses a different type/import, copy that exact type into the migration.

- [ ] **Step 6: Apply migration to db-test and run the test**

```bash
docker exec devel_a_lcoh-lcoh-web-1 alembic upgrade head   # verify it targets db-test in the test run; otherwise migrate db-test explicitly
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_catalog_ownership.py -v
```
Expected: PASS (3 tests). If the runtime DB and test DB differ, ensure both are migrated; only the test DB must be migrated for pytest to pass.

- [ ] **Step 7: Commit**

```bash
git add app/models/catalyst.py app/models/membrane.py alembic/versions/<rev>_catalog_owner_id.py tests/integration/test_catalog_ownership.py
git commit -m "feat(catalog): owner_id + unicidad por dueño en catalysts/membranes

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 2: Catalog service — parsers, visibility, ownership/name checks

**Files:**
- Create: `app/services/catalog_service.py`
- Test: `tests/unit/test_catalog_service.py`, extend `tests/integration/test_catalog_ownership.py`

- [ ] **Step 1: Write the failing unit test**

Create `tests/unit/test_catalog_service.py`:

```python
"""Unit tests for catalog_service pure helpers.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest

from app.services import catalog_service as cs


def test_parse_catalyst_form_ok() -> None:
    form = {
        "name": " Foo ", "exchange_current_298k": "1e-10",
        "hfr_growth_constant": "4e-7", "initial_loading": "1.5",
        "peak_dissolution": "6.4e-4", "contact_resistance": "0.03",
        "exchange_current_inf_60c": "4e-8", "potential_step_dissolution": "0.001",
        "shutdown_degradation_factor": "0.99",
    }
    data = cs.parse_catalyst_form(form)
    assert data["name"] == "Foo"  # trimmed
    assert data["initial_loading"] == 1.5


def test_parse_catalyst_form_missing_name_raises() -> None:
    with pytest.raises(cs.CatalogValidationError):
        cs.parse_catalyst_form({"name": "   "})


def test_parse_catalyst_form_bad_float_raises() -> None:
    base = {k: "1" for k in cs.CATALYST_FLOAT_FIELDS}
    base["name"] = "Foo"
    base["initial_loading"] = "not-a-number"
    with pytest.raises(cs.CatalogValidationError):
        cs.parse_catalyst_form(base)


def test_parse_membrane_form_ok() -> None:
    form_lists = {"frr_temp": ["333", "343"], "frr_cd": ["1", "2"], "frr_val": ["3.5e-7", "2.1e-7"]}
    data = cs.parse_membrane_form(
        {"name": "Naf", "initial_thickness_cm": "0.0125", "density_g_per_cm3": "1.97"},
        frr_temp=form_lists["frr_temp"], frr_cd=form_lists["frr_cd"], frr_val=form_lists["frr_val"],
    )
    assert data["name"] == "Naf"
    assert data["frr_data"] == [
        {"temperature_k": 333.0, "current_density": 1.0, "frr": 3.5e-7},
        {"temperature_k": 343.0, "current_density": 2.0, "frr": 2.1e-7},
    ]


def test_assert_can_mutate_allows_owner_private() -> None:
    uid = uuid.uuid4()
    record = type("R", (), {"is_system": False, "owner_id": uid})()
    user = type("U", (), {"id": uid, "is_admin": False})()
    cs.assert_can_mutate(record, user)  # no raise


def test_assert_can_mutate_blocks_other_users_item() -> None:
    record = type("R", (), {"is_system": False, "owner_id": uuid.uuid4()})()
    user = type("U", (), {"id": uuid.uuid4(), "is_admin": False})()
    with pytest.raises(cs.CatalogForbiddenError):
        cs.assert_can_mutate(record, user)


def test_assert_can_mutate_blocks_system_item_for_non_admin() -> None:
    record = type("R", (), {"is_system": True, "owner_id": None})()
    user = type("U", (), {"id": uuid.uuid4(), "is_admin": False})()
    with pytest.raises(cs.CatalogForbiddenError):
        cs.assert_can_mutate(record, user)
```

- [ ] **Step 2: Run it; verify it fails**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/unit/test_catalog_service.py -v`
Expected: `ModuleNotFoundError: app.services.catalog_service`.

- [ ] **Step 3: Implement the service**

Create `app/services/catalog_service.py`:

```python
"""Catalog domain service — pure parsing/validation + visibility/ownership rules
for catalysts and membranes shared by admin and user-facing routes.

Pure functions (no I/O): parse_*_form, visible_clause, assert_can_mutate.
DB-touching helper: assert_name_available.
"""
from __future__ import annotations

import uuid
from typing import Any, Mapping, Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.catalyst import Catalyst
from app.models.membrane import Membrane

CATALYST_FLOAT_FIELDS: tuple[str, ...] = (
    "exchange_current_298k", "hfr_growth_constant", "initial_loading",
    "peak_dissolution", "contact_resistance", "exchange_current_inf_60c",
    "potential_step_dissolution", "shutdown_degradation_factor",
)
CATALYST_OPTIONAL_FLOAT_FIELDS: tuple[str, ...] = (
    "grc_thickness_cm3_per_mg", "grc_kinetic_constant",
)


class CatalogValidationError(Exception):
    """User-correctable input error (bad/missing field). Maps to ?error=code.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class CatalogForbiddenError(Exception):
    """User attempted to mutate an item they do not own. Maps to ?error=forbidden.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """


def _to_float(form: Mapping[str, Any], key: str) -> float:
    """Parse a required float field or raise CatalogValidationError.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    raw = form.get(key, "")
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise CatalogValidationError("invalid_number")


def parse_catalyst_form(form: Mapping[str, Any]) -> dict[str, Any]:
    """Validate + coerce catalyst form fields into a model-ready dict.

    Trims name; rejects empty name and non-numeric floats. Optional GRC fields
    become None when blank.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(F) where F is number of fields
    """
    name = str(form.get("name", "")).strip()
    if not name:
        raise CatalogValidationError("missing_name")
    data: dict[str, Any] = {"name": name}
    for field in CATALYST_FLOAT_FIELDS:
        data[field] = _to_float(form, field)
    for field in CATALYST_OPTIONAL_FLOAT_FIELDS:
        raw = str(form.get(field, "")).strip()
        data[field] = float(raw) if raw else None
    return data


def parse_membrane_form(
    form: Mapping[str, Any],
    *,
    frr_temp: Sequence[str],
    frr_cd: Sequence[str],
    frr_val: Sequence[str],
) -> dict[str, Any]:
    """Validate + coerce membrane form fields (incl. FRR grid) into a dict.

    FRR rows where any of the three cells is blank are skipped (mirrors the
    existing admin behaviour). Requires at least one complete FRR row.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(R) where R is number of FRR rows
    """
    name = str(form.get("name", "")).strip()
    if not name:
        raise CatalogValidationError("missing_name")
    frr_data: list[dict[str, float]] = []
    for t, cd, f in zip(frr_temp, frr_cd, frr_val):
        if t and cd and f:
            try:
                frr_data.append({
                    "temperature_k": float(t),
                    "current_density": float(cd),
                    "frr": float(f),
                })
            except ValueError:
                raise CatalogValidationError("invalid_number")
    if not frr_data:
        raise CatalogValidationError("missing_frr")
    return {
        "name": name,
        "initial_thickness_cm": _to_float(form, "initial_thickness_cm"),
        "density_g_per_cm3": _to_float(form, "density_g_per_cm3"),
        "frr_data": frr_data,
    }


def visible_clause(model: Any, *, owner_id: uuid.UUID, allowed_slugs: Sequence[str]) -> ColumnElement[bool]:
    """Boolean clause: system items allowed by tier OR the user's own private items.

    Use for non-admin (or admin-simulating) listing/lookup. Admins bypass this.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return or_(
        and_(
            model.is_system.is_(True),
            or_(model.min_tier_slug.is_(None), model.min_tier_slug.in_(allowed_slugs)),
        ),
        model.owner_id == owner_id,
    )


def assert_can_mutate(record: Any, user: Any) -> None:
    """Raise CatalogForbiddenError unless user may edit/delete this record.

    Admin may mutate anything. A non-admin may only mutate their own private item.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if getattr(user, "is_admin", False):
        return
    if (not record.is_system) and record.owner_id == user.id:
        return
    raise CatalogForbiddenError()


async def assert_name_available(
    db: AsyncSession, model: Any, *,
    name: str, owner_id: uuid.UUID, exclude_id: uuid.UUID | None,
) -> None:
    """Raise CatalogValidationError('name_taken') if a private create/edit would
    collide with a system item's name or the user's own existing private item.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N = matching rows
    """
    stmt = select(model.id).where(
        model.name == name,
        or_(model.is_system.is_(True), model.owner_id == owner_id),
    )
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    if (await db.execute(stmt)).first() is not None:
        raise CatalogValidationError("name_taken")
```

- [ ] **Step 4: Run unit tests; verify they pass**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/unit/test_catalog_service.py -v`
Expected: PASS (all).

- [ ] **Step 5: Add the `assert_name_available` integration test**

Append to `tests/integration/test_catalog_ownership.py`:

```python
async def test_assert_name_available_blocks_system_name_for_user(db_session) -> None:
    from app.services import catalog_service as cs
    a = await _make_user(db_session)
    db_session.add(_catalyst("SysName", owner_id=None, is_system=True))
    await db_session.flush()
    with pytest.raises(cs.CatalogValidationError):
        await cs.assert_name_available(
            db_session, Catalyst, name="SysName", owner_id=a.id, exclude_id=None,
        )


async def test_assert_name_available_allows_unique_private(db_session) -> None:
    from app.services import catalog_service as cs
    a = await _make_user(db_session)
    await cs.assert_name_available(
        db_session, Catalyst, name="FreshName", owner_id=a.id, exclude_id=None,
    )  # no raise
```

- [ ] **Step 6: Run + commit**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/unit/test_catalog_service.py tests/integration/test_catalog_ownership.py -v
git add app/services/catalog_service.py tests/unit/test_catalog_service.py tests/integration/test_catalog_ownership.py
git commit -m "feat(catalog): servicio compartido parse/visibilidad/ownership

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 3: User-facing catalyst CRUD routes + ownership-aware list

**Files:**
- Modify: `app/routers/catalysts.py`
- Test: `tests/integration/test_catalyst_user_crud.py`

- [ ] **Step 1: Write the failing integration test**

Create `tests/integration/test_catalyst_user_crud.py`:

```python
"""Integration tests for user-facing catalyst CRUD (private items).

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_paid
from app.main import app
from app.models.catalyst import Catalyst
from app.models.user import User

_CAT_FORM = {
    "name": "PrivCat", "exchange_current_298k": "1e-10", "hfr_growth_constant": "4e-7",
    "initial_loading": "1.5", "peak_dissolution": "6.4e-4", "contact_resistance": "0.03",
    "exchange_current_inf_60c": "4e-8", "potential_step_dissolution": "0.001",
    "shutdown_degradation_factor": "0.99",
}


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _user(db, *, admin: bool = False) -> User:
    u = User(
        email=f"u-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=admin,
    )
    db.add(u)
    await db.flush()
    return u


def _client(db_session, user):
    async def _get_db():
        yield db_session
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_paid] = lambda: user
    return ASGITransport(app=app)


async def test_paid_user_create_sets_owner_and_private(db_session) -> None:
    user = await _user(db_session)
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/catalysts/save", data=_CAT_FORM)
        assert r.status_code == 303
        row = (await db_session.execute(
            select(Catalyst).where(Catalyst.name == "PrivCat")
        )).scalar_one()
        assert row.owner_id == user.id
        assert row.is_system is False
        assert row.min_tier_slug is None
    finally:
        app.dependency_overrides.clear()


async def test_user_cannot_edit_other_users_private(db_session) -> None:
    owner = await _user(db_session)
    other = await _user(db_session)
    cat = Catalyst(name="Theirs", exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                   initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                   exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                   shutdown_degradation_factor=0.99, owner_id=owner.id, is_system=False)
    db_session.add(cat)
    await db_session.flush()
    transport = _client(db_session, other)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/catalysts/save", data={**_CAT_FORM, "catalyst_id": str(cat.id)})
        assert r.status_code == 303
        assert "error=forbidden" in r.headers["location"]
    finally:
        app.dependency_overrides.clear()


async def test_user_cannot_reuse_system_name(db_session) -> None:
    user = await _user(db_session)
    sys_cat = Catalyst(name="SystemCat", exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                       initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                       exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                       shutdown_degradation_factor=0.99, owner_id=None, is_system=True)
    db_session.add(sys_cat)
    await db_session.flush()
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/catalysts/save", data={**_CAT_FORM, "name": "SystemCat"})
        assert r.status_code == 303
        assert "error=name_taken" in r.headers["location"]
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run it; verify it fails**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_catalyst_user_crud.py -v`
Expected: 404 / route-not-found failures (`/catalysts/save` doesn't exist).

- [ ] **Step 3: Add the user CRUD routes + ownership-aware listing**

Edit `app/routers/catalysts.py`. Update imports:

```python
import uuid
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_paid
from app.models.catalyst import Catalyst
from app.models.tier import Tier
from app.models.user import User
from app.services import catalog_service as cs
```

Replace the `else` branch of `catalysts_page` so non-admins also see their own private items — swap the hand-built `or_(...)` for the shared clause:

```python
    else:
        user_tier = request.state.active_tier
        user_rank: int = user_tier.rank if user_tier else 0
        allowed_slugs = (await db.execute(
            select(Tier.slug).where(Tier.rank <= user_rank)
        )).scalars().all()
        stmt = (
            select(Catalyst)
            .where(cs.visible_clause(Catalyst, owner_id=user.id, allowed_slugs=allowed_slugs))
            .order_by(Catalyst.name)
        )
```

Append the new routes (all `require_paid`):

```python
@router.get("/new", response_class=HTMLResponse)
async def new_catalyst_form(
    request: Request,
    user: User = Depends(require_paid),
) -> HTMLResponse:
    """Render the create form for a user's private catalyst.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "catalysts/form.html",
        {"request": request, "user": user, "catalyst": None, "is_new": True},
    )


@router.get("/{catalyst_id}/edit", response_class=HTMLResponse)
async def edit_catalyst_form(
    request: Request,
    catalyst_id: uuid.UUID,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    """Render the edit form for the user's own private catalyst.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    cat = await db.get(Catalyst, catalyst_id)
    if cat is None:
        return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    try:
        cs.assert_can_mutate(cat, user)
    except cs.CatalogForbiddenError:
        return RedirectResponse(url="/catalysts?error=forbidden", status_code=303)
    return templates.TemplateResponse(
        "catalysts/form.html",
        {"request": request, "user": user, "catalyst": cat, "is_new": False},
    )


@router.post("/save", response_model=None)
async def save_catalyst(
    request: Request,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update the user's own private catalyst.

    Forces is_system=False, owner_id=user, min_tier_slug=None. Rejects names that
    collide with a system item or another of the user's private items.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(1)
    """
    form = await request.form()
    cat_id = form.get("catalyst_id")
    if cat_id:
        cat = await db.get(Catalyst, uuid.UUID(cat_id))
        if cat is None:
            return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
        try:
            cs.assert_can_mutate(cat, user)
        except cs.CatalogForbiddenError:
            return RedirectResponse(url="/catalysts?error=forbidden", status_code=303)
    else:
        cat = Catalyst()

    try:
        data = cs.parse_catalyst_form(form)
        await cs.assert_name_available(
            db, Catalyst, name=data["name"], owner_id=user.id,
            exclude_id=cat.id if cat_id else None,
        )
    except cs.CatalogValidationError as exc:
        return RedirectResponse(url=f"/catalysts?error={exc.code}", status_code=303)

    for key, value in data.items():
        setattr(cat, key, value)
    cat.is_system = False
    cat.owner_id = user.id
    cat.min_tier_slug = None
    if not cat_id:
        db.add(cat)
    await db.commit()
    return RedirectResponse(url="/catalysts", status_code=303)


@router.post("/{catalyst_id}/delete", response_model=None)
async def delete_catalyst(
    catalyst_id: uuid.UUID,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Delete the user's own private catalyst.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    cat = await db.get(Catalyst, catalyst_id)
    if cat is None:
        return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    try:
        cs.assert_can_mutate(cat, user)
    except cs.CatalogForbiddenError:
        return RedirectResponse(url="/catalysts?error=forbidden", status_code=303)
    await db.delete(cat)
    await db.commit()
    return RedirectResponse(url="/catalysts", status_code=303)
```

ROUTE-ORDER NOTE: FastAPI matches in declaration order. Ensure `/new` is declared before `/{catalyst_id}/edit` so "new" is not captured as an id. (It is, above.)

- [ ] **Step 4: Run tests; verify they pass**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_catalyst_user_crud.py -v`
Expected: PASS (3 tests). The form-template render in `/new` is exercised in Task 5; if `catalysts/form.html` doesn't exist yet, these POST/edit tests still pass (they don't render `form.html` except the forbidden-edit path which redirects before rendering). If a test hits a missing template, create a minimal `catalysts/form.html` stub now and complete it in Task 5.

- [ ] **Step 5: Commit**

```bash
git add app/routers/catalysts.py tests/integration/test_catalyst_user_crud.py
git commit -m "feat(catalog): rutas CRUD de catalizadores privados por usuario pago

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 4: User-facing membrane CRUD routes + ownership-aware list

**Files:**
- Modify: `app/routers/membranes.py`
- Test: `tests/integration/test_membrane_user_crud.py`

- [ ] **Step 1: Write the failing integration test**

Create `tests/integration/test_membrane_user_crud.py` mirroring Task 3's structure. Membrane form posts repeated `frr_temp`/`frr_cd`/`frr_val` fields — send them as a list of tuples so httpx repeats the key:

```python
"""Integration tests for user-facing membrane CRUD (private items).

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_paid
from app.main import app
from app.models.membrane import Membrane
from app.models.user import User

# httpx encodes a list of (key, value) tuples as repeated form fields.
_MEM_FORM = [
    ("name", "PrivMem"), ("initial_thickness_cm", "0.0125"), ("density_g_per_cm3", "1.97"),
    ("frr_temp", "333"), ("frr_cd", "1"), ("frr_val", "3.5e-7"),
    ("frr_temp", "343"), ("frr_cd", "2"), ("frr_val", "2.1e-7"),
]


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _user(db, *, admin: bool = False) -> User:
    u = User(
        email=f"u-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=admin,
    )
    db.add(u)
    await db.flush()
    return u


def _client(db_session, user):
    async def _get_db():
        yield db_session
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_paid] = lambda: user
    return ASGITransport(app=app)


async def test_paid_user_create_membrane_sets_owner(db_session) -> None:
    user = await _user(db_session)
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/membranes/save", data=_MEM_FORM)
        assert r.status_code == 303
        row = (await db_session.execute(
            select(Membrane).where(Membrane.name == "PrivMem")
        )).scalar_one()
        assert row.owner_id == user.id
        assert row.is_system is False
        assert len(row.frr_data) == 2
    finally:
        app.dependency_overrides.clear()


async def test_user_cannot_delete_system_membrane(db_session) -> None:
    user = await _user(db_session)
    mem = Membrane(name="SysMem", initial_thickness_cm=0.0125, density_g_per_cm3=1.97,
                   frr_data=[{"temperature_k": 333, "current_density": 1, "frr": 3.5e-7}],
                   owner_id=None, is_system=True)
    db_session.add(mem)
    await db_session.flush()
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post(f"/membranes/{mem.id}/delete")
        assert r.status_code == 303
        assert "error=forbidden" in r.headers["location"]
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run it; verify it fails**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_membrane_user_crud.py -v`
Expected: 404 failures.

- [ ] **Step 3: Add membrane user routes + ownership-aware list**

Edit `app/routers/membranes.py`. Update imports the same way as catalysts (add `uuid`, `RedirectResponse`, `get_current_user`, `catalog_service as cs`; drop `or_` if now unused). Replace the `else` branch of `membranes_page`:

```python
    else:
        user_tier = request.state.active_tier
        user_rank: int = user_tier.rank if user_tier else 0
        allowed_slugs = (await db.execute(
            select(Tier.slug).where(Tier.rank <= user_rank)
        )).scalars().all()
        stmt = (
            select(Membrane)
            .where(cs.visible_clause(Membrane, owner_id=user.id, allowed_slugs=allowed_slugs))
            .order_by(Membrane.name)
        )
```

Append routes mirroring Task 3 (`/new`, `/{membrane_id}/edit`, `/save`, `/{membrane_id}/delete`), with the membrane-specific save parsing the FRR grid via the service:

```python
@router.post("/save", response_model=None)
async def save_membrane(
    request: Request,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update the user's own private membrane.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(R) where R is number of FRR rows
    """
    form = await request.form()
    mem_id = form.get("membrane_id")
    if mem_id:
        mem = await db.get(Membrane, uuid.UUID(mem_id))
        if mem is None:
            return RedirectResponse(url="/membranes?error=not_found", status_code=303)
        try:
            cs.assert_can_mutate(mem, user)
        except cs.CatalogForbiddenError:
            return RedirectResponse(url="/membranes?error=forbidden", status_code=303)
    else:
        mem = Membrane()

    try:
        data = cs.parse_membrane_form(
            form,
            frr_temp=form.getlist("frr_temp"),
            frr_cd=form.getlist("frr_cd"),
            frr_val=form.getlist("frr_val"),
        )
        await cs.assert_name_available(
            db, Membrane, name=data["name"], owner_id=user.id,
            exclude_id=mem.id if mem_id else None,
        )
    except cs.CatalogValidationError as exc:
        return RedirectResponse(url=f"/membranes?error={exc.code}", status_code=303)

    for key, value in data.items():
        setattr(mem, key, value)
    mem.is_system = False
    mem.owner_id = user.id
    mem.min_tier_slug = None
    if not mem_id:
        db.add(mem)
    await db.commit()
    return RedirectResponse(url="/membranes", status_code=303)
```

(`/new`, `/edit`, `/delete` are structurally identical to the catalyst versions in Task 3 — repeat them with `Membrane`, `membranes/form.html`, and `/membranes` redirects. Declare `/new` before `/{membrane_id}/edit`.)

- [ ] **Step 4: Run tests; verify they pass**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_membrane_user_crud.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add app/routers/membranes.py tests/integration/test_membrane_user_crud.py
git commit -m "feat(catalog): rutas CRUD de membranas privadas por usuario pago

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 5: User-facing form templates + index buttons/actions

**Files:**
- Create: `app/templates/catalysts/form.html`, `app/templates/membranes/form.html`
- Modify: `app/templates/catalysts/index.html`, `app/templates/membranes/index.html`
- Test: `tests/e2e/test_catalog_buttons_visible.py`

- [ ] **Step 1: Write the failing E2E http test**

Create `tests/e2e/test_catalog_buttons_visible.py`:

```python
"""E2E http: paid non-admin sees the New Catalyst/Membrane button; the form renders.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_paid
from app.main import app
from app.models.user import User


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def test_new_catalyst_form_renders_for_paid_user(db_session) -> None:
    user = User(email=f"p-{uuid.uuid4()}@test.local",
                password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
                is_active=True, is_admin=False)
    db_session.add(user)
    await db_session.flush()

    async def _get_db():
        yield db_session
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_paid] = lambda: user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/catalysts/new")
        assert r.status_code == 200
        assert 'action="/catalysts/save"' in r.text
        # User form must NOT expose admin-only system/min-tier controls
        assert 'name="is_system"' not in r.text
        assert 'name="min_tier_slug"' not in r.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run it; verify it fails**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/e2e/test_catalog_buttons_visible.py -v`
Expected: 500/template-not-found (`catalysts/form.html` missing).

- [ ] **Step 3: Create `app/templates/catalysts/form.html`**

Copy the field markup from `app/templates/admin/catalyst_form.html` but: action = `/catalysts/save`; remove the `min_tier_slug` select and the `is_system` checkbox block entirely; keep the name + the 8 numeric fields; keep the Bootstrap validation script. Header reads "New Catalyst" / "Edit: …". Breadcrumb links to `/catalysts`. Full file:

```html
{% extends "layouts/base.html" %}

{% block title %}{{ "New Catalyst" if is_new else "Edit " + catalyst.name }}{% endblock %}

{% block breadcrumb %}
<li><span class="separator">/</span></li>
<li><a href="/catalysts">Catalysts</a></li>
<li><span class="separator">/</span></li>
<li><span class="current">{{ "New" if is_new else catalyst.name }}</span></li>
{% endblock %}

{% block content %}
<div class="row justify-content-center">
    <div class="col-lg-8">
        <div class="card">
            <div class="card-header">
                <h5 class="mb-0">{{ "New Catalyst" if is_new else "Edit: " + catalyst.name }}</h5>
            </div>
            <div class="card-body">
                <form method="post" action="/catalysts/save" class="needs-validation" novalidate>
                    {% if not is_new %}
                    <input type="hidden" name="catalyst_id" value="{{ catalyst.id }}">
                    {% endif %}

                    <div class="mb-3">
                        <label for="name" class="form-label fw-bold">Catalyst Name</label>
                        <input type="text" class="form-control" id="name" name="name"
                               value="{{ catalyst.name if catalyst else '' }}" required>
                        <div class="invalid-feedback">Provide a name.</div>
                    </div>

                    <div class="row">
                        <div class="col-md-6 mb-3">
                            <label for="exchange_current_298k" class="form-label">Exchange current @ 298K (A/cm²)</label>
                            <input type="number" class="form-control" id="exchange_current_298k"
                                   name="exchange_current_298k" step="any" required
                                   value="{{ catalyst.exchange_current_298k if catalyst else '' }}">
                        </div>
                        <div class="col-md-6 mb-3">
                            <label for="hfr_growth_constant" class="form-label">HFR growth constant (ohm·cm⁴/Ah)</label>
                            <input type="number" class="form-control" id="hfr_growth_constant"
                                   name="hfr_growth_constant" step="any" required
                                   value="{{ catalyst.hfr_growth_constant if catalyst else '' }}">
                        </div>
                    </div>

                    <div class="row">
                        <div class="col-md-6 mb-3">
                            <label for="initial_loading" class="form-label">Initial Loading (mg/cm²)</label>
                            <input type="number" class="form-control" id="initial_loading"
                                   name="initial_loading" step="any" min="0" required
                                   value="{{ catalyst.initial_loading if catalyst else '' }}">
                        </div>
                        <div class="col-md-6 mb-3">
                            <label for="contact_resistance" class="form-label">Contact resistance (ohm·cm²)</label>
                            <input type="number" class="form-control" id="contact_resistance"
                                   name="contact_resistance" step="any" min="0" required
                                   value="{{ catalyst.contact_resistance if catalyst else '' }}">
                        </div>
                    </div>

                    <div class="row">
                        <div class="col-md-6 mb-3">
                            <label for="peak_dissolution" class="form-label">Peak dissolution (µg/h/cm²)</label>
                            <input type="number" class="form-control" id="peak_dissolution"
                                   name="peak_dissolution" step="any" min="0" required
                                   value="{{ catalyst.peak_dissolution if catalyst else '' }}">
                        </div>
                        <div class="col-md-6 mb-3">
                            <label for="exchange_current_inf_60c" class="form-label">I₀ @ inf loading 60°C (A/cm²)</label>
                            <input type="number" class="form-control" id="exchange_current_inf_60c"
                                   name="exchange_current_inf_60c" step="any" required
                                   value="{{ catalyst.exchange_current_inf_60c if catalyst else '' }}">
                        </div>
                    </div>

                    <div class="row">
                        <div class="col-md-6 mb-3">
                            <label for="potential_step_dissolution" class="form-label">Potential step dissolution (µg/cm²)</label>
                            <input type="number" class="form-control" id="potential_step_dissolution"
                                   name="potential_step_dissolution" step="any" min="0" required
                                   value="{{ catalyst.potential_step_dissolution if catalyst else '' }}">
                        </div>
                        <div class="col-md-6 mb-3">
                            <label for="shutdown_degradation_factor" class="form-label">Shutdown degradation factor (ohm·cm²/shutdown)</label>
                            <input type="number" class="form-control" id="shutdown_degradation_factor"
                                   name="shutdown_degradation_factor" step="any" required
                                   value="{{ catalyst.shutdown_degradation_factor if catalyst else '' }}">
                        </div>
                    </div>

                    <div class="d-flex gap-2">
                        <button type="submit" class="btn btn-primary">Save</button>
                        <a href="/catalysts" class="btn btn-outline-secondary">Cancel</a>
                    </div>
                </form>
            </div>
        </div>
    </div>
</div>
{% endblock %}

{% block extra_js %}
<script>
    document.querySelector('form.needs-validation').addEventListener('submit', function(e) {
        if (!this.checkValidity()) { e.preventDefault(); e.stopPropagation(); }
        this.classList.add('was-validated');
    });
</script>
{% endblock %}
```

- [ ] **Step 4: Create `app/templates/membranes/form.html`**

Copy `app/templates/admin/membrane_form.html`, change `action` to `/membranes/save`, remove the `min_tier_slug` select + `is_system` checkbox block (the whole `<div class="row">` at lines 80-108 of the admin file), keep the FRR table + "Add FRR Row" JS + validation JS. Cancel link → `/membranes`.

- [ ] **Step 5: Update index templates — buttons + per-row actions**

In `app/templates/catalysts/index.html`:
- Keep `{% set is_real_admin = user.is_admin %}`.
- Replace the header button block (lines 12-19) so every paid user gets a private-create button and admins additionally get a system-create button:

```html
<div class="d-flex justify-content-between align-items-center mb-4">
    <h4 class="mb-0"><i class="bi bi-eyedropper me-2"></i>Catalysts</h4>
    <div class="d-flex gap-2">
        <a href="/catalysts/new" class="btn btn-sm btn-primary">
            <i class="bi bi-plus-lg"></i> New Catalyst
        </a>
        {% if is_real_admin %}
        <a href="/admin/catalysts/new" class="btn btn-sm btn-outline-secondary">
            <i class="bi bi-plus-lg"></i> New System Catalyst
        </a>
        {% endif %}
    </div>
</div>
{% if request.query_params.get('error') %}
<div class="alert alert-danger">{{ request.query_params.get('error') | replace('_', ' ') | capitalize }}</div>
{% endif %}
```
- Always show the Actions column header (remove the `{% if is_real_admin %}` around `<th>Actions</th>`), and gate per-row buttons by ownership. Replace the per-row admin block (lines 55-62) with:

```html
                        {% set can_edit = user.is_admin or (not cat.is_system and cat.owner_id == user.id) %}
                        <td class="text-end">
                            {% if can_edit %}
                            <a href="{{ '/admin/catalysts/' ~ cat.id ~ '/edit' if cat.is_system else '/catalysts/' ~ cat.id ~ '/edit' }}"
                               class="btn btn-sm btn-outline-primary"><i class="bi bi-pencil"></i></a>
                            {% if not cat.is_system %}
                            <form method="post" action="/catalysts/{{ cat.id }}/delete" class="d-inline"
                                  onsubmit="return confirm('Delete this catalyst?');">
                                <button type="submit" class="btn btn-sm btn-outline-danger"><i class="bi bi-trash"></i></button>
                            </form>
                            {% endif %}
                            {% endif %}
                        </td>
```
- Update the empty-state `colspan` to a fixed `8` (Actions column is now always present): `<td colspan="8" ...>`.

Apply the equivalent edits to `app/templates/membranes/index.html` (header with `/membranes/new` + admin `/admin/membranes/new`; always-on Actions column; `can_edit` gating with `mem`; empty-state `colspan="6"`).

- [ ] **Step 6: Run the E2E test + a manual smoke**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/e2e/test_catalog_buttons_visible.py -v`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add app/templates/catalysts/ app/templates/membranes/ tests/e2e/test_catalog_buttons_visible.py
git commit -m "feat(catalog): formularios y botones de creación privada en UI

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 6: Wizard ownership-awareness

**Files:**
- Modify: `app/routers/wizard.py` (dropdown query ~447-459; by-name resolution ~671-708)
- Test: `tests/integration/test_wizard_catalog_scoping.py`

- [ ] **Step 1: Write the failing integration test**

Create `tests/integration/test_wizard_catalog_scoping.py`. Test the two pure-ish behaviors via the shared clause to avoid full wizard session setup: assert that `visible_clause` applied to a query returns system + own private and excludes other users' private. (This locks the rule the wizard now depends on.)

```python
"""Integration: wizard catalog scoping uses system + own-private visibility.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(N)
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.catalyst import Catalyst
from app.models.user import User
from app.services import catalog_service as cs


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _mk(db, name, owner_id, is_system):
    db.add(Catalyst(name=name, exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                    initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                    exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                    shutdown_degradation_factor=0.99, owner_id=owner_id, is_system=is_system))


async def test_visible_clause_includes_own_excludes_others(db_session) -> None:
    a = User(email=f"a-{uuid.uuid4()}@t.local", password_hash="x"*60, is_active=True, is_admin=False)
    b = User(email=f"b-{uuid.uuid4()}@t.local", password_hash="x"*60, is_active=True, is_admin=False)
    db_session.add_all([a, b]); await db_session.flush()
    tag = uuid.uuid4().hex[:6]
    await _mk(db_session, f"sys-{tag}", None, True)
    await _mk(db_session, f"mine-{tag}", a.id, False)
    await _mk(db_session, f"theirs-{tag}", b.id, False)
    await db_session.flush()

    rows = (await db_session.execute(
        select(Catalyst.name).where(
            cs.visible_clause(Catalyst, owner_id=a.id, allowed_slugs=[]),
            Catalyst.name.like(f"%-{tag}"),
        )
    )).scalars().all()
    assert f"sys-{tag}" in rows
    assert f"mine-{tag}" in rows
    assert f"theirs-{tag}" not in rows
```

- [ ] **Step 2: Run it; verify it fails or passes**

Run: `docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_wizard_catalog_scoping.py -v`
Expected: PASS already (the clause exists from Task 2). This test guards the rule the wizard edits below rely on. If it fails, fix `visible_clause` before touching the wizard.

- [ ] **Step 3: Make the step-2 dropdown query ownership-aware**

In `app/routers/wizard.py`, the `if step_number == 2:` block (~447-459). Replace the two unfiltered selects so non-admins see system + own private. `user` and `db` are in scope (`view_step`). Add the tier-slug lookup and use the shared clause:

```python
    # Step 2 needs DB-backed catalyst/membrane lists for dropdowns.
    # Visibility: admin (non-simulating) sees all; others see system-by-tier + own private.
    if step_number == 2:
        from app.models.catalyst import Catalyst as CatalystModel
        from app.models.membrane import Membrane as MembraneModel
        from app.models.tier import Tier
        from app.services import catalog_service as cs
        from sqlalchemy import select as sa_select

        is_simulating = getattr(request.state, "is_simulating", False)
        if user.is_admin and not is_simulating:
            cat_stmt = sa_select(CatalystModel).order_by(CatalystModel.name)
            mem_stmt = sa_select(MembraneModel).order_by(MembraneModel.name)
        else:
            active_tier = getattr(request.state, "active_tier", None)
            user_rank = active_tier.rank if active_tier else 0
            allowed_slugs = (await db.execute(
                sa_select(Tier.slug).where(Tier.rank <= user_rank)
            )).scalars().all()
            cat_stmt = sa_select(CatalystModel).where(
                cs.visible_clause(CatalystModel, owner_id=user.id, allowed_slugs=allowed_slugs)
            ).order_by(CatalystModel.name)
            mem_stmt = sa_select(MembraneModel).where(
                cs.visible_clause(MembraneModel, owner_id=user.id, allowed_slugs=allowed_slugs)
            ).order_by(MembraneModel.name)
        ctx["catalysts"] = (await db.execute(cat_stmt)).scalars().all()
        ctx["membranes"] = (await db.execute(mem_stmt)).scalars().all()
```

- [ ] **Step 4: Make the by-name resolution ownership-scoped**

In `run_step` (~671-708), scope both by-name lookups to the user's visible set so a name can only resolve to a system item or the user's own private one. `user` is in scope. Change the catalyst lookup:

```python
    if step2_inputs.get("catalyst_name") and "_catalyst_db_data" not in step2_inputs:
        from app.models.catalyst import Catalyst as CatalystModel
        from sqlalchemy import or_ as sa_or
        cat_row = (await db.execute(
            sa_select(CatalystModel).where(
                CatalystModel.name == step2_inputs["catalyst_name"],
                sa_or(CatalystModel.is_system.is_(True), CatalystModel.owner_id == user.id),
            )
        )).scalars().first()
```
Apply the same `WHERE name == ... AND (is_system OR owner_id == user.id)` + `.scalars().first()` change to the membrane lookup. (Keep the existing `_membrane_db_data` / `_catalyst_db_data` dict-building bodies unchanged.)

- [ ] **Step 5: Verify the worker does NOT independently re-query by name**

Run: `docker exec devel_a_lcoh-lcoh-web-1 sh -lc "grep -rn 'catalyst_name\|membrane_name\|Catalyst\b\|Membrane\b' app/tasks app/services/optimization_service.py app/services/scenario_compilation_service.py 2>/dev/null | grep -iE 'select|where|name ==' "`
Expected: no engine/worker code resolves catalysts/membranes by name independently (it should consume `_catalyst_db_data`/`_membrane_db_data` from `step2_inputs`). If any does, add the same `(is_system OR owner_id == user.id)` scoping there and note it in the commit.

- [ ] **Step 6: Run the scoping test + the wizard test suite**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_wizard_catalog_scoping.py -v
docker exec devel_a_lcoh-lcoh-web-1 pytest -k wizard -q
```
Expected: PASS / no regressions.

- [ ] **Step 7: Commit**

```bash
git add app/routers/wizard.py tests/integration/test_wizard_catalog_scoping.py
git commit -m "feat(catalog): wizard usa visibilidad system+privados por dueño

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 7: Full-suite regression + cleanup

**Files:** none (verification)

- [ ] **Step 1: Run the focused suites**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/unit/test_catalog_service.py tests/integration/test_catalog_ownership.py tests/integration/test_catalyst_user_crud.py tests/integration/test_membrane_user_crud.py tests/e2e/test_catalog_buttons_visible.py tests/integration/test_wizard_catalog_scoping.py -v
```
Expected: all PASS.

- [ ] **Step 2: Run the broader suite to catch regressions**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/unit tests/integration tests/rbac tests/security -q
```
Expected: no new failures. In particular, confirm no test relied on the old global `name` unique constraint or on the admin-only catalog buttons.

- [ ] **Step 3: Manual smoke (optional but recommended)**

As a paid non-admin: load `/catalysts`, click **New Catalyst**, create one, confirm it appears with edit/delete; confirm it shows in the step-2 wizard dropdown; confirm a second user does not see it. As admin: confirm **New System Catalyst** still works and the item is visible to all.

- [ ] **Step 4: Final commit (if any cleanup)**

```bash
git add -A
git commit -m "test(catalog): regresión suite catalizadores/membranas privados

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Self-Review (completed by plan author)

**Spec coverage:**
- Data model (`owner_id`, CHECK, partial unique, drop global unique) → Task 1. ✓
- Backfill existing rows to system → Task 1 Step 5 (`UPDATE ... is_system=true, owner_id=NULL`). ✓
- Uniqueness (per-owner + system-global + user-can't-shadow-system) → partial indexes (Task 1) + `assert_name_available` (Task 2/3/4). ✓
- `min_tier_slug` forced NULL for private → Task 3/4 save routes. ✓
- Visibility matrix + single shared predicate → `visible_clause` (Task 2), used by list routes (Task 3/4) and wizard (Task 6). ✓
- User-facing CRUD + ownership guard + DRY parsers → Task 2/3/4. ✓
- Admin routes unchanged (system items) → untouched; verified in Task 7 Step 2. ✓
- Wizard dropdown + by-name resolution ownership-aware; worker check → Task 6. ✓
- Templates: buttons for all paid users + admin system button; per-row gating; browser-facing `?error=` inline; English copy → Task 5. ✓
- Tests across unit/integration/e2e + migration → Tasks 1-7. ✓

**Placeholder scan:** `<rev>` is intentionally a real revision id to be generated at implementation time (down_revision pinned to verified head). No TODO/TBD left.

**Type consistency:** `visible_clause(model, *, owner_id, allowed_slugs)`, `assert_can_mutate(record, user)`, `assert_name_available(db, model, *, name, owner_id, exclude_id)`, `parse_catalyst_form(form)`, `parse_membrane_form(form, *, frr_temp, frr_cd, frr_val)` — used consistently across Tasks 2-6.

**Known follow-up (out of scope, noted for awareness):** future seed migrations must not use `ON CONFLICT (name)` (the global unique is gone — use `ON CONFLICT` on the partial index predicate or check existence first).
