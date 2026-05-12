"""Integration tests for api_key_service.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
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


async def _make_user(db) -> User:
    u = User(
        email=f"keyuser-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


async def test_create_returns_full_token_once_and_persists_hash(db_session) -> None:
    user = await _make_user(db_session)
    rec, token = await api_key_service.create_api_key(
        db_session, user_id=user.id, name="my key", expires_at=None,
    )
    assert token.startswith("alcoh_") and len(token) == 6 + 64
    assert rec.key_prefix == token[6:14]
    assert rec.key_hash != token  # only hash persisted
    assert rec.revoked_at is None


async def test_verify_active_token_returns_record(db_session) -> None:
    user = await _make_user(db_session)
    rec, token = await api_key_service.create_api_key(
        db_session, user_id=user.id, name="k", expires_at=None,
    )
    await db_session.flush()
    found = await api_key_service.verify_token(db_session, token)
    assert found is not None and found.id == rec.id


async def test_verify_revoked_token_returns_none(db_session) -> None:
    user = await _make_user(db_session)
    rec, token = await api_key_service.create_api_key(
        db_session, user_id=user.id, name="k", expires_at=None,
    )
    await api_key_service.revoke_api_key(db_session, key_id=rec.id, user_id=user.id)
    await db_session.flush()
    assert await api_key_service.verify_token(db_session, token) is None


async def test_verify_unknown_token_returns_none(db_session) -> None:
    assert await api_key_service.verify_token(db_session, "alcoh_" + "0" * 64) is None


async def test_list_keys_excludes_other_users(db_session) -> None:
    u1, u2 = await _make_user(db_session), await _make_user(db_session)
    await api_key_service.create_api_key(db_session, user_id=u1.id, name="u1", expires_at=None)
    await api_key_service.create_api_key(db_session, user_id=u2.id, name="u2", expires_at=None)
    keys = await api_key_service.list_user_api_keys(db_session, user_id=u1.id)
    assert len(keys) == 1 and keys[0].name == "u1"
