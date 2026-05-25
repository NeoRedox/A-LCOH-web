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
    unique_name = f"PrivCat-{uuid.uuid4().hex[:8]}"
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/catalysts/save", data={**_CAT_FORM, "name": unique_name})
        assert r.status_code == 303
        row = (await db_session.execute(
            select(Catalyst).where(Catalyst.name == unique_name)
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


# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
async def test_owner_can_delete_own_catalyst(db_session) -> None:
    user = await _user(db_session)
    cat = Catalyst(name="ToDelete", exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                   initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                   exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                   shutdown_degradation_factor=0.99, owner_id=user.id, is_system=False)
    db_session.add(cat)
    await db_session.flush()
    cat_id = cat.id
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post(f"/catalysts/{cat_id}/delete")
        assert r.status_code == 303
        assert (await db_session.get(Catalyst, cat_id)) is None
    finally:
        app.dependency_overrides.clear()


# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
async def test_user_cannot_delete_other_users_catalyst(db_session) -> None:
    owner = await _user(db_session)
    other = await _user(db_session)
    cat = Catalyst(name="NotYours", exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                   initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                   exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                   shutdown_degradation_factor=0.99, owner_id=owner.id, is_system=False)
    db_session.add(cat)
    await db_session.flush()
    cat_id = cat.id
    transport = _client(db_session, other)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post(f"/catalysts/{cat_id}/delete")
        assert r.status_code == 303
        assert "error=forbidden" in r.headers["location"]
        assert (await db_session.get(Catalyst, cat_id)) is not None  # not deleted
    finally:
        app.dependency_overrides.clear()
