"""CRUD service for Scenario and Session entities.

Provides async functions that operate on an ``AsyncSession`` passed by the
caller.  The caller is responsible for committing or rolling back the
transaction; functions here only ``flush`` when they need generated values
(e.g. server-side defaults).

Cyclomatic complexity annotations are included per function.
Algorithmic complexity: Included below each function.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session import Session

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_TOTAL_STEPS = 6
_FIRST_STEP_STATUS = "available"
_OTHER_STEP_STATUS = "disabled"


async def create_scenario(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: Optional[uuid.UUID] = None,
    name: Optional[str] = None,
    description: Optional[str] = None,
) -> Scenario:
    """Create a scenario and its 6 initial steps.

    Steps are created with statuses:
    - Step 1: 'available' (first step is always available)
    - Steps 2-6: 'disabled' (must complete prior steps first)

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    scenario = Scenario(
        user_id=user_id,
        session_id=session_id,
        name=name,
        description=description,
    )
    db.add(scenario)
    await db.flush()  # materialise scenario.id

    for step_number in range(1, _TOTAL_STEPS + 1):
        status = _FIRST_STEP_STATUS if step_number == 1 else _OTHER_STEP_STATUS
        step = ScenarioStep(
            scenario_id=scenario.id,
            step_number=step_number,
            status=status,
        )
        db.add(step)

    await db.flush()  # materialise step ids
    return scenario


async def get_scenario(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> Scenario | None:
    """Get a scenario by ID, eagerly loading steps.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        select(Scenario)
        .options(
            selectinload(Scenario.steps),
            selectinload(Scenario.session),
        )
        .where(Scenario.id == scenario_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def list_user_scenarios(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID | None = None,
) -> list[Scenario]:
    """List scenarios for a user, optionally filtered by session.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is the number of scenarios for the user
    """
    stmt = (
        select(Scenario)
        .options(selectinload(Scenario.steps))
        .where(Scenario.user_id == user_id, Scenario.deleted_at.is_(None))
        .order_by(Scenario.created_at.desc())
    )
    if session_id is not None:
        stmt = stmt.where(Scenario.session_id == session_id)

    result = await db.execute(stmt)
    return list(result.scalars().all())


async def create_session(
    db: AsyncSession,
    user_id: uuid.UUID,
    name: str,
    description: Optional[str] = None,
) -> Session:
    """Create a new session for a user.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    session_obj = Session(
        user_id=user_id,
        name=name,
        description=description,
    )
    db.add(session_obj)
    await db.flush()
    return session_obj


async def count_user_scenarios(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> int:
    """Count all scenarios belonging to a user (across all sessions).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(func.count()).select_from(Scenario).where(
            Scenario.user_id == user_id,
            Scenario.deleted_at.is_(None),
        )
    )
    return result.scalar_one()


async def count_user_runs_this_month(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> int:
    """Count step executions for a user in the current calendar month.

    A 'run' is any ScenarioStep that has been started (started_at IS NOT NULL)
    during the current month.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    result = await db.execute(
        select(func.count())
        .select_from(ScenarioStep)
        .join(Scenario, Scenario.id == ScenarioStep.scenario_id)
        .where(
            Scenario.user_id == user_id,
            ScenarioStep.started_at >= month_start,
        )
    )
    return result.scalar_one()


async def list_user_sessions(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> list[Session]:
    """List all sessions for a user.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is the number of sessions for the user
    """
    stmt = (
        select(Session)
        .where(Session.user_id == user_id, Session.deleted_at.is_(None))
        .order_by(Session.created_at.desc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())
