# tests/test_metrics_service.py
"""Tests for metrics_service — avg_case_seconds lookup with TTL cache.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
import pytest
from unittest.mock import patch
from app.services import metrics_service


def test_get_avg_case_seconds_returns_config_default_when_no_db_row(monkeypatch):
    """When system_metrics has no row, falls back to settings.avg_case_seconds.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("LCOH_AVG_CASE_SECONDS", "13.0")
    metrics_service._cache_clear_for_test()
    with patch.object(metrics_service, "_read_from_db", return_value=None):
        assert metrics_service.get_avg_case_seconds() == 13.0


def test_get_avg_case_seconds_prefers_db_value(monkeypatch):
    """When system_metrics has a row, DB value is used (ignoring config).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    metrics_service._cache_clear_for_test()
    with patch.object(metrics_service, "_read_from_db", return_value=10.5):
        assert metrics_service.get_avg_case_seconds() == 10.5


def test_get_avg_case_seconds_uses_cache_within_ttl():
    """Second call within TTL does NOT hit DB (call count stays 1).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    metrics_service._cache_clear_for_test()
    with patch.object(metrics_service, "_read_from_db", return_value=11.0) as m:
        metrics_service.get_avg_case_seconds()
        metrics_service.get_avg_case_seconds()
        assert m.call_count == 1
