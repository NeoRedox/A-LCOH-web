"""Per-run cache hit/miss counters backed by Redis.

Used by the engine executor to track how often cached results are used.
Persisted to OptimizationRun.cache_stats (JSONB) when executing → selecting.

# Cyclomatic complexity: 1 per function
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from typing import Any

import redis

from app.config import get_settings


def _client() -> redis.Redis:
    """Return a Redis client from settings.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return redis.Redis.from_url(get_settings().redis_url, decode_responses=True)


def _key_hits(run_id: uuid.UUID) -> str:
    """# Cyclomatic complexity: 1 / O(1)"""
    return f"opt:cache:hits:{run_id}"


def _key_misses(run_id: uuid.UUID) -> str:
    """# Cyclomatic complexity: 1 / O(1)"""
    return f"opt:cache:misses:{run_id}"


def increment_hit(run_id: uuid.UUID) -> None:
    """Increment the hit counter for a run.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    r = _client()
    r.incr(_key_hits(run_id))


def increment_miss(run_id: uuid.UUID) -> None:
    """Increment the miss counter for a run.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    r = _client()
    r.incr(_key_misses(run_id))


def snapshot(run_id: uuid.UUID) -> dict[str, Any]:
    """Read current hit/miss counts and hit_rate for a run.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    r = _client()
    hits = int(r.get(_key_hits(run_id)) or 0)
    misses = int(r.get(_key_misses(run_id)) or 0)
    total = hits + misses
    hit_rate = hits / total if total > 0 else 0.0
    return {"hits": hits, "misses": misses, "hit_rate": hit_rate}


def delete(run_id: uuid.UUID) -> None:
    """Delete counters for a run (cleanup after persisting to DB).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    r = _client()
    r.delete(_key_hits(run_id), _key_misses(run_id))
