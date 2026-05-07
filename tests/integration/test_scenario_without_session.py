"""Integration: create_scenario sin session_id (flujo Free tier).

Verifica que un usuario sin Session (no Premium) pueda crear escenarios
sueltos (session_id NULL), conforme al spec del producto.

Bug reproducido (mayo 2026): scenarios.session_id en la DB tiene NOT NULL,
pero el modelo SQLAlchemy lo declara nullable=True. Schema drift.

# Cyclomatic complexity: 1 (módulo)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.user import User
from app.services.scenario_service import create_scenario


@pytest.fixture
async def db_session():
    """AsyncSession sobre db-test, con rollback al final.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def test_create_scenario_without_session_succeeds(db_session) -> None:
    """Usuario Free (sin Session) crea scenario sin error; session_id queda NULL.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user = User(
        email=f"free-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        display_name="Free Test User",
        is_active=True,
        is_admin=False,
    )
    db_session.add(user)
    await db_session.flush()

    scenario = await create_scenario(db_session, user.id)
    await db_session.flush()

    assert scenario.id is not None
    assert scenario.session_id is None
    assert scenario.user_id == user.id
