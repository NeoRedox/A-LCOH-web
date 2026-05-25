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


def _override(db_session, user):
    async def _get_db():
        yield db_session
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_paid] = lambda: user


async def test_new_catalyst_form_renders_for_paid_user(db_session) -> None:
    user = User(email=f"p-{uuid.uuid4()}@test.local",
                password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
                is_active=True, is_admin=False)
    db_session.add(user)
    await db_session.flush()
    _override(db_session, user)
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


async def test_new_membrane_form_renders_for_paid_user(db_session) -> None:
    user = User(email=f"p-{uuid.uuid4()}@test.local",
                password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
                is_active=True, is_admin=False)
    db_session.add(user)
    await db_session.flush()
    _override(db_session, user)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/membranes/new")
        assert r.status_code == 200
        assert 'action="/membranes/save"' in r.text
        assert 'name="frr_temp"' in r.text  # FRR grid present
        assert 'name="is_system"' not in r.text
        assert 'name="min_tier_slug"' not in r.text
    finally:
        app.dependency_overrides.clear()
