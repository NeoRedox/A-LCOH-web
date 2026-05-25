"""Async database session factory.

Provides the SQLAlchemy async engine and session factory for the application.
FastAPI endpoints use ``get_db`` as a dependency to obtain a session.

RLS integration: ``get_db`` accepts a ``Request`` and stores the caller's
identity in ``session.info["rls"]``. The ``_apply_rls_context`` listener
re-applies ``SET LOCAL`` GUCs at the start of every transaction so they
survive mid-request ``commit()`` calls and never leak across pooled
connections.
"""
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Optional

from fastapi import Request
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session as _SyncSession

from app.config import get_settings

_settings = get_settings()

engine = create_async_engine(
    _settings.database_url,
    echo=_settings.debug,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=10,
    max_overflow=5,
)

async_session_factory = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


# Re-applies the per-request RLS context at the start of EVERY transaction on a
# session carrying it (session.info["rls"]). SET LOCAL is transaction-scoped, so
# it auto-resets and never leaks across pooled connections. Owner-connected
# sessions (tests/worker/migrations) carry no "rls" key and are untouched.
# Cyclomatic complexity: 2
# Algorithmic complexity: O(1)
@event.listens_for(_SyncSession, "after_begin")
def _apply_rls_context(session, transaction, connection) -> None:
    ctx: Optional[dict[str, str]] = session.info.get("rls")
    if ctx is None:
        return
    connection.execute(
        text(
            "SELECT set_config('app.user_id', :u, true),"
            " set_config('app.is_admin', :a, true)"
        ),
        {"u": ctx["user_id"], "a": ctx["is_admin"]},
    )


async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield a DB session scoped to the current user via RLS GUCs.

    Stores identity in session.info; the after_begin listener applies it on
    every transaction. Anonymous → empty user_id → policy returns only system
    rows (fail-closed).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    user_id = getattr(request.state, "user_id", None) or ""
    is_admin = "true" if getattr(request.state, "rls_is_admin", False) else "false"
    async with async_session_factory() as session:
        session.info["rls"] = {"user_id": str(user_id), "is_admin": is_admin}
        try:
            yield session
        finally:
            await session.close()
