"""Tests for engine_cache_service — Redis-backed stage output cache.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_stage1_key_is_deterministic():
    """stage1_key returns same key for same run_id and inputs.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.engine_cache_service import stage1_key

    inputs = {"power_profile_type": "Generated", "max_power_kw": 100}
    k1 = stage1_key(run_id="r1", inputs=inputs)
    k2 = stage1_key(run_id="r1", inputs=inputs)
    assert k1 == k2
    assert k1.startswith("lcoh:engine:stage1:r1:")


def test_stage2_key_differs_by_membrane_pressure():
    """stage2_key produces different keys for different membrane or pressure values.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.engine_cache_service import stage2_key

    k1 = stage2_key(run_id="r1", stage1_key="s1", membrane="Nafion 212", pressure=30.0)
    k2 = stage2_key(run_id="r1", stage1_key="s1", membrane="Gore 80", pressure=30.0)
    k3 = stage2_key(run_id="r1", stage1_key="s1", membrane="Nafion 212", pressure=60.0)
    assert k1 != k2
    assert k1 != k3


def test_get_or_compute_calls_factory_once(redis_fixture):
    """get_or_compute calls factory exactly once on repeated calls with same key.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.engine_cache_service import get_or_compute

    calls = []

    def factory():
        calls.append(1)
        return {"x": 42}

    # Use a unique key to avoid test pollution
    key = f"test:get_or_compute:{id(factory)}"
    v1 = get_or_compute(key, factory, ttl_s=60)
    v2 = get_or_compute(key, factory, ttl_s=60)
    assert v1 == v2 == {"x": 42}
    assert len(calls) == 1


def test_invalidate_run_deletes_run_keys(redis_fixture):
    """invalidate_run deletes all cache keys scoped to the given run_id.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.engine_cache_service import get_or_compute, invalidate_run, stage1_key

    run_id = "test-run-invalidate"
    inputs = {"max_power_kw": 500}
    key = stage1_key(run_id=run_id, inputs=inputs)

    # Populate cache
    get_or_compute(key, lambda: {"data": "value"}, ttl_s=60)
    assert redis_fixture.get(key) is not None

    # Invalidate
    deleted = invalidate_run(run_id)
    assert deleted >= 1
    assert redis_fixture.get(key) is None
