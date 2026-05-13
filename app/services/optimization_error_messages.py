# app/services/optimization_error_messages.py
"""Human-readable messages for OptimizationErrorCode values.

All user-facing strings are in English (app convention).

# Cyclomatic complexity: 2 per function
# Algorithmic complexity: O(1) lookup
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.enums import OptimizationErrorCode


@dataclass(frozen=True)
class ErrorMessage:
    title: str
    description: str
    severity: str  # "error" | "warning"
    action_hint: str = ""


_TEMPLATES: dict[OptimizationErrorCode, ErrorMessage] = {
    OptimizationErrorCode.TIER_CAP_EXCEEDED: ErrorMessage(
        title="Scenario limit exceeded",
        description="Your {tier_slug} plan allows up to {max_allowed} scenarios per optimization; you selected {requested}.",
        severity="error",
        action_hint="Upgrade your plan or reduce the number of selected scenarios.",
    ),
    OptimizationErrorCode.CASES_CAP_EXCEEDED: ErrorMessage(
        title="Mesh too large",
        description="This configuration would generate {estimated_cases} cases (cap: {hard_cap}).",
        severity="error",
        action_hint="Reduce mesh_points, pressure range, or membrane candidates.",
    ),
    OptimizationErrorCode.USER_LOCK_ACTIVE: ErrorMessage(
        title="Another optimization is running",
        description="You already have an active optimization. Only one is allowed at a time.",
        severity="warning",
        action_hint="Wait for it to finish or cancel it first.",
    ),
    OptimizationErrorCode.SCENARIO_NOT_READY: ErrorMessage(
        title="Scenario not ready",
        description="Scenario {scenario_name} has incomplete steps.",
        severity="error",
        action_hint="Complete all 6 wizard steps before optimizing.",
    ),
    OptimizationErrorCode.MISSING_CSV_PROFILE: ErrorMessage(
        title="Missing profile CSV",
        description="Scenario {scenario_name} has profile_kind=customized but no CSV file uploaded.",
        severity="error",
        action_hint="Upload a CSV profile or switch to a preset.",
    ),
    OptimizationErrorCode.INVALID_STEP_CONFIG: ErrorMessage(
        title="Invalid configuration",
        description="Optimization config failed validation: {reason}",
        severity="error",
    ),
    OptimizationErrorCode.MESH_GENERATION_FAILED: ErrorMessage(
        title="Mesh generation failed",
        description="Could not build the case mesh: {reason}",
        severity="error",
    ),
    OptimizationErrorCode.EXECUTION_ALL_FAILED: ErrorMessage(
        title="All cases failed",
        description="Every case in the mesh errored out. No best case to select.",
        severity="error",
    ),
    OptimizationErrorCode.PROMOTION_FAILED: ErrorMessage(
        title="Promotion failed",
        description="Could not clone the winning case into a child scenario: {reason}",
        severity="error",
    ),
    OptimizationErrorCode.STATE_TIMEOUT: ErrorMessage(
        title="Timed out",
        description="Stage {state} exceeded its timeout ({timeout_seconds}s).",
        severity="error",
    ),
    OptimizationErrorCode.INTERNAL_ERROR: ErrorMessage(
        title="Internal error",
        description="An unexpected error occurred. Please retry or contact support.",
        severity="error",
    ),
    OptimizationErrorCode.ACTIVE_OPTIMIZATION_BLOCKS_DELETE: ErrorMessage(
        title="Cannot delete while optimizing",
        description="An optimization is currently running on this resource.",
        severity="warning",
        action_hint="Cancel the optimization before deleting.",
    ),
    OptimizationErrorCode.SCENARIO_DELETED: ErrorMessage(
        title="Scenario deleted",
        description="This scenario was deleted while the optimization was running.",
        severity="warning",
    ),
}


def get_error_message(
    code: OptimizationErrorCode,
    details: dict[str, Any],
) -> ErrorMessage:
    """Return an ErrorMessage with interpolated details.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    template = _TEMPLATES[code]
    try:
        desc = template.description.format(**details)
    except (KeyError, IndexError):
        desc = template.description
    return ErrorMessage(
        title=template.title,
        description=desc,
        severity=template.severity,
        action_hint=template.action_hint,
    )
