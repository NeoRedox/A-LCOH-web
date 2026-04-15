# app/services/metrics_service.py
"""Access layer for system_metrics — self-calibrating performance figures.

Reads from DB with TTL cache in memory to avoid pounding DB on HTMX estimate
requests that fire on every keystroke.

Cyclomatic complexity: documented per function
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import time
from typing import Optional

from sqlalchemy import text

from app.config import get_settings
from app.tasks._sync_db import _get_sync_session

_CACHE_TTL_S: float = 60.0
_cache_value: Optional[float] = None
_cache_ts: float = 0.0


def _read_from_db() -> Optional[float]:
    """Return avg_case_seconds from system_metrics or None if absent.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    db = _get_sync_session()
    try:
        row = db.execute(
            text("SELECT value FROM system_metrics WHERE key = 'avg_case_seconds'")
        ).scalar()
        return float(row) if row is not None else None
    finally:
        db.close()


def get_avg_case_seconds() -> float:
    """Return the current avg case duration (seconds), DB-preferred.

    Uses an in-memory TTL cache (60 s) to limit DB round-trips on
    HTMX estimate endpoints that fire on every form change event.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1) amortized
    """
    global _cache_value, _cache_ts
    now = time.time()
    if _cache_value is not None and (now - _cache_ts) < _CACHE_TTL_S:
        return _cache_value

    db_value = _read_from_db()
    _cache_value = db_value if db_value is not None else get_settings().avg_case_seconds
    _cache_ts = now
    return _cache_value


def _cache_clear_for_test() -> None:
    """Test hook — reset cache state. Do not call from production code.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    global _cache_value, _cache_ts
    _cache_value = None
    _cache_ts = 0.0
