"""Integration tests for catalyst/membrane ownership schema.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid
from typing import Optional

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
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


def _catalyst(name: str, *, owner_id: Optional[uuid.UUID], is_system: bool) -> Catalyst:
    return Catalyst(
        name=name, exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
        initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
        exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
        shutdown_degradation_factor=0.99, owner_id=owner_id, is_system=is_system,
    )


async def _make_user(db: AsyncSession) -> User:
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


# ---------------------------------------------------------------------------
# Membrane helpers and tests
# ---------------------------------------------------------------------------

def _membrane(name: str, *, owner_id: Optional[uuid.UUID], is_system: bool) -> Membrane:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    return Membrane(
        name=name,
        initial_thickness_cm=0.0125,
        density_g_per_cm3=1.97,
        frr_data=[{"temperature_k": 333, "current_density": 1, "frr": 3.5e-7}],
        owner_id=owner_id,
        is_system=is_system,
    )


async def test_membrane_check_constraint_rejects_inconsistent_rows(db_session) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    # is_system=True but owner_id set → must violate ck_membranes_is_system_owner
    a = await _make_user(db_session)
    db_session.add(_membrane("BadMembrane", owner_id=a.id, is_system=True))
    with pytest.raises(IntegrityError):
        await db_session.flush()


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


async def test_assert_name_available_allows_self_rename(db_session) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(log N) where N = total catalog rows
    from app.services import catalog_service as cs
    a = await _make_user(db_session)
    cat = _catalyst("MyPrivate", owner_id=a.id, is_system=False)
    db_session.add(cat)
    await db_session.flush()
    # exclude_id removes the row itself from the collision check → must NOT raise
    await cs.assert_name_available(
        db_session, Catalyst, name="MyPrivate", owner_id=a.id, exclude_id=cat.id,
    )


async def test_assert_name_available_blocks_own_duplicate(db_session) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(log N) where N = total catalog rows
    from app.services import catalog_service as cs
    a = await _make_user(db_session)
    db_session.add(_catalyst("Taken", owner_id=a.id, is_system=False))
    await db_session.flush()
    with pytest.raises(cs.CatalogValidationError) as exc_info:
        await cs.assert_name_available(
            db_session, Catalyst, name="Taken", owner_id=a.id, exclude_id=None,
        )
    assert exc_info.value.code == "name_taken"
