"""DTO projector: build ScenarioOptimizationProgress / SessionOptimizationProgress from DB.

Templates consume these DTOs — they never issue DB queries themselves.

# Cyclomatic complexity per function: documented inline
# Algorithmic complexity: O(S) where S = scenarios in session
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.enums import OptimizationErrorCode, OptimizationState
from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session_optimization import SessionOptimizationRun
from app.services.optimization_state_labels import label_for


@dataclass
class ScenarioOptimizationProgress:
    """Progress DTO for a single scenario's OptimizationRun.

    # Cyclomatic complexity: 0 (data class)
    # Algorithmic complexity: O(1)
    """

    scenario_id: uuid.UUID
    scenario_name: str
    run_id: Optional[uuid.UUID]
    state: OptimizationState
    state_label: str
    total_cases: int
    completed_cases: int
    failed_cases: int
    pct: float
    eta_seconds: Optional[int]
    error_code: Optional[OptimizationErrorCode]
    error_message: Optional[str]
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    duration_seconds: Optional[int]


@dataclass
class SessionOptimizationProgress:
    """Progress DTO for a full SessionOptimizationRun, aggregating all child scenarios.

    # Cyclomatic complexity: 0 (data class)
    # Algorithmic complexity: O(1) construction; O(S) when scenarios list is populated
    """

    session_run_id: uuid.UUID
    state: OptimizationState
    state_label: str
    scenarios: list[ScenarioOptimizationProgress] = field(default_factory=list)
    aggregate_pct: float = 0.0
    total_cases: int = 0
    completed_cases: int = 0
    failed_cases: int = 0
    eta_seconds: Optional[int] = None
    started_at: Optional[datetime] = None
    elapsed_seconds: int = 0
    error_code: Optional[OptimizationErrorCode] = None


async def project_session_progress(
    session_run_id: uuid.UUID,
    db: AsyncSession,
) -> SessionOptimizationProgress:
    """Load a SessionOptimizationRun and its child OptimizationRuns from DB,
    then project into a SessionOptimizationProgress DTO.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(S) where S = number of child scenarios
    """
    stmt = select(SessionOptimizationRun).where(
        SessionOptimizationRun.id == session_run_id
    )
    res = await db.execute(stmt)
    sr = res.scalar_one()

    stmt2 = (
        select(OptimizationRun, Scenario)
        .join(Scenario, Scenario.id == OptimizationRun.scenario_id)
        .where(OptimizationRun.session_run_id == session_run_id)
    )
    rows = (await db.execute(stmt2)).all()
    scenarios = [_project_scenario(run, sc) for run, sc in rows]

    total = sum(s.total_cases for s in scenarios)
    done = sum(s.completed_cases for s in scenarios)
    failed = sum(s.failed_cases for s in scenarios)
    agg_pct = (100.0 * done / total) if total else 0.0

    settings = get_settings()
    avg_s: float = getattr(settings, "avg_case_seconds", None) or 5.0
    workers: int = int(getattr(settings, "celery_worker_concurrency", None) or 8)
    eta: Optional[int] = None
    if sr.status == OptimizationState.orchestrating.value and done >= 5:
        remaining = max(0, total - done - failed)
        eta = int(remaining * avg_s / max(1, workers))

    elapsed = 0
    if sr.started_at:
        elapsed = int((datetime.now(timezone.utc) - sr.started_at).total_seconds())

    state = OptimizationState(sr.status)
    return SessionOptimizationProgress(
        session_run_id=sr.id,
        state=state,
        state_label=label_for(state, done, total),
        scenarios=scenarios,
        aggregate_pct=agg_pct,
        total_cases=total,
        completed_cases=done,
        failed_cases=failed,
        eta_seconds=eta,
        started_at=sr.started_at,
        elapsed_seconds=elapsed,
        error_code=OptimizationErrorCode(sr.error_code) if sr.error_code else None,
    )


def _project_scenario(
    run: OptimizationRun,
    scenario: Scenario,
) -> ScenarioOptimizationProgress:
    """Project a single (OptimizationRun, Scenario) pair into a ScenarioOptimizationProgress DTO.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    state = OptimizationState(run.status)
    pct = (100.0 * run.completed_cases / run.total_cases) if run.total_cases else 0.0

    settings = get_settings()
    eta: Optional[int] = None
    if state is OptimizationState.executing and run.completed_cases >= 5:
        avg_s: float = getattr(settings, "avg_case_seconds", None) or 5.0
        workers: int = int(getattr(settings, "celery_worker_concurrency", None) or 8)
        remaining = max(0, run.total_cases - run.completed_cases - run.failed_cases)
        eta = int(remaining * avg_s / max(1, workers))

    ended: Optional[datetime] = run.completed_at if state.is_terminal() else None
    dur: Optional[int] = None
    if run.started_at and ended:
        dur = int((ended - run.started_at).total_seconds())

    err_msg: Optional[str] = None
    if run.error_details:
        err_msg = run.error_details.get("reason") or run.error_details.get("scenario_name")

    return ScenarioOptimizationProgress(
        scenario_id=scenario.id,
        scenario_name=scenario.name,
        run_id=run.id,
        state=state,
        state_label=label_for(state, run.completed_cases, run.total_cases),
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        failed_cases=run.failed_cases,
        pct=pct,
        eta_seconds=eta,
        error_code=OptimizationErrorCode(run.error_code) if run.error_code else None,
        error_message=err_msg,
        started_at=run.started_at,
        ended_at=ended,
        duration_seconds=dur,
    )
