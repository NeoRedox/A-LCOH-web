"""Integration tests for /api/v1/keys (session auth).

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
from app.dependencies.auth import get_current_user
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


@pytest.fixture
def client_authed_as(db_session):
    """Returns a function that, given a User, yields an authed AsyncClient transport."""
    async def _override_get_db():
        yield db_session

    def _set(user: User) -> ASGITransport:
        async def _override_get_user():
            return user
        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_current_user] = _override_get_user
        return ASGITransport(app=app)

    yield _set
    app.dependency_overrides.clear()


async def _make_user(db) -> User:
    u = User(
        email=f"u-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True,
    )
    db.add(u)
    await db.commit()
    return u


async def test_create_key_returns_full_token_once(
    db_session, client_authed_as,
) -> None:
    user = await _make_user(db_session)
    transport = client_authed_as(user)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.post("/api/v1/keys", json={"name": "first key"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["token"].startswith("alcoh_")
    assert body["name"] == "first key"
    assert body["key_prefix"] == body["token"][6:14]


async def test_list_keys_never_returns_token(
    db_session, client_authed_as,
) -> None:
    user = await _make_user(db_session)
    transport = client_authed_as(user)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        await c.post("/api/v1/keys", json={"name": "K1"})
        r = await c.get("/api/v1/keys")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    assert "token" not in rows[0]
    assert rows[0]["name"] == "K1"


async def test_delete_key_revokes_it(
    db_session, client_authed_as,
) -> None:
    user = await _make_user(db_session)
    transport = client_authed_as(user)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        created = (await c.post("/api/v1/keys", json={"name": "K"})).json()
        kid = created["id"]
        r = await c.delete(f"/api/v1/keys/{kid}")
    assert r.status_code == 204, r.text
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/api/v1/keys")
    assert r.json() == []  # revoked keys filtered out by GET
