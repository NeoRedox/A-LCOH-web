"""Wizard routes: step viewing, draft saving, execution, and committing.

Cyclomatic complexity annotations are included per function.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.engine.executor import StepExecutor
from app.models.user import User
from app.services.scenario_service import get_scenario
from app.services.step_service import (
    commit_step,
    get_step,
    invalidate_subsequent_steps,
    save_input_draft,
    update_step_status,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["wizard"])
templates = Jinja2Templates(directory="app/templates")

_STEP_TEMPLATES: dict[int, str] = {
    1: "wizard/step1.html",
    2: "wizard/step2.html",
    3: "wizard/step3.html",
    4: "wizard/step4.html",
    5: "wizard/step5.html",
    6: "wizard/step6.html",
}

_MAX_STEP = 6


async def _collect_form_data(request: Request) -> dict[str, Any]:
    """Extract form data from the request as a plain dict.

    Filters out empty string values to avoid storing blanks in the draft.

    # Cyclomatic complexity: 3
    """
    form = await request.form()
    data: dict[str, Any] = {}
    for key, value in form.items():
        if key == "scenario_id":
            continue
        str_value = str(value).strip() if value else ""
        if str_value:
            data[key] = str_value
    return data


def _collect_prior_inputs(
    scenario_steps: list[Any],
    up_to_step: int,
) -> dict[int, dict[str, Any]]:
    """Gather committed input_snapshot from all prior steps that have one.

    A step retains its ``input_snapshot`` even when its status changes to
    'dirty' (user editing) or 'needs_rerun' (cascade invalidation).  We
    collect from any prior step that has a snapshot, regardless of status.

    # Cyclomatic complexity: 3
    """
    inputs_by_step: dict[int, dict[str, Any]] = {}
    for s in scenario_steps:
        if s.step_number < up_to_step and s.input_snapshot:
            inputs_by_step[s.step_number] = s.input_snapshot
    return inputs_by_step


@router.get("/scenarios/{scenario_id}/steps/{step_number}", response_class=HTMLResponse)
async def view_step(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    edit: int = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the wizard step template.

    Query params:
        edit: if 1, unlocks a locked step for editing.

    # Cyclomatic complexity: 6
    """
    if step_number < 1 or step_number > _MAX_STEP:
        raise HTTPException(status_code=404, detail="Invalid step number")

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        raise HTTPException(status_code=404, detail="Scenario not found")

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        raise HTTPException(status_code=404, detail="Step not found")

    editing = bool(edit) and step.status in ("locked", "dirty")

    # Cancel edit: when a dirty step is viewed without ?edit=1, restore
    # it to locked status.  The input_draft is preserved so the user can
    # resume editing later.
    if not editing and step.status == "dirty" and step.input_snapshot:
        step.status = "locked"
        await db.commit()

    template_name = _STEP_TEMPLATES[step_number]

    # When editing a locked step, prefer input_draft (cached edits) over
    # input_snapshot.  input_draft may contain modifications the user
    # started but didn't commit; falling back to input_snapshot shows the
    # last committed values.
    if editing and step.input_draft:
        draft: dict[str, Any] = step.input_draft
    elif step.status == "locked" and not editing:
        draft = step.input_snapshot or step.input_draft or {}
    else:
        draft = step.input_draft or {}

    return templates.TemplateResponse(
        template_name,
        {
            "request": request,
            "user": user,
            "scenario": scenario,
            "steps": scenario.steps,
            "step": step,
            "step_number": step_number,
            "scenario_id": scenario_id,
            "draft": draft,
            "editing": editing,
        },
    )


@router.post("/scenarios/{scenario_id}/steps/{step_number}/draft")
async def save_draft(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Save form data as input_draft (HTMX endpoint).

    # Cyclomatic complexity: 3
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        raise HTTPException(status_code=404, detail="Scenario not found")

    form_data = await _collect_form_data(request)

    try:
        await save_input_draft(db, scenario_id, step_number, form_data)
        await db.commit()
    except ValueError as exc:
        logger.error("Failed to save draft: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))

    return HTMLResponse(
        '<div class="alert alert-success alert-dismissible fade show py-1 px-2" role="alert">'
        "Draft saved."
        '<button type="button" class="btn-close btn-sm" data-bs-dismiss="alert"></button>'
        "</div>"
    )


@router.post("/scenarios/{scenario_id}/steps/{step_number}/run")
async def run_step(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Execute a step and return results as HTMX partial.

    Since the engine is not yet connected, this catches NotImplementedError
    and returns a mock result for development purposes.

    # Cyclomatic complexity: 5
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        raise HTTPException(status_code=404, detail="Scenario not found")

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        raise HTTPException(status_code=404, detail="Step not found")

    # Save the current form data as draft before running
    form_data = await _collect_form_data(request)
    if form_data:
        await save_input_draft(db, scenario_id, step_number, form_data)

    # Mark step as running
    now = datetime.now(timezone.utc)
    await update_step_status(
        db, scenario_id, step_number, "running", started_at=now
    )
    await db.commit()

    # Collect prior step inputs
    inputs_by_step = _collect_prior_inputs(scenario.steps, step_number)
    inputs_by_step[step_number] = step.input_draft or {}

    # Attempt to run the engine
    try:
        from app.config import get_settings

        settings = get_settings()
        executor = StepExecutor(engine_base_path=settings.engine_base_path)
        result = executor.run_step(step_number, inputs_by_step)
        output_summary = result.output_summary
    except NotImplementedError:
        # Engine not yet connected: return mock result for development
        logger.info(
            "Engine not implemented for step %d, using mock result",
            step_number,
        )
        output_summary = {
            "status": "mock",
            "message": "Engine not yet connected",
        }

    # Update step with results
    ended = datetime.now(timezone.utc)
    await update_step_status(
        db,
        scenario_id,
        step_number,
        "ready_to_commit",
        output_summary=output_summary,
        ended_at=ended,
    )
    await db.commit()

    # Re-fetch step to get updated data
    step = await get_step(db, scenario_id, step_number)

    return templates.TemplateResponse(
        "components/step_results.html",
        {
            "request": request,
            "step": step,
            "step_number": step_number,
            "scenario_id": scenario_id,
        },
    )


@router.post("/scenarios/{scenario_id}/steps/{step_number}/commit")
async def commit_step_route(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Commit a step and redirect to the next one.

    If the step was previously locked (re-commit), invalidate subsequent steps.

    # Cyclomatic complexity: 4
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        raise HTTPException(status_code=404, detail="Scenario not found")

    current_step = await get_step(db, scenario_id, step_number)
    if current_step is None:
        raise HTTPException(status_code=404, detail="Step not found")

    # Detect re-commit: if the step was previously committed (has a
    # committed_at timestamp), subsequent steps must be invalidated.
    # We cannot check status == "locked" because an edited step follows
    # the path locked → dirty → running → ready_to_commit.
    is_recommit = current_step.committed_at is not None

    try:
        await commit_step(db, scenario_id, step_number)
    except ValueError as exc:
        logger.error("Failed to commit step: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc))

    if is_recommit:
        await invalidate_subsequent_steps(db, scenario_id, step_number)

    await db.commit()

    # Redirect to the next step, or back to step 6 if already at the last step
    next_step = min(step_number + 1, _MAX_STEP)
    return RedirectResponse(
        url=f"/scenarios/{scenario_id}/steps/{next_step}", status_code=303
    )


@router.get("/scenarios/{scenario_id}/steps/{step_number}/status")
async def step_status(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Polling endpoint to check step status (for async execution).

    # Cyclomatic complexity: 3
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        raise HTTPException(status_code=404, detail="Scenario not found")

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        raise HTTPException(status_code=404, detail="Step not found")

    return {
        "step_number": step.step_number,
        "status": step.status,
        "output_summary": step.output_summary,
        "error_message": step.error_message,
    }


@router.get("/scenarios/{scenario_id}/pdf")
async def download_pdf(
    request: Request,
    scenario_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Generate and download PDF report for a scenario.

    # Cyclomatic complexity: 3
    """
    from app.services.pdf_service import generate_pdf

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        raise HTTPException(status_code=404, detail="Scenario not found")

    try:
        pdf_bytes = await generate_pdf(db, scenario_id)
    except (ValueError, RuntimeError) as exc:
        logger.error("PDF generation failed for scenario %s: %s", scenario_id, exc)
        raise HTTPException(status_code=500, detail=str(exc))

    filename = f"lcoh_report_{scenario_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
