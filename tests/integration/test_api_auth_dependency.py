"""Integration tests for the get_current_api_user dependency.

Uses FastAPI's TestClient + a throwaway app that exposes a single endpoint
behind the dependency, to exercise every 401/403 branch.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.api_auth import get_current_api_user
from app.models.user import User
from app.services import api_key_service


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


def _build_test_app(db_session) -> FastAPI:
    app = FastAPI()

    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db

    @app.get("/probe")
    async def probe(user: User = Depends(get_current_api_user)):
        return {"user_id": str(user.id)}

    return app


async def test_missing_authorization_returns_401(db_session) -> None:
    app = _build_test_app(db_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/probe")
    assert r.status_code == 401


async def test_unknown_token_returns_401(db_session) -> None:
    app = _build_test_app(db_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/probe", headers={"Authorization": "Bearer alcoh_xx"})
    assert r.status_code == 401


async def test_premium_required_returns_403_for_free_user(
    db_session, monkeypatch,
) -> None:
    # Build a free-tier user and key; mock the tier resolver to return None.
    user = User(
        email=f"free-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    _, token = await api_key_service.create_api_key(
        db_session, user_id=user.id, name="k", expires_at=None,
    )
    await db_session.commit()

    # Patch the tier resolver inside the dependency module
    async def _no_tier(_db, _uid): return None
    monkeypatch.setattr("app.dependencies.api_auth.get_user_active_tier", _no_tier)

    app = _build_test_app(db_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/probe", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403
    assert "premium" in r.json()["detail"].lower()
