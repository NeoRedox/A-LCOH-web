"""Tests for engine executor interface.
These tests validate the adapter layer, NOT the scientific engine itself.
"""
import pytest

from app.core.errors import UserFacingError
from app.engine.executor import StepExecutor, StepResult


def test_step_executor_validates_step_range_too_low():
    """Step number must be 1-6."""
    executor = StepExecutor(engine_base_path="/tmp/fake")
    with pytest.raises(ValueError, match="step_number must be between 1 and 6"):
        executor.run_step(step_number=0, inputs_by_step={})


def test_step_executor_validates_step_range_too_high():
    """Step number must be 1-6."""
    executor = StepExecutor(engine_base_path="/tmp/fake")
    with pytest.raises(ValueError, match="step_number must be between 1 and 6"):
        executor.run_step(step_number=7, inputs_by_step={})


def test_step_executor_validates_missing_prior_inputs():
    """Running step 3 requires committed inputs for steps 1 and 2.

    The executor surfaces this as a `UserFacingError` (rendered inline in
    the wizard UI per CLAUDE.md browser-facing rule), not a bare ValueError.
    """
    executor = StepExecutor(engine_base_path="/tmp/fake")
    with pytest.raises(UserFacingError, match="(?i)complete and commit step"):
        executor.run_step(step_number=3, inputs_by_step={1: {"some": "data"}})


def test_step_executor_step1_needs_no_prior():
    """Step 1 should not require prior inputs (only its own).

    With all required fields supplied, the executor should pass validation
    and fail only at engine execution (RuntimeError / KeyError / TypeError),
    NOT at the missing-inputs ValueError stage.
    """
    executor = StepExecutor(engine_base_path="/tmp/fake")
    with pytest.raises((RuntimeError, KeyError, TypeError)):
        executor.run_step(step_number=1, inputs_by_step={1: {
            "used_power_profile": "Generated",
            "plant_design_capacity_kw": "1000",
            "electricity_price_usd_kwh": "0.05",
        }})


def test_step_result_structure():
    """StepResult must have output_summary and artifacts."""
    result = StepResult(output_summary={"kpi": 1.0}, artifacts={"file.parquet": b"data"})
    assert result.output_summary["kpi"] == 1.0
    assert "file.parquet" in result.artifacts
    assert isinstance(result.artifacts["file.parquet"], bytes)


def test_step_result_default_empty_artifacts():
    """StepResult artifacts should default to empty dict."""
    result = StepResult(output_summary={"kpi": 1.0})
    assert result.artifacts == {}
