"""Shared synchronous SQLAlchemy session factory for Celery workers.

Celery workers run synchronously (psycopg2), not asyncpg. This module
provides a single module-level singleton engine and session factory shared
by all task modules.

Cyclomatic complexity: _get_sync_session = 2
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)

_sync_engine = None
_SyncSession: Optional[sessionmaker] = None


def _get_sync_session() -> Session:
    """Return a synchronous DB session for Celery workers.

    Lazily initialises the module-level engine on first call inside a worker
    process. The engine is shared across all invocations in the same process.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    global _sync_engine, _SyncSession
    if _SyncSession is None:
        from sqlalchemy import create_engine

        from app.config import get_settings
        settings = get_settings()
        sync_url: str = settings.database_url.replace(
            "postgresql+asyncpg", "postgresql+psycopg2",
        )
        _sync_engine = create_engine(sync_url)
        _SyncSession = sessionmaker(bind=_sync_engine)
    return _SyncSession()
