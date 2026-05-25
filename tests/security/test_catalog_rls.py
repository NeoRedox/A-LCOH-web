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
    await owner_session.commit()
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
        assert f"theirs-{tag}" not in names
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
        assert names == {f"sys-{tag}"}
    finally:
        await owner_session.execute(text("DELETE FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"})
        await owner_session.commit()
