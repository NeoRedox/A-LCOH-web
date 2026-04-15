"""API router for optimization endpoints (Module 1 + Module 2).

Cyclomatic complexity: per-endpoint documented inline
Algorithmic complexity: per-endpoint documented inline
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_tier
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session_optimization import SessionOptimizationRun
from app.models.user import User
from app.schemas.optimization import (
    OptimizationStartRequest,
    OptimizationStartResponse,
    OptimizationStatusResponse,
    SessionOptimizationStartResponse,
)
from app.services.billing_service import get_user_active_tier
from app.services.concurrency_service import user_active_optimization
from app.services.mesh_generator import MeshGenerator, OptimizationConfig
from app.services.optimization_error_messages import get_error_message
from app.services.optimization_preflight import run_preflight
from app.services.optimization_service import (
    create_optimization_run,
    create_session_optimization_run,
    get_optimization_run,
    select_best_case,
)
from app.worker import celery_app

router = APIRouter(tags=["optimization"])
templates = Jinja2Templates(directory="app/templates")

# Fallback geometry/power constants used when step snapshots lack the key.
# Domain basis: typical 3.5 MW PEM plant specs.
_DEFAULT_MAX_POWER_KW: float = 3500.0
_DEFAULT_ELECTRODE_AREA_CM2: int = 1000
_DEFAULT_N_CELLS_PER_STACK: int = 80


@router.post(
    "/scenarios/{scenario_id}/optimize",
    response_model=OptimizationStartResponse,
    status_code=202,
)
async def start_scenario_optimization(
    request: Request,
    scenario_id: uuid.UUID,
    body: OptimizationStartRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_tier("pro")),
) -> OptimizationStartResponse:
    """Start a plant optimization run for a single scenario (Module 1).

    Cyclomatic complexity: 6
    Algorithmic complexity: O(M*P*G) where M=membranes, P=pressures, G=mesh_points
    """
    scenario = await _load_completed_scenario(db, scenario_id, user.id)

    config = OptimizationConfig(
        objective=body.objective,
        membrane_candidates=body.membrane_candidates,
        pressure_range_bar=body.pressure_range_bar,
        mesh_points=body.mesh_points,
        modular_stack_unit=body.modular_stack_unit,
    )

    # Resolve active tier for preflight tier-cap check
    user.active_tier = await get_user_active_tier(db, user.id)

    # Preflight: validate before any DB writes
    report = await run_preflight(
        session_id=scenario.session_id,
        user=user,
        scenario_ids=[scenario_id],
        config=config,
        db=db,
    )
    if not report.is_valid:
        msg = get_error_message(report.error_code, report.error_details)
        is_htmx = request.headers.get("HX-Request") or request.headers.get("hx-request")
        if is_htmx:
            return templates.TemplateResponse(
                "components/optimization_error.html",
                {"request": request, "msg": msg, "code": report.error_code.value},
                status_code=200,
            )
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}?opt_error={report.error_code.value}",
            status_code=303,
        )

    mesh_gen = MeshGenerator()
    step3 = await _get_step(db, scenario_id, 3)
    # input_snapshot stores HTML form values as strings; convert to numeric here.
    baseline = {
        "baseline_electrode_area_cm2": float(step3.input_snapshot["electrode_area_cm2"]),
        "baseline_n_cells_per_stack": float(step3.input_snapshot["n_cells_per_stack"]),
    }

    step1 = await _get_step(db, scenario_id, 1)
    step1_output = step1.output_summary or {}
    max_power_kw = float(step1_output.get("max_power_kw", _DEFAULT_MAX_POWER_KW))

    geometry_points = mesh_gen.generate(baseline, max_power_kw, config)
    mesh_points = mesh_gen.expand_full_mesh(
        config.membrane_candidates, config.pressure_range_bar, geometry_points,
    )

    run, cases = await create_optimization_run(
        db=db, scenario_id=scenario_id, config=config, mesh_points=mesh_points,
    )

    # Use FSM: set created state (task will drive forward through validating→meshing→executing)
    run.status = "created"
    run.state_entered_at = datetime.now(timezone.utc)
    # Store celery_task_id on each case so cancel/revoke still works
    for case in cases:
        case.celery_task_id = None  # will be set when run_optimization_case is dispatched
    await db.commit()

    # Enqueue FSM task to drive run forward
    from app.tasks.start_optimization import start_scenario_optimization_task
    start_scenario_optimization_task.delay(str(run.id))

    return OptimizationStartResponse(
        run_id=str(run.id), total_cases=run.total_cases,
    )


@router.get("/optimization/{run_id}/status", response_model=OptimizationStatusResponse)
async def get_optimization_status(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OptimizationStatusResponse:
    """Get optimization run status with progress info.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    run = await get_optimization_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Optimization run not found")
    if run.scenario.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    best_so_far = None
    if run.completed_cases > 0:
        best = await select_best_case(db, run.id, run.objective)
        if best:
            best_so_far = {
                "lcoh": float(best.lcoh_usd_per_kg) if best.lcoh_usd_per_kg else None,
                "membrane": best.membrane_name,
                "pressure_bar": float(best.cathode_pressure_bar),
            }

    # TODO 2026-04-13: estimated_remaining_s not yet implemented.
    # Input: run.started_at, run.completed_cases, run.total_cases.
    # Output: float seconds, computed as avg_case_duration * remaining_cases.
    # Requires per-case timing data; no column exists on OptimizationCase yet.
    return OptimizationStatusResponse(
        status=run.status,
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        failed_cases=run.failed_cases,
        best_so_far=best_so_far,
    )


@router.delete("/optimization/{run_id}", status_code=204, response_model=None)
async def cancel_optimization(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Cancel a running optimization (revoke pending Celery tasks).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is number of pending cases
    """
    run = await get_optimization_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Optimization run not found")
    if run.scenario.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    for case in run.cases:
        if case.status == "pending" and case.celery_task_id:
            celery_app.control.revoke(case.celery_task_id, terminate=False)
            case.status = "failed"
            case.error_message = "Cancelled by user"

    run.status = "failed"
    run.completed_at = datetime.now(timezone.utc)
    await db.commit()


@router.get(
    "/optimization/{run_id}/progress-partial",
    response_class=HTMLResponse,
)
async def get_optimization_progress_partial(
    request: Request,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Return HTML partial for optimization run progress (HTMX polling target).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    run = await get_optimization_run(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Optimization run not found")
    if run.scenario.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    best_so_far = None
    if run.completed_cases > 0:
        best = await select_best_case(db, run.id, run.objective)
        if best:
            best_so_far = {
                "lcoh": float(best.lcoh_usd_per_kg) if best.lcoh_usd_per_kg else None,
                "membrane": best.membrane_name,
                "pressure_bar": float(best.cathode_pressure_bar),
            }

    return templates.TemplateResponse(
        "components/optimization_progress.html",
        {
            "request": request,
            "run": run,
            "run_id": str(run_id),
            "best_so_far": best_so_far,
        },
    )


@router.get(
    "/session-optimization/{session_run_id}/progress-partial",
    response_class=HTMLResponse,
)
async def get_session_optimization_progress_partial(
    request: Request,
    session_run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Return HTML partial for session optimization progress (HTMX polling target).

    Uses project_session_progress to build a SessionOptimizationProgress DTO
    and renders the new optimization_progress_session template.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is number of child scenario runs
    """
    from app.services.optimization_progress_projector import project_session_progress

    # Verify the session run exists before projecting (raises 404 on missing)
    session_run_check = await db.execute(
        select(SessionOptimizationRun).where(
            SessionOptimizationRun.id == session_run_id
        )
    )
    session_run = session_run_check.scalar_one_or_none()
    if session_run is None:
        raise HTTPException(status_code=404, detail="Session optimization run not found")

    # Authorization: verify ownership via any child run's scenario
    child_user_result = await db.execute(
        select(OptimizationRun)
        .options(selectinload(OptimizationRun.scenario))
        .where(OptimizationRun.session_run_id == session_run_id)
        .limit(1)
    )
    first_child = child_user_result.scalar_one_or_none()
    if first_child is not None and first_child.scenario.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    progress = await project_session_progress(session_run_id, db)
    return templates.TemplateResponse(
        "components/optimization_progress_session.html",
        {"request": request, "progress": progress},
    )


@router.post(
    "/sessions/{session_id}/optimize",
    response_model=SessionOptimizationStartResponse,
    status_code=202,
)
async def start_session_optimization(
    request: Request,
    session_id: uuid.UUID,
    body: OptimizationStartRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_tier("pro")),
) -> SessionOptimizationStartResponse:
    """Start session optimization (Module 2) — runs Module 1 on each scenario.

    Cyclomatic complexity: 6
    Algorithmic complexity: O(S*M*P*G) where S=scenarios
    """
    stmt = (
        select(Scenario)
        .options(selectinload(Scenario.steps))
        .where(
            Scenario.session_id == session_id,
            Scenario.user_id == user.id,
            Scenario.current_step >= 5,
        )
    )
    result = await db.execute(stmt)
    scenarios = list(result.scalars().all())

    if len(scenarios) < 2:
        raise HTTPException(
            status_code=422,
            detail="Session must have at least 2 scenarios with Step 5 completed",
        )

    config = OptimizationConfig(
        objective=body.objective,
        membrane_candidates=body.membrane_candidates,
        pressure_range_bar=body.pressure_range_bar,
        mesh_points=body.mesh_points,
        modular_stack_unit=body.modular_stack_unit,
    )

    # Resolve active tier for preflight tier-cap check
    user.active_tier = await get_user_active_tier(db, user.id)

    # Preflight: validate everything before creating any DB rows
    scenario_ids = [s.id for s in scenarios]
    report = await run_preflight(
        session_id=session_id,
        user=user,
        scenario_ids=scenario_ids,
        config=config,
        db=db,
    )
    if not report.is_valid:
        msg = get_error_message(report.error_code, report.error_details)
        is_htmx = request.headers.get("HX-Request") or request.headers.get("hx-request")
        if is_htmx:
            return templates.TemplateResponse(
                "components/optimization_error.html",
                {"request": request, "msg": msg, "code": report.error_code.value},
                status_code=200,
            )
        return RedirectResponse(
            url=f"/sessions/{session_id}?opt_error={report.error_code.value}",
            status_code=303,
        )

    session_run = await create_session_optimization_run(
        db=db, session_id=session_id, config=config, scenario_count=len(scenarios),
    )

    # Use FSM: set created state, let task drive forward
    session_run.status = "created"
    session_run.state_entered_at = datetime.now(timezone.utc)

    mesh_gen = MeshGenerator()
    child_run_ids: list[str] = []

    for scenario in scenarios:
        step3 = next((s for s in scenario.steps if s.step_number == 3), None)
        step1 = next((s for s in scenario.steps if s.step_number == 1), None)

        # input_snapshot stores HTML form values as strings; convert to numeric here.
        baseline = {
            "baseline_electrode_area_cm2": float(
                (step3.input_snapshot or {}).get("electrode_area_cm2", _DEFAULT_ELECTRODE_AREA_CM2)
            ),
            "baseline_n_cells_per_stack": float(
                (step3.input_snapshot or {}).get("n_cells_per_stack", _DEFAULT_N_CELLS_PER_STACK)
            ),
        }
        max_power_kw = float(
            (step1.output_summary or {}).get("max_power_kw", _DEFAULT_MAX_POWER_KW)
            if step1 else _DEFAULT_MAX_POWER_KW
        )

        geometry_points = mesh_gen.generate(baseline, max_power_kw, config)
        mesh_points_list = mesh_gen.expand_full_mesh(
            config.membrane_candidates, config.pressure_range_bar, geometry_points,
        )

        run, _cases = await create_optimization_run(
            db=db,
            scenario_id=scenario.id,
            config=config,
            mesh_points=mesh_points_list,
            session_run_id=session_run.id,
        )
        # Use FSM: created state, task drives forward
        run.status = "created"
        run.state_entered_at = datetime.now(timezone.utc)
        await db.flush()
        child_run_ids.append(str(run.id))

    await db.commit()

    # Enqueue session FSM task; it will dispatch per-scenario tasks in order
    from app.tasks.start_optimization import start_session_optimization_task
    start_session_optimization_task.delay(str(session_run.id))

    return SessionOptimizationStartResponse(
        session_run_id=str(session_run.id),
        runs=[],  # Empty initially — task drives FSM forward; UI polls for progress
    )


@router.get("/optimization/active-banner", response_class=HTMLResponse)
async def active_banner_partial(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """HTMX polling endpoint — returns banner partial for active optimization.

    Auto-unlocks the UI form when active run finishes.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    user_id_str = request.session.get("user_id")
    active = None
    if user_id_str:
        active = await user_active_optimization(db, uuid.UUID(user_id_str))
    return templates.TemplateResponse(
        "components/active_optimization_banner.html",
        {"request": request, "active": active},
    )


@router.post("/optimization/cancel-active", response_class=HTMLResponse)
async def cancel_active_optimization(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Cancel the user's currently active optimization (scenario or session).

    Marks the run(s) as 'cancelled', revokes Celery tasks for pending cases,
    and returns the (now empty) banner partial so HTMX swaps it out.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) in pending cases (for revoke)
    """
    user_id_str = request.session.get("user_id")
    if user_id_str is None:
        return RedirectResponse(url="/auth/login", status_code=303)
    user_id = uuid.UUID(user_id_str)

    active = await user_active_optimization(db, user_id)
    if active is None:
        return templates.TemplateResponse(
            "components/active_optimization_banner.html",
            {"request": request, "active": None},
        )

    now = datetime.now(timezone.utc)
    if active["type"] == "session":
        # Mark session run as cancelled
        await db.execute(
            sa_update(SessionOptimizationRun)
            .where(SessionOptimizationRun.id == active["id"])
            .values(status="cancelled", completed_at=now)
        )
        # Get child run IDs for bulk cancel + revoke
        child_run_ids = list((await db.execute(
            select(OptimizationRun.id)
            .where(OptimizationRun.session_run_id == active["id"])
        )).scalars().all())
        # Mark child runs as cancelled
        await db.execute(
            sa_update(OptimizationRun)
            .where(OptimizationRun.session_run_id == active["id"])
            .values(status="cancelled", completed_at=now)
        )
        run_ids = child_run_ids
    else:
        await db.execute(
            sa_update(OptimizationRun)
            .where(OptimizationRun.id == active["id"])
            .values(status="cancelled", completed_at=now)
        )
        run_ids = [active["id"]]

    # Revoke pending Celery tasks and mark cases as cancelled
    if run_ids:
        task_ids = list((await db.execute(
            select(OptimizationCase.celery_task_id)
            .where(
                OptimizationCase.run_id.in_(run_ids),
                OptimizationCase.status == "pending",
                OptimizationCase.celery_task_id.is_not(None),
            )
        )).scalars().all())
        for tid in task_ids:
            # terminate=False: revoke prevents future execution of queued tasks but
            # does NOT kill tasks already running on workers. Running cases are allowed
            # to complete, and the cancelled_guard in run_optimization_case.py is the
            # backstop for cases that pick up the status change before execution.
            celery_app.control.revoke(tid, terminate=False)
        await db.execute(
            sa_update(OptimizationCase)
            .where(
                OptimizationCase.run_id.in_(run_ids),
                OptimizationCase.status == "pending",
            )
            .values(status="cancelled")
        )

    await db.commit()

    return templates.TemplateResponse(
        "components/active_optimization_banner.html",
        {"request": request, "active": None},
    )


async def _check_user_lock(
    db: AsyncSession, user_id: uuid.UUID, context: str,
) -> None:
    """Raise HTTPException(409) if user already has an active optimization.

    Called after cap check, before DB inserts.
    `context` is included in detail for front-end message rendering.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1) with partial indexes
    """
    active = await user_active_optimization(db, user_id)
    if active is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "optimization_in_progress",
                "active_type": active["type"],
                "active_id": str(active["id"]),
                "active_label": active["label"],
                "active_progress": active["progress"],
                "context": context,
            },
        )


def _check_cases_cap(
    *, total_cases: int, hard_cap: int, redirect_path: str,
) -> None:
    """Raise HTTPException(422) if total_cases exceeds the hard cap.

    Called before DB inserts so no orphaned rows are created.
    `redirect_path` is included in the detail for front-end navigation hints.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if total_cases > hard_cap:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "too_many_cases",
                "total": total_cases,
                "max": hard_cap,
                "redirect_path": redirect_path,
            },
        )


async def _load_completed_scenario(
    db: AsyncSession, scenario_id: uuid.UUID, user_id: uuid.UUID,
) -> Scenario:
    """Load a scenario and verify it's completed (step >= 5).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    stmt = select(Scenario).where(
        Scenario.id == scenario_id, Scenario.user_id == user_id,
    )
    result = await db.execute(stmt)
    scenario = result.scalar_one_or_none()
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    if scenario.current_step < 5:
        raise HTTPException(
            status_code=422, detail="Scenario must have Step 5 completed",
        )
    return scenario


async def _get_step(
    db: AsyncSession, scenario_id: uuid.UUID, step_number: int,
) -> ScenarioStep:
    """Load a specific ScenarioStep.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    stmt = select(ScenarioStep).where(
        ScenarioStep.scenario_id == scenario_id,
        ScenarioStep.step_number == step_number,
    )
    result = await db.execute(stmt)
    step = result.scalar_one_or_none()
    if step is None:
        raise HTTPException(
            status_code=422,
            detail=f"Step {step_number} not found for scenario",
        )
    return step
