"""Redis-backed cache for engine stage outputs.

Stages 1 and 2 are deterministic functions of their inputs. Within a single
optimization run, the same combo of inputs → same result. Caching them
eliminates ~11x redundant work in the default mesh (308 cases, 28 unique
stage-2 inputs, 1 unique stage-1 input).

Cache is scoped per-run so results of one run cannot contaminate another,
and we don't need to deal with engine-version invalidation.

# Cyclomatic complexity: documented per function
# Algorithmic complexity: O(1) per lookup, O(K) for invalidation (K = keys matched)
"""
from __future__ import annotations

import hashlib
import json
import logging
import pickle
from typing import Any, Callable, TypeVar

import redis

from app.config import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_TTL_S: int = 60 * 60 * 6  # 6h — runs complete well before this

_redis: redis.Redis | None = None


def _get_redis() -> redis.Redis:
    """Return the module-level Redis client, creating it on first call.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    global _redis
    if _redis is None:
        _redis = redis.Redis.from_url(get_settings().redis_url)
    return _redis


def _hash_dict(d: dict[str, Any]) -> str:
    """Return a deterministic short hash of a dict.

    Sort-key serialization ensures insertion-order independence.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) in dict size
    """
    serialized = json.dumps(d, sort_keys=True, default=str)
    return hashlib.blake2b(serialized.encode(), digest_size=12).hexdigest()


def stage1_key(*, run_id: str, inputs: dict[str, Any]) -> str:
    """Deterministic Redis key for stage 1 output scoped to a run.

    Key format: lcoh:engine:stage1:<run_id>:<inputs_hash>

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) in input size
    """
    return f"lcoh:engine:stage1:{run_id}:{_hash_dict(inputs)}"


def stage2_key(
    *, run_id: str, stage1_key: str, membrane: str, pressure: float,
) -> str:
    """Deterministic Redis key for stage 2 output scoped to a run.

    Includes stage1_key in payload so stage-1 input changes invalidate stage-2.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    payload = f"{stage1_key}|{membrane}|{pressure}"
    h = hashlib.blake2b(payload.encode(), digest_size=12).hexdigest()
    return f"lcoh:engine:stage2:{run_id}:{h}"


def get_or_compute(
    key: str, factory: Callable[[], T], *, ttl_s: int = _DEFAULT_TTL_S,
) -> T:
    """Cache-aside: return cached value or compute, store, and return it.

    On Redis read failure: logs warning and falls through to factory.
    On Redis write failure: logs warning and returns the computed value uncached.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1) + O(factory)
    """
    r = _get_redis()
    try:
        cached = r.get(key)
    except redis.RedisError as e:
        logger.warning("Redis GET failed for %s: %s — skipping cache", key, e)
        cached = None
    if cached is not None:
        try:
            return pickle.loads(cached)  # noqa: S301 — internal pickle usage
        except (pickle.PickleError, EOFError):
            logger.warning("Stale/corrupt cache at %s — recomputing", key)
    value = factory()
    try:
        r.setex(key, ttl_s, pickle.dumps(value))
    except redis.RedisError as e:
        logger.warning("Redis SETEX failed for %s: %s — returning uncached", key, e)
    return value


def invalidate_run(run_id: str) -> int:
    """Delete all cache entries for a given run_id.

    Returns the number of keys deleted.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(K) in keys matched
    """
    r = _get_redis()
    pattern = f"lcoh:engine:*:{run_id}:*"
    keys = list(r.scan_iter(match=pattern, count=500))
    if not keys:
        return 0
    return int(r.delete(*keys))
