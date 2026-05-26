"""Shared DB->engine resolver: resolve_catalyst_engine_data / resolve_membrane_engine_data.

Centralizes the logic previously inlined in wizard.py so wizard, optimization and
Celery share one implementation. Fails closed when a catalyst has no price.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.core.errors import UserFacingError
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


async def _user(db) -> User:
    u = User(
        email=f"u-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def test_resolve_system_catalyst_includes_cost(db_session) -> None:
    user = await _user(db_session)
    data = await cs.resolve_catalyst_engine_data(db_session, "Iridium", user.id)
    assert data["name"] == "Iridium"
    assert data["cost_usd_per_g"] == 204.0
    assert data["recycling_fraction"] == 0.85


async def test_resolve_catalyst_not_found_fails_closed(db_session) -> None:
    user = await _user(db_session)
    with pytest.raises(UserFacingError):
        await cs.resolve_catalyst_engine_data(db_session, "No Such Catalyst", user.id)


async def test_resolve_catalyst_without_price_fails_closed(db_session) -> None:
    user = await _user(db_session)
    cat = Catalyst(
        name=f"Priceless-{uuid.uuid4()}", exchange_current_298k=1e-9, hfr_growth_constant=6e-7,
        initial_loading=2.0, peak_dissolution=7.8e-3, contact_resistance=0.04,
        exchange_current_inf_60c=5e-4, potential_step_dissolution=7.8e-3,
        shutdown_degradation_factor=0.99, cost_usd_per_g=None, recycling_fraction=None,
        is_system=False, owner_id=user.id,
    )
    db_session.add(cat)
    await db_session.flush()
    with pytest.raises(UserFacingError):
        await cs.resolve_catalyst_engine_data(db_session, cat.name, user.id)


async def test_resolve_system_membrane_returns_engine_dict(db_session) -> None:
    user = await _user(db_session)
    data = await cs.resolve_membrane_engine_data(db_session, "Nafion 115", user.id)
    assert data["name"] == "Nafion 115"
    assert "frr_data" in data
    assert data["initial_thickness_cm"] > 0
