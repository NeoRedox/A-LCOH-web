"""Human labels for FSM states (English).

# Cyclomatic complexity: 3
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from app.models.enums import OptimizationState

STATE_LABELS = {
    OptimizationState.created:    "Queued",
    OptimizationState.validating: "Validating configuration",
    OptimizationState.meshing:    "Generating case mesh",
    OptimizationState.executing:  "Running cases",
    OptimizationState.selecting:  "Selecting best case",
    OptimizationState.promoting:  "Promoting to child scenario",
    OptimizationState.completed:  "Completed",
    OptimizationState.failed:     "Failed",
    OptimizationState.partial:    "Completed with errors",
    OptimizationState.cancelled:  "Cancelled",
    OptimizationState.dispatching: "Dispatching child runs",
    OptimizationState.orchestrating: "Orchestrating child runs",
    OptimizationState.finalizing: "Finalizing session",
}


def label_for(state: OptimizationState, completed: int = 0, total: int = 0) -> str:
    """Return human-readable label for a state, with progress for executing.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    base = STATE_LABELS.get(state, state.value)
    if state is OptimizationState.executing and total > 0:
        pct = int(100 * completed / total) if total else 0
        return f"{base} ({completed}/{total}, {pct}%)"
    return base
