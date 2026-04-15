# tests/test_optimization_enums.py
from app.models.enums import OptimizationState, OptimizationErrorCode


def test_optimization_state_members():
    expected = {
        "created", "validating", "meshing", "executing",
        "selecting", "promoting", "completed", "failed",
        "partial", "cancelled",
    }
    assert {s.value for s in OptimizationState} == expected


def test_optimization_state_is_terminal():
    assert OptimizationState.completed.is_terminal()
    assert OptimizationState.failed.is_terminal()
    assert OptimizationState.partial.is_terminal()
    assert OptimizationState.cancelled.is_terminal()
    assert not OptimizationState.validating.is_terminal()
    assert not OptimizationState.executing.is_terminal()


def test_optimization_error_code_values():
    expected = {
        "TIER_CAP_EXCEEDED", "CASES_CAP_EXCEEDED", "USER_LOCK_ACTIVE",
        "SCENARIO_NOT_READY", "MISSING_CSV_PROFILE", "INVALID_STEP_CONFIG",
        "MESH_GENERATION_FAILED", "EXECUTION_ALL_FAILED", "PROMOTION_FAILED",
        "STATE_TIMEOUT", "INTERNAL_ERROR", "ACTIVE_OPTIMIZATION_BLOCKS_DELETE",
        "SCENARIO_DELETED",
    }
    assert {c.value for c in OptimizationErrorCode} == expected
