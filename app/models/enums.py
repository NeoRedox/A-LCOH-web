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
    # TODO 2026-04-15 — Session-only states (dispatching, orchestrating, finalizing)
    # will be added in Module 2 (SessionOptimizationRun FSM).
    # Expected inputs: session-level orchestration transitions.
    # Expected outputs: extended OptimizationState with 3 additional members.
    # Do NOT add them here until the session-level tests are written first (TDD).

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
