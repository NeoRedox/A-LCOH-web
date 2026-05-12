"""/api/v1/sessions/* - list, create, get, delete.

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: O(N) for list (N = sessions per user)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.api_auth import get_current_api_user
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.schemas.api_v1.responses import SessionResponse, SessionStepSummary
from app.services.scenario_service import create_scenario

router = APIRouter(tags=["sessions"])


def _to_response(s: Scenario, steps: list[ScenarioStep]) -> SessionResponse:
    """Build a SessionResponse from a Scenario + its steps.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    return SessionResponse(
        id=s.id,
        name=s.name,
        status=s.status,
        source=s.source,
        created_at=s.created_at,
        steps=[
            SessionStepSummary(
                step_number=st.step_number,
                status=st.status,
                has_result=st.output_summary is not None,
            )
            for st in sorted(steps, key=lambda x: x.step_number)
        ],
    )


@router.post(
    "/sessions",
    status_code=status.HTTP_201_CREATED,
    response_model=SessionResponse,
)
async def create_session(
    payload: dict[str, str | None] | None = None,
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    """Create a new API-sourced scenario.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    name = (payload or {}).get("name") or \
        f"API session {datetime.utcnow():%Y-%m-%d %H:%M}"
    scenario = await create_scenario(db, user_id=user.id, name=name)
    scenario.source = "api"
    await db.flush()
    steps = list((await db.execute(
        select(ScenarioStep).where(ScenarioStep.scenario_id == scenario.id)
    )).scalars().all())
    await db.commit()
    return _to_response(scenario, steps)


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionResponse]:
    """List the user's API scenarios (newest first).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    stmt = (
        select(Scenario)
        .where(
            Scenario.user_id == user.id,
            Scenario.source == "api",
            Scenario.deleted_at.is_(None),
        )
        .order_by(Scenario.created_at.desc())
    )
    scenarios = list((await db.execute(stmt)).scalars().all())
    results: list[SessionResponse] = []
    for s in scenarios:
        steps = list((await db.execute(
            select(ScenarioStep).where(ScenarioStep.scenario_id == s.id)
        )).scalars().all())
        results.append(_to_response(s, steps))
    return results


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    """Get one scenario by id. 404 if not owned by user.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    scenario = await db.get(Scenario, session_id)
    if scenario is None or scenario.user_id != user.id or \
            scenario.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    steps = list((await db.execute(
        select(ScenarioStep).where(ScenarioStep.scenario_id == scenario.id)
    )).scalars().all())
    return _to_response(scenario, steps)


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def delete_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a scenario the user owns.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    scenario = await db.get(Scenario, session_id)
    if scenario is None or scenario.user_id != user.id or \
            scenario.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    await db.execute(
        update(Scenario)
        .where(Scenario.id == session_id)
        .values(deleted_at=datetime.now(timezone.utc))
    )
    await db.commit()
