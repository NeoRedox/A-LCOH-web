# app/services/deletion_service.py
"""Soft-delete sessions and scenarios with logical cascade.

Active optimization check prevents deletion while a run is in progress.
All list queries that show sessions/scenarios must filter `deleted_at IS NULL`.

# Cyclomatic complexity per function: documented inline
# Algorithmic complexity: O(1) UPDATE using SQL WHERE
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import OptimizationState
from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun


ACTIVE_STATES: frozenset[str] = frozenset(
    s.value for s in OptimizationState if not s.is_terminal()
)


class DeletionBlocked(Exception):
    """Raised when an operation is blocked from deletion.

    Attributes:
        error_code: One of "ACTIVE_OPTIMIZATION_BLOCKS_DELETE" or "LAST_SCENARIO_IN_SESSION"

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    def __init__(self, message: str, error_code: str) -> None:
        super().__init__(message)
        self.error_code = error_code


async def soft_delete_session(db: AsyncSession, session_id: uuid.UUID) -> None:
    """Soft-delete a session and all its child scenarios.

    Raises DeletionBlocked if the session has an active SessionOptimizationRun.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if await _session_has_active_opt(db, session_id):
        raise DeletionBlocked("Session has an active optimization.", error_code="ACTIVE_OPTIMIZATION_BLOCKS_DELETE")
    now = datetime.now(timezone.utc)
    await db.execute(
        update(Session)
        .where(Session.id == session_id)
        .values(deleted_at=now)
    )
    await db.execute(
        update(Scenario)
        .where(Scenario.session_id == session_id)
        .values(deleted_at=now)
    )
    await db.commit()


async def soft_delete_scenario(db: AsyncSession, scenario_id: uuid.UUID) -> None:
    """Soft-delete a single scenario.

    Raises DeletionBlocked if:
    - Scenario has an active OptimizationRun, OR
    - Scenario is the only non-deleted one in its session.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    if await _scenario_has_active_opt(db, scenario_id):
        raise DeletionBlocked("Scenario has an active optimization.", error_code="ACTIVE_OPTIMIZATION_BLOCKS_DELETE")
    if await _scenario_is_last_in_session(db, scenario_id):
        raise DeletionBlocked("Cannot delete the only scenario in a session.", error_code="LAST_SCENARIO_IN_SESSION")
    now = datetime.now(timezone.utc)
    await db.execute(
        update(Scenario)
        .where(Scenario.id == scenario_id)
        .values(deleted_at=now)
    )
    await db.commit()


async def _session_has_active_opt(db: AsyncSession, session_id: uuid.UUID) -> bool:
    """Return True if session has any non-terminal SessionOptimizationRun.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = (
        select(SessionOptimizationRun.id)
        .where(
            SessionOptimizationRun.session_id == session_id,
            SessionOptimizationRun.status.in_(ACTIVE_STATES),
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def _scenario_has_active_opt(db: AsyncSession, scenario_id: uuid.UUID) -> bool:
    """Return True if scenario has any non-terminal OptimizationRun.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = (
        select(OptimizationRun.id)
        .where(
            OptimizationRun.scenario_id == scenario_id,
            OptimizationRun.status.in_(ACTIVE_STATES),
        )
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def _scenario_is_last_in_session(db: AsyncSession, scenario_id: uuid.UUID) -> bool:
    """Return True if this is the only non-deleted scenario in its session.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    sc_result = await db.execute(
        select(Scenario.session_id).where(Scenario.id == scenario_id)
    )
    session_id = sc_result.scalar_one_or_none()
    if session_id is None:
        return False  # Scenario doesn't exist — let the caller handle it
    count_result = await db.execute(
        select(func.count(Scenario.id)).where(
            Scenario.session_id == session_id,
            Scenario.deleted_at.is_(None),
        )
    )
    return (count_result.scalar() or 0) <= 1
