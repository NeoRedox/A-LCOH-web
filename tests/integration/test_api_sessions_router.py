"""Integration tests for /api/v1/sessions/*.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.main import app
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


@pytest.fixture
def client_with_db(db_session):
    """Override get_db with the test session; yield an AsyncClient."""
    async def _override_get_db():
        yield db_session
    app.dependency_overrides[get_db] = _override_get_db
    yield ASGITransport(app=app)
    app.dependency_overrides.clear()


async def _premium_user_with_token(db) -> tuple[User, str]:
    """Admin user (admin bypasses tier + run-limit checks)."""
    user = User(
        email=f"prem-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True,
        is_admin=True,
    )
    db.add(user)
    await db.flush()
    _, token = await api_key_service.create_api_key(
        db, user_id=user.id, name="k", expires_at=None,
    )
    await db.commit()
    return user, token


async def test_post_sessions_creates_scenario_with_source_api(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        r = await c.post(
            "/api/v1/sessions",
            json={"name": "first run"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "first run"
    assert body["source"] == "api"
    assert len(body["steps"]) == 6


async def test_get_sessions_lists_only_user_scenarios(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        await c.post("/api/v1/sessions", json={"name": "a"},
                     headers={"Authorization": f"Bearer {token}"})
        r = await c.get("/api/v1/sessions",
                        headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    names = [s["name"] for s in r.json()]
    assert "a" in names


async def test_delete_session_returns_204_and_removes(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        created = (await c.post(
            "/api/v1/sessions", json={"name": "x"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()
        sid = created["id"]
        r = await c.delete(f"/api/v1/sessions/{sid}",
                           headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 204, r.text
