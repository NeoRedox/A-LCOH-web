"""The catalyst-cost migration backfills the 3 system catalysts with the
prices/recycling fractions taken from the refcode cost libraries.

Runs against db-test (already migrated to head by the test runner).

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.catalyst import Catalyst

# (cost_usd_per_g, recycling_fraction) per refcode "{name} Cost Library.csv":
# cost = Total row "Cost by gram of catalyst ($USD/g)"; recycling = .iloc[0] of "Recycling (-)".
_EXPECTED: dict[str, tuple[float, float]] = {
    "Iridium": (204.0, 0.85),
    "Defended Iridium": (204.0, 0.8),
    "Amplifier": (90.0, 0.95),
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


@pytest.mark.parametrize("name", sorted(_EXPECTED))
async def test_system_catalyst_cost_backfilled(db_session, name: str) -> None:
    row = (await db_session.execute(
        select(Catalyst).where(Catalyst.name == name, Catalyst.is_system.is_(True))
    )).scalars().first()
    assert row is not None, f"system catalyst {name!r} should be seeded"
    cost, recycling = _EXPECTED[name]
    assert row.cost_usd_per_g == cost
    assert row.recycling_fraction == recycling
