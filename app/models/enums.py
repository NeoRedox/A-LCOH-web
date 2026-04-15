# app/models/enums.py
"""Shared optimization enums.

# Cyclomatic complexity: per-method documented inline
# Algorithmic complexity: O(1) per method
"""
from __future__ import annotations

from enum import Enum


class OptimizationState(str, Enum):
    """Explicit FSM states for OptimizationRun and SessionOptimizationRun."""

    created = "created"
    validating = "validating"
    meshing = "meshing"
    executing = "executing"
    selecting = "selecting"
    promoting = "promoting"
    completed = "completed"
    failed = "failed"
    partial = "partial"
    cancelled = "cancelled"
    # Session-only states: used exclusively by SessionOptimizationRun FSM path.
    # Not reachable from scenario-level (OptimizationRun) transitions.
    dispatching = "dispatching"
    orchestrating = "orchestrating"
    finalizing = "finalizing"

    def is_terminal(self) -> bool:
        """True if no further transitions are permitted.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        return self in _TERMINAL


_TERMINAL = frozenset({
    OptimizationState.completed,
    OptimizationState.failed,
    OptimizationState.partial,
    OptimizationState.cancelled,
})


class OptimizationErrorCode(str, Enum):
    """Stable enum of error codes surfaced to UI and consumed by tests."""

    TIER_CAP_EXCEEDED = "TIER_CAP_EXCEEDED"
    CASES_CAP_EXCEEDED = "CASES_CAP_EXCEEDED"
    USER_LOCK_ACTIVE = "USER_LOCK_ACTIVE"
    SCENARIO_NOT_READY = "SCENARIO_NOT_READY"
    MISSING_CSV_PROFILE = "MISSING_CSV_PROFILE"
    INVALID_STEP_CONFIG = "INVALID_STEP_CONFIG"
    MESH_GENERATION_FAILED = "MESH_GENERATION_FAILED"
    EXECUTION_ALL_FAILED = "EXECUTION_ALL_FAILED"
    PROMOTION_FAILED = "PROMOTION_FAILED"
    STATE_TIMEOUT = "STATE_TIMEOUT"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    ACTIVE_OPTIMIZATION_BLOCKS_DELETE = "ACTIVE_OPTIMIZATION_BLOCKS_DELETE"
    SCENARIO_DELETED = "SCENARIO_DELETED"
