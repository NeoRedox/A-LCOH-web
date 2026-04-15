"""Tests for the per-run Redis cache metrics service.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
import uuid


def test_metrics_increment_and_read(redis_fixture):
    """increment_hit, increment_miss, snapshot work correctly.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.engine_cache_metrics import (
        increment_hit,
        increment_miss,
        snapshot,
    )

    run_id = uuid.uuid4()
    increment_hit(run_id)
    increment_hit(run_id)
    increment_miss(run_id)
    snap = snapshot(run_id)
    assert snap["hits"] == 2
    assert snap["misses"] == 1
    assert abs(snap["hit_rate"] - 2 / 3) < 1e-6
