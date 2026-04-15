# tests/test_executor_timing.py
"""Verify per-stage timing instrumentation is present in executor.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect
from pathlib import Path


def test_executor_has_stage_timing_logs():
    """_execute_pipeline contains stage_timing log entries for all 5 stages.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = Path("app/engine/executor.py").read_text()
    for stage in range(1, 6):
        assert f"stage_timing stage={stage}" in source, (
            f"Missing stage_timing log for stage {stage}"
        )


def test_executor_uses_time_monotonic():
    """executor.py imports time and uses time.monotonic for timing.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = Path("app/engine/executor.py").read_text()
    assert "time.monotonic()" in source


def test_run_optimization_case_writes_started_at():
    """run_optimization_case.py writes started_at timestamp.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = Path("app/tasks/run_optimization_case.py").read_text()
    assert "case.started_at" in source


def test_run_optimization_case_writes_completed_at():
    """run_optimization_case.py writes completed_at timestamp.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    source = Path("app/tasks/run_optimization_case.py").read_text()
    assert "case.completed_at" in source
