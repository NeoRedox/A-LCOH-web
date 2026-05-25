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


async def _mk(db, name: str, owner_id: uuid.UUID | None, is_system: bool) -> None:
    """Insert a minimal Catalyst row for testing visibility.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db.add(Catalyst(name=name, exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                    initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                    exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                    shutdown_degradation_factor=0.99, owner_id=owner_id, is_system=is_system))


async def test_visible_clause_includes_own_excludes_others(db_session) -> None:
    a = User(email=f"a-{uuid.uuid4()}@t.local", password_hash="x" * 60, is_active=True, is_admin=False)
    b = User(email=f"b-{uuid.uuid4()}@t.local", password_hash="x" * 60, is_active=True, is_admin=False)
    db_session.add_all([a, b]); await db_session.flush()
    tag = uuid.uuid4().hex[:6]
    await _mk(db_session, f"sys-{tag}", None, True)
    await _mk(db_session, f"mine-{tag}", a.id, False)
    await _mk(db_session, f"theirs-{tag}", b.id, False)
    await db_session.flush()

    # allowed_slugs=[] exercises the `min_tier_slug IS NULL` arm of visible_clause
    # (i.e. no tier-rank gating applies).  The ownership dimension — system items
    # and the calling user's own private items are visible; other users' private
    # items are not — is what this test verifies.  Tier-rank gating is covered by
    # unit tests in tests/unit/test_catalog_service.py.
    rows = (await db_session.execute(
        select(Catalyst.name).where(
            cs.visible_clause(Catalyst, owner_id=a.id, allowed_slugs=[]),
            Catalyst.name.like(f"%-{tag}"),
        )
    )).scalars().all()
    assert f"sys-{tag}" in rows
    assert f"mine-{tag}" in rows
    assert f"theirs-{tag}" not in rows
