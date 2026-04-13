"""Pydantic schemas for optimization API requests and responses.

Cyclomatic complexity: 0 (data models)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class OptimizationStartRequest(BaseModel):
    """Request body for POST /scenarios/{id}/optimize.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    objective: str = Field(default="min_lcoh", pattern="^(min_lcoh|max_nav)$")
    membrane_candidates: list[str] = Field(default_factory=lambda: [
        "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
    ])
    pressure_range_bar: list[float] = Field(default_factory=lambda: [
        1, 15, 30, 45, 60, 75, 90,
    ])
    mesh_points: int = Field(default=11, ge=5, le=20)
    modular_stack_unit: int = Field(default=25, ge=1)


class OptimizationStartResponse(BaseModel):
    """Response for POST /scenarios/{id}/optimize.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    run_id: str
    total_cases: int


class OptimizationStatusResponse(BaseModel):
    """Response for GET /optimization/{run_id}/status.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    status: str
    total_cases: int
    completed_cases: int
    failed_cases: int
    best_so_far: dict | None = None
    estimated_remaining_s: float | None = None


class SessionOptimizationStartResponse(BaseModel):
    """Response for POST /sessions/{id}/optimize.

    Cyclomatic complexity: 0
    Algorithmic complexity: O(1)
    """

    session_run_id: str
    runs: list[dict]
