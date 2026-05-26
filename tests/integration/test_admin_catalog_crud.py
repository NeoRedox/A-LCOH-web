"""Integration tests for admin-facing catalog CRUD (catalyst + membrane).

Proves Fix 1: admin save routes always produce is_system=True / owner_id=None,
regardless of whether the 'is_system' checkbox was included in the POST body.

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
from app.dependencies.admin import require_admin
from app.main import app
from app.models.catalyst import Catalyst
from app.models.membrane import Membrane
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


async def _admin_user(db) -> User:
    u = User(
        email=f"admin-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=True,
    )
    db.add(u)
    await db.flush()
    return u


def _admin_client(db_session, admin_user: User) -> ASGITransport:
    """Override get_db and require_admin for admin route tests."""
    async def _get_db():
        yield db_session

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[require_admin] = lambda: admin_user
    return ASGITransport(app=app)


async def test_admin_create_catalyst_produces_system_record(db_session) -> None:
    """Admin POST /admin/catalysts/save (no is_system field) yields is_system=True, owner_id=None.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    admin = await _admin_user(db_session)
    unique_name = f"AdminSysCat-{uuid.uuid4().hex[:8]}"
    form_data = {
        "name": unique_name,
        "exchange_current_298k": "1e-10",
        "hfr_growth_constant": "4e-7",
        "initial_loading": "1.5",
        "peak_dissolution": "6.4e-4",
        "contact_resistance": "0.03",
        "exchange_current_inf_60c": "4e-8",
        "potential_step_dissolution": "0.001",
        "shutdown_degradation_factor": "0.99",
        "cost_usd_per_g": "204", "recycling_fraction": "0.85",
        # deliberately omitting 'is_system' — should default to system record
    }
    transport = _admin_client(db_session, admin)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/admin/catalysts/save", data=form_data)
        assert r.status_code in (200, 303), (
            f"Expected redirect or success, got {r.status_code}"
        )
        row = (await db_session.execute(
            select(Catalyst).where(Catalyst.name == unique_name)
        )).scalar_one()
        assert row.is_system is True, "Admin-created catalyst must be a system record"
        assert row.owner_id is None, "Admin-created catalyst must have owner_id=None"
        # Cost must persist so the admin-created system catalyst is priceable.
        assert row.cost_usd_per_g == 204.0
        assert row.recycling_fraction == 0.85
    finally:
        app.dependency_overrides.clear()


async def test_admin_create_membrane_produces_system_record(db_session) -> None:
    """Admin POST /admin/membranes/save (no is_system field) yields is_system=True, owner_id=None.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    admin = await _admin_user(db_session)
    unique_name = f"AdminSysMem-{uuid.uuid4().hex[:8]}"
    form_data = {
        "name": unique_name,
        "initial_thickness_cm": "0.0125",
        "density_g_per_cm3": "1.97",
        "frr_temp": ["333", "343"],
        "frr_cd": ["1.0", "2.0"],
        "frr_val": ["3.5e-7", "2.1e-7"],
        # deliberately omitting 'is_system'
    }
    transport = _admin_client(db_session, admin)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/admin/membranes/save", data=form_data)
        assert r.status_code in (200, 303), (
            f"Expected redirect or success, got {r.status_code}"
        )
        row = (await db_session.execute(
            select(Membrane).where(Membrane.name == unique_name)
        )).scalar_one()
        assert row.is_system is True, "Admin-created membrane must be a system record"
        assert row.owner_id is None, "Admin-created membrane must have owner_id=None"
    finally:
        app.dependency_overrides.clear()
