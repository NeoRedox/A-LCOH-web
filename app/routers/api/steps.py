"""/api/v1/sessions/{id}/steps/{n}/* — run (Task 7).

Result and commit endpoints will be added by Tasks 8-10.

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: O(1) per endpoint
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.api_auth import get_current_api_user
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.schemas.api_v1.inputs import STEP_INPUT_SCHEMAS
from app.schemas.api_v1.responses import StepResultResponse, StepStatus
from app.services.artifact_service import save_artifact
from app.services.step_service import commit_step, save_input_draft

router = APIRouter(tags=["steps"])

logger = logging.getLogger(__name__)


async def _scenario_for_user(
    db: AsyncSession, *, session_id: uuid.UUID, user_id: uuid.UUID,
) -> Scenario:
    """Fetch and authorise a scenario; 404 if not owned by user.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    s = await db.get(Scenario, session_id)
    if s is None or s.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return s


async def _step(
    db: AsyncSession, *, scenario_id: uuid.UUID, step_number: int,
) -> ScenarioStep:
    """Fetch the ScenarioStep row for (scenario, step_number); 404 if missing.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    stmt = select(ScenarioStep).where(
        ScenarioStep.scenario_id == scenario_id,
        ScenarioStep.step_number == step_number,
    )
    step = (await db.execute(stmt)).scalar_one_or_none()
    if step is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Step not found")
    return step


def _launch_engine(scenario_id: uuid.UUID, step_number: int) -> None:
    """Indirection so tests can monkeypatch the launch.

    Builds the inputs-by-step map from committed prior steps and the
    current draft inside its own DB session, then schedules the wizard's
    background engine task. Failures here are logged but never raised —
    the HTTP request has already returned 202.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(N) where N is the number of prior steps
    """
    async def _spawn() -> None:
        # Cyclomatic complexity: 4
        # Algorithmic complexity: O(N) where N is the number of prior steps
        from app.db import async_session_factory
        from app.engine.stages._engine_imports import get_engine_data_path
        from app.routers.wizard import (
            _collect_prior_inputs,
            _load_step1_csv,
            _run_engine_background,
        )

        try:
            async with async_session_factory() as db:
                stmt = select(ScenarioStep).where(
                    ScenarioStep.scenario_id == scenario_id,
                ).order_by(ScenarioStep.step_number)
                steps = list((await db.execute(stmt)).scalars().all())

                inputs_by_step = _collect_prior_inputs(steps, step_number)

                current = next(
                    (s for s in steps if s.step_number == step_number), None,
                )
                if current is not None and current.input_draft is not None:
                    inputs_by_step[step_number] = current.input_draft

                csv_bytes = None
                if step_number >= 1:
                    csv_bytes = await _load_step1_csv(db, scenario_id)

                engine_path = get_engine_data_path()
        except Exception:
            logger.exception(
                "Failed to prepare engine inputs for scenario=%s step=%s",
                scenario_id, step_number,
            )
            return

        await _run_engine_background(
            scenario_id, step_number, inputs_by_step, csv_bytes, engine_path,
        )

    asyncio.create_task(_spawn())


@router.post(
    "/sessions/{session_id}/steps/{step_number}/run",
    status_code=status.HTTP_202_ACCEPTED,
)
async def run_step(
    session_id: uuid.UUID,
    step_number: int,
    payload: dict[str, Any] = Body(...),
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Validate inputs, persist as input_draft, launch engine, return 202.

    Preconditions:
    - ``step_number`` must be in 1..5 (else 400).
    - For step_number >= 2, the previous step must be ``status='locked'``
      (else 409).
    - The current step must not already be ``status='running'`` (else 409).

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(1)
    """
    if step_number not in STEP_INPUT_SCHEMAS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "step_number must be in 1..5",
        )

    schema = STEP_INPUT_SCHEMAS[step_number]
    parsed = schema(**payload)  # raises 422 on validation error

    scenario = await _scenario_for_user(
        db, session_id=session_id, user_id=user.id,
    )
    step = await _step(db, scenario_id=scenario.id, step_number=step_number)

    if step_number >= 2:
        prev = await _step(
            db, scenario_id=scenario.id, step_number=step_number - 1,
        )
        if prev.status != "locked":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=(
                    f"Step {step_number - 1} must be committed "
                    f"before running step {step_number}"
                ),
            )

    if step.status == "running":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Step already running",
        )

    await save_input_draft(
        db,
        scenario_id=scenario.id,
        step_number=step_number,
        input_draft=parsed.model_dump(mode="json"),
    )
    step.status = "running"
    step.current_stage = None
    await db.commit()

    _launch_engine(scenario.id, step_number)

    return {
        "session_id": str(scenario.id),
        "step_number": step_number,
        "status": "running",
    }


@router.get(
    "/sessions/{session_id}/steps/{step_number}/result",
    response_model=StepResultResponse,
)
async def get_step_result(
    session_id: uuid.UUID, step_number: int,
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> StepResultResponse:
    """Poll step state. Maps DB status to API status enum.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1)
    """
    scenario = await _scenario_for_user(
        db, session_id=session_id, user_id=user.id,
    )
    step = await _step(
        db, scenario_id=scenario.id, step_number=step_number,
    )

    if step.status == "running":
        return StepResultResponse(
            status=StepStatus.running, step_number=step_number,
            current_stage=step.current_stage, stage_total=step_number,
        )
    if step.status in ("done", "locked") and step.output_summary is not None:
        return StepResultResponse(
            status=StepStatus.done, step_number=step_number,
            result=step.output_summary,
        )
    if step.status == "error":
        return StepResultResponse(
            status=StepStatus.error, step_number=step_number,
            error=getattr(step, "error_message", None) or "Engine failed",
        )
    return StepResultResponse(
        status=StepStatus.pending, step_number=step_number, result=None,
    )


@router.post("/sessions/{session_id}/steps/{step_number}/commit")
async def commit_step_endpoint(
    session_id: uuid.UUID, step_number: int,
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Commit a step (delegates to step_service.commit_step).

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    scenario = await _scenario_for_user(
        db, session_id=session_id, user_id=user.id,
    )
    step = await _step(db, scenario_id=scenario.id, step_number=step_number)
    if step.status != "done":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Step {step_number} must be 'done' before committing "
            f"(current: {step.status})",
        )
    await commit_step(db, scenario.id, step_number)
    await db.commit()
    return {"step_number": step_number, "status": step.status}


@router.post("/sessions/{session_id}/steps/1/profile-csv")
async def upload_step1_profile_csv(
    session_id: uuid.UUID,
    file: UploadFile = File(...),
    user: User = Depends(get_current_api_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Store the uploaded CSV as a ScenarioArtifact for step 1.

    Replaces any prior current CSV artifact for the same step (handled by
    ``save_artifact`` which deactivates previous current rows of the same
    type). Mirrors the wizard's contract: artifact_type ``"csv"``, stored
    filename ``"uploaded_profile.csv"`` regardless of the upload name.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is the CSV byte length
    """
    scenario = await _scenario_for_user(
        db, session_id=session_id, user_id=user.id,
    )
    step = await _step(db, scenario_id=scenario.id, step_number=1)
    raw: bytes = await file.read()
    original_filename: str = file.filename or "uploaded.csv"
    await save_artifact(
        db,
        scenario_id=scenario.id,
        step_id=step.id,
        step_number=1,
        filename="uploaded_profile.csv",
        data=raw,
        artifact_type="csv",
        content_type="text/csv",
    )
    await db.commit()
    return {"status": "uploaded", "filename": original_filename}
