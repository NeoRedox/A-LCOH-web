"""Structural tests for the progress projector module.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1)
"""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.models.enums import OptimizationErrorCode, OptimizationState
from app.services.optimization_progress_projector import (
    ScenarioOptimizationProgress,
    SessionOptimizationProgress,
    _project_scenario,
)


def test_project_scenario_executing_state():
    """_project_scenario builds DTO with correct state and label."""
    run = MagicMock()
    run.id = uuid.uuid4()
    run.status = "executing"
    run.total_cases = 100
    run.completed_cases = 50
    run.failed_cases = 5
    run.started_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    run.completed_at = None
    run.error_code = None
    run.error_details = None

    scenario = MagicMock()
    scenario.id = uuid.uuid4()
    scenario.name = "Test Scenario"

    progress = _project_scenario(run, scenario)

    assert progress.state == OptimizationState.executing
    assert progress.total_cases == 100
    assert progress.completed_cases == 50
    assert progress.pct == 50.0
    assert "50" in progress.state_label


def test_project_scenario_failed_state_with_error():
    """_project_scenario sets error_code from run.error_code."""
    run = MagicMock()
    run.id = uuid.uuid4()
    run.status = "failed"
    run.total_cases = 10
    run.completed_cases = 3
    run.failed_cases = 7
    run.started_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    run.completed_at = datetime(2026, 1, 1, 1, 0, tzinfo=timezone.utc)
    run.error_code = "EXECUTION_ALL_FAILED"
    run.error_details = {"reason": "all cases errored"}

    scenario = MagicMock()
    scenario.id = uuid.uuid4()
    scenario.name = "Error Scenario"

    progress = _project_scenario(run, scenario)

    assert progress.state == OptimizationState.failed
    assert progress.error_code == OptimizationErrorCode.EXECUTION_ALL_FAILED
    assert progress.error_message == "all cases errored"
    assert progress.ended_at is not None
    assert progress.duration_seconds is not None


def test_dataclass_fields_exist():
    """SessionOptimizationProgress and ScenarioOptimizationProgress have expected fields."""
    import dataclasses
    session_fields = {f.name for f in dataclasses.fields(SessionOptimizationProgress)}
    scenario_fields = {f.name for f in dataclasses.fields(ScenarioOptimizationProgress)}

    assert "session_run_id" in session_fields
    assert "aggregate_pct" in session_fields
    assert "scenarios" in session_fields
    assert "state_label" in session_fields

    assert "scenario_id" in scenario_fields
    assert "pct" in scenario_fields
    assert "eta_seconds" in scenario_fields
    assert "state_label" in scenario_fields
