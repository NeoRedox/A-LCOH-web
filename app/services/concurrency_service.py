# app/services/concurrency_service.py
"""Detect whether a user already has an active optimization.

Used to enforce the "one optimization per user at a time" rule.
Session-level runs are checked first (preferred); standalone scenario
runs are checked second.

Cyclomatic complexity: documented per function
Algorithmic complexity: O(1) with partial indexes ix_*_runs_active
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional, TypedDict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun


# FSM status → short label shown in the active-optimization banner.
_STATE_LABELS: dict[str, str] = {
    "pending":       "queued",
    "created":       "queued",
    "validating":    "validating",
    "meshing":       "meshing",
    "dispatching":   "dispatching",
    "orchestrating": "orchestrating",
    "executing":     "executing",
    "running":       "running",
    "selecting":     "selecting best case",
    "promoting":     "promoting",
    "finalizing":    "finalizing",
}


def _format_elapsed(started_at) -> str:
    """Return elapsed time since `started_at` as a compact string.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if started_at is None:
        return ""
    now = datetime.now(timezone.utc)
    delta = now - started_at
    total = int(delta.total_seconds())
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}m {total % 60:02d}s"
    return f"{total // 3600}h {(total % 3600) // 60:02d}m"

ACTIVE_STATUSES: tuple[str, ...] = (
    # Legacy statuses (pre-FSM runs still in DB)
    "pending", "running",
    # FSM-driven statuses (scenario-level)
    "created", "validating", "meshing", "executing", "selecting", "promoting",
    # FSM-driven statuses (session-level only)
    "dispatching", "orchestrating", "finalizing",
)


class ActiveOptimizationInfo(TypedDict):
    """Typed result for an active optimization run.

    type: 'scenario' | 'session'
    id: UUID of the run
    parent_id: scenario_id or session_id
    label: human-readable name of parent
    progress: outer counter ('completed/total scenarios' for session,
              'completed/total cases' for scenario)
    state: human-readable FSM phase ('executing', 'finalizing', …)
    elapsed: compact elapsed time since started_at ('1m 24s')
    case_progress: aggregated 'completed/total cases' across child runs;
                   only populated for session-level runs (None for scenario)
    """

    type: str
    id: uuid.UUID
    parent_id: uuid.UUID
    label: str
    progress: str
    state: str
    elapsed: str
    case_progress: Optional[str]


async def user_active_optimization(
    db: AsyncSession, user_id: uuid.UUID,
) -> Optional[ActiveOptimizationInfo]:
    """Return info on the user's active optimization, or None if none active.

    Checks session-level runs first, then standalone scenario runs.
    Returns the first match found.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1) with partial indexes ix_*_runs_active
    """
    # 1. Check for active session-level run
    row = (await db.execute(
        select(
            SessionOptimizationRun.id,
            SessionOptimizationRun.total_runs,
            SessionOptimizationRun.runs_completed,
            SessionOptimizationRun.status,
            SessionOptimizationRun.started_at,
            Session.id.label("session_id"),
            Session.name,
        )
        .join(Session, Session.id == SessionOptimizationRun.session_id)
        .where(
            Session.user_id == user_id,
            SessionOptimizationRun.status.in_(ACTIVE_STATUSES),
        )
        .limit(1)
    )).first()
    if row is not None:
        # Aggregate per-case progress across the session's child runs so the
        # banner shows live activity even while runs_completed/total_runs is
        # still 0/N (cases burn underneath each child run for several minutes).
        case_row = (await db.execute(
            select(
                func.coalesce(func.sum(OptimizationRun.completed_cases), 0),
                func.coalesce(func.sum(OptimizationRun.total_cases), 0),
            )
            .where(OptimizationRun.session_run_id == row.id)
        )).first()
        completed_cases = int(case_row[0] or 0)
        total_cases = int(case_row[1] or 0)
        case_progress: Optional[str] = (
            f"{completed_cases}/{total_cases} cases" if total_cases > 0 else None
        )
        return ActiveOptimizationInfo(
            type="session",
            id=row.id,
            parent_id=row.session_id,
            label=row.name,
            progress=f"{row.runs_completed}/{row.total_runs} scenarios",
            state=_STATE_LABELS.get(row.status, row.status),
            elapsed=_format_elapsed(row.started_at),
            case_progress=case_progress,
        )

    # 2. Check for active standalone scenario run
    row = (await db.execute(
        select(
            OptimizationRun.id,
            OptimizationRun.total_cases,
            OptimizationRun.completed_cases,
            OptimizationRun.status,
            OptimizationRun.started_at,
            Scenario.id.label("scenario_id"),
            Scenario.name,
        )
        .join(Scenario, Scenario.id == OptimizationRun.scenario_id)
        .join(Session, Session.id == Scenario.session_id)
        .where(
            Session.user_id == user_id,
            OptimizationRun.session_run_id.is_(None),
            OptimizationRun.status.in_(ACTIVE_STATUSES),
        )
        .limit(1)
    )).first()
    if row is not None:
        return ActiveOptimizationInfo(
            type="scenario",
            id=row.id,
            parent_id=row.scenario_id,
            label=row.name,
            progress=f"{row.completed_cases}/{row.total_cases} cases",
            state=_STATE_LABELS.get(row.status, row.status),
            elapsed=_format_elapsed(row.started_at),
            case_progress=None,
        )

    return None
