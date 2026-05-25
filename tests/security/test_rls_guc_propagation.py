"""Security: get_db applies app.user_id / app.is_admin on every transaction.

Each test creates a local async engine (NullPool) and patches
app.db.async_session_factory so that get_db uses the per-test engine.
This avoids cross-loop connection-pool failures that arise when the global
engine's pooled connections are reused across pytest function-scoped event loops.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.db as _db_module
from app.config import get_settings
from app.db import get_db

pytestmark = pytest.mark.security


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fake_request(user_id: str | None, is_admin: bool) -> SimpleNamespace:
    return SimpleNamespace(state=SimpleNamespace(user_id=user_id, rls_is_admin=is_admin))


async def _guc(session: AsyncSession) -> tuple[str, str]:
    """Read the current RLS GUCs from the active transaction.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    row = (await session.execute(
        text(
            "SELECT current_setting('app.user_id', true),"
            " current_setting('app.is_admin', true)"
        )
    )).one()
    return row[0], row[1]


# ---------------------------------------------------------------------------
# Fixture: fresh engine per test (NullPool → no cross-loop connection sharing)
# ---------------------------------------------------------------------------

@pytest.fixture
async def patched_session_factory(monkeypatch):
    """Replace app.db.async_session_factory with one backed by a NullPool engine.

    NullPool ensures no connection is held between SQLAlchemy calls, so each
    test's event loop never receives a socket from a previous loop.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    settings = get_settings()
    local_engine = create_async_engine(
        settings.database_url,
        echo=False,
        poolclass=NullPool,
    )
    local_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(_db_module, "async_session_factory", local_factory)
    yield local_factory
    await local_engine.dispose()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

async def test_get_db_sets_guc_and_survives_commit(patched_session_factory) -> None:
    uid = str(uuid.uuid4())
    gen = get_db(_fake_request(uid, False))
    session = await gen.__anext__()
    try:
        assert await _guc(session) == (uid, "false")
        await session.commit()
        assert await _guc(session) == (uid, "false")  # listener re-applied after new tx
    finally:
        await gen.aclose()


async def test_get_db_anonymous_sets_empty_user(patched_session_factory) -> None:
    gen = get_db(_fake_request(None, False))
    session = await gen.__anext__()
    try:
        uid, adm = await _guc(session)
        assert uid == "" and adm == "false"
    finally:
        await gen.aclose()
