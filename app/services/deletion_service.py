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

from sqlalchemy import select, update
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
    """Raised when an active optimization prevents deletion.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """


async def soft_delete_session(db: AsyncSession, session_id: uuid.UUID) -> None:
    """Soft-delete a session and all its child scenarios.

    Raises DeletionBlocked if the session has an active SessionOptimizationRun.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if await _session_has_active_opt(db, session_id):
        raise DeletionBlocked("Session has an active optimization.")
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

    Raises DeletionBlocked if the scenario has an active OptimizationRun.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if await _scenario_has_active_opt(db, scenario_id):
        raise DeletionBlocked("Scenario has an active optimization.")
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
