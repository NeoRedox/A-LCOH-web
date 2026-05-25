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
