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
from typing import Optional, TypedDict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun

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
    progress: 'completed/total' string
    """

    type: str
    id: uuid.UUID
    parent_id: uuid.UUID
    label: str
    progress: str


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
        return ActiveOptimizationInfo(
            type="session",
            id=row.id,
            parent_id=row.session_id,
            label=row.name,
            progress=f"{row.runs_completed}/{row.total_runs}",
        )

    # 2. Check for active standalone scenario run
    row = (await db.execute(
        select(
            OptimizationRun.id,
            OptimizationRun.total_cases,
            OptimizationRun.completed_cases,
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
            progress=f"{row.completed_cases}/{row.total_cases}",
        )

    return None
