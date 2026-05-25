"""Wizard routes: step viewing, draft saving, execution, and committing.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import uuid
from datetime import datetime, timezone
from functools import partial
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select as sa_select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import sanitize_exception
from app.db import async_session_factory, get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.services.billing_service import get_user_active_tier
from app.services.concurrency_service import user_active_optimization

from app.services.scenario_service import count_user_runs_this_month, get_scenario
from app.services.step_service import (
    commit_step,
    get_step,
    invalidate_subsequent_steps,
    save_input_draft,
    update_step_status,
)

_STAGE_LABELS: list[str] = [
    "Power Profile",
    "Cell Design",
    "Plant Design",
    "CAPEX",
    "LCOH Scenario",
    "Results",
]


def _stage_labels_for_step(step_number: int) -> list[str]:
    """Return engine stage labels for stages 1..step_number.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return _STAGE_LABELS[:step_number]


async def _run_engine_background(
    scenario_id: uuid.UUID,
    step_number: int,
    inputs_by_step: dict[int, dict[str, Any]],
    csv_bytes: bytes | None,
    engine_base_path: str,
) -> None:
    """Background asyncio task: execute engine stages one at a time.

    Updates ScenarioStep.current_stage in the DB after each stage starts,
    giving the polling endpoint real-time progress to display.

    Uses an independent DB session (not the request session) so it can
    commit after the request handler has already returned.

    Cyclomatic complexity: 14
    Algorithmic complexity: O(N) where N is step_number (number of stages)
    """
    from app.engine.input_builder import cast_step_inputs
    from app.engine.output_extractor import extract_step_output
    from app.engine.stages import (
        stage1_power_profile,
        stage2_cell_design,
        stage3_plant_design,
        stage4_capex,
        stage5_lcoh_scenario,
    )
    from app.engine.stages._engine_imports import get_engine_data_path
    from app.services.artifact_service import save_artifact

    async with async_session_factory() as db:
        try:
            casted: dict[int, dict[str, Any]] = {
                s: cast_step_inputs(s, raw) for s, raw in inputs_by_step.items()
            }

            async def _set_stage(stage: int) -> None:
                """Update current_stage on the DB step row and commit.

                Cyclomatic complexity: 2
                Algorithmic complexity: O(1)
                """
                step_row = await get_step(db, scenario_id, step_number)
                if step_row is not None:
                    step_row.current_stage = stage
                    await db.commit()

            engine_path = get_engine_data_path()

            s1_result: dict[str, Any] | None = None
            s2_result: dict[str, Any] | None = None
            s3_result: dict[str, Any] | None = None
            s4_result: dict[str, Any] | None = None
            s5_result: dict[str, Any] | None = None

            await _set_stage(1)
            s1_result = await asyncio.to_thread(
                stage1_power_profile.run, casted.get(1, {}), csv_bytes=csv_bytes,
            )

            if step_number >= 2:
                await _set_stage(2)
                s2_result = await asyncio.to_thread(
                    stage2_cell_design.run, engine_path, casted.get(2, {}),
                )

            if step_number >= 3:
                await _set_stage(3)
                s3_result = await asyncio.to_thread(
                    stage3_plant_design.run,
                    casted.get(3, {}),
                    s1_result,
                    s2_result["objects"]["electrolysis_cell_obj"],
                )

            if step_number >= 4:
                await _set_stage(4)
                s4_result = await asyncio.to_thread(
                    stage4_capex.run,
                    engine_path,
                    s3_result["plant_operation_obj"],
                    s1_result["max_power_kw"],
                )
                step4_overrides = casted.get(4, {})
                s4_result = stage4_capex.apply_overrides(s4_result, step4_overrides)

            if step_number >= 5:
                await _set_stage(5)
                plant_obj_for_s5 = copy.deepcopy(s3_result["plant_operation_obj"])
                s5_result = await asyncio.to_thread(
                    stage5_lcoh_scenario.run,
                    plant_obj_for_s5,
                    s3_result["BOL_yearly_hydrogen_production"],
                    s4_result,
                    s1_result["operation_data"],
                    s1_result["representative_length_h"],
                    casted.get(5, {}),
                )

            if step_number >= 6:
                await _set_stage(6)
                last_result: dict[str, Any] = {
                    "stage_1": {
                        "max_power_kw": s1_result["max_power_kw"],
                        "representative_length_h": s1_result["representative_length_h"],
                    },
                    "stage_2": s2_result["output"] if s2_result else {},
                    "stage_3": {
                        "BOL_yearly_hydrogen_production": s3_result["BOL_yearly_hydrogen_production"],
                        "accumulated_data": s3_result.get("accumulated_data", {}),
                    },
                    "stage_4": s4_result,
                    "stage_5": {
                        "LCOH_calculation": s5_result["LCOH_calculation"],
                    },
                }
            else:
                _stage_results = [s1_result, s2_result, s3_result, s4_result, s5_result]
                last_result = _stage_results[step_number - 1]

            output_summary, artifacts = extract_step_output(step_number, last_result)

            step_row = await get_step(db, scenario_id, step_number)
            if step_row is not None:
                for filename, data in artifacts.items():
                    artifact_type = filename.rsplit(".", 1)[-1] if "." in filename else "bin"
                    await save_artifact(
                        db, scenario_id, step_row.id, step_number,
                        filename, data, artifact_type=artifact_type,
                    )
                if step_number == 1 and csv_bytes is not None:
                    await save_artifact(
                        db, scenario_id, step_row.id, 1,
                        "uploaded_profile.csv", csv_bytes,
                        artifact_type="csv", content_type="text/csv",
                    )

            ended = datetime.now(timezone.utc)
            await update_step_status(
                db, scenario_id, step_number, "ready_to_commit",
                output_summary=output_summary, ended_at=ended,
            )
            step_row2 = await get_step(db, scenario_id, step_number)
            if step_row2 is not None:
                step_row2.current_stage = None
            await db.commit()

        except Exception as exc:
            user_message, _ref = sanitize_exception(
                exc, logger, context={"step": step_number, "scenario_id": str(scenario_id)},
            )
            try:
                await db.rollback()
                await update_step_status(
                    db, scenario_id, step_number, "error",
                    error_message=user_message[:2000], ended_at=datetime.now(timezone.utc),
                )
                step_row3 = await get_step(db, scenario_id, step_number)
                if step_row3 is not None:
                    step_row3.current_stage = None
                await db.commit()
            except Exception as persist_exc:
                logger.error("Failed to persist error state: %s", persist_exc)
                await db.rollback()

logger = logging.getLogger(__name__)

router = APIRouter(tags=["wizard"])


def _htmx_error(message: str) -> HTMLResponse:
    """Return an HTML error fragment for HTMX swap targets.

    Uses status 200 so HTMX swaps the content instead of triggering
    the htmx:responseError handler.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return HTMLResponse(
        f'<div class="alert alert-danger mt-3">'
        f'<i class="bi bi-x-circle-fill me-1"></i>'
        f'<strong>Error:</strong> {message}'
        f'</div>',
        status_code=200,
    )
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

    Handles duplicate-name fields by keeping the first non-empty value seen
    per key. Step 1's template renders two inputs with `name="electricity_price_usd_kwh"`
    (one in the Generated section, one in the hidden Customized section); using
    `form.items()` would drop all but the last entry, losing the filled value.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(F) where F is the number of form fields
    """
    form = await request.form()
    data: dict[str, Any] = {}
    for key, value in form.multi_items():
        if key in ("scenario_id", "csv_file"):
            continue
        str_value = str(value).strip() if value else ""
        if str_value and key not in data:
            data[key] = str_value
    return data


async def _load_step1_csv(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> bytes | None:
    """Load the raw CSV uploaded during step 1 from stored artifacts.

    Returns the CSV bytes if found, or None if no CSV artifact exists.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(B) where B is the number of CSV bytes
    """
    from app.services.artifact_service import load_artifact_by_type

    result = await load_artifact_by_type(db, scenario_id, 1, "csv")
    if result is None:
        logger.warning("Step 1 CSV artifact not found for scenario %s", scenario_id)
        return None
    return result[1]


def _collect_prior_inputs(
    scenario_steps: list[Any],
    up_to_step: int,
) -> dict[int, dict[str, Any]]:
    """Gather committed input_snapshot from all prior steps.

    A step retains its ``input_snapshot`` even when its status changes to
    'dirty' (user editing).  Steps without user inputs (e.g. step 4, 6)
    may have ``input_snapshot = None``; these are included with an empty
    dict so the executor validation does not reject them as missing.

    Only committed steps (those with ``committed_at``) are included.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N is the number of steps in the scenario
    """
    inputs_by_step: dict[int, dict[str, Any]] = {}
    for s in scenario_steps:
        if s.step_number < up_to_step and s.committed_at is not None:
            inputs_by_step[s.step_number] = s.input_snapshot or {}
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

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(1)
    """
    if step_number < 1 or step_number > _MAX_STEP:
        return RedirectResponse(url="/", status_code=303)

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return RedirectResponse(url="/", status_code=303)

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        return RedirectResponse(url="/", status_code=303)

    # Recover stuck 'running' steps: if a step has been running for over
    # 5 minutes without producing output, something went wrong (container
    # restart, timeout, uncaught error).  Reset to 'available' so the user
    # can retry.
    if step.status == "running" and step.started_at is not None:
        elapsed = (datetime.now(timezone.utc) - step.started_at).total_seconds()
        if elapsed > 600:  # 10 minutes — engine tasks are background asyncio tasks
            logger.warning(
                "Step %d stuck in 'running' for %.0fs, resetting to available",
                step_number, elapsed,
            )
            step.status = "available" if step.committed_at is None else "locked"
            step.current_stage = None
            step.error_message = "Step timed out and was automatically reset. Please try again."
            await db.commit()

    # Finished scenarios cannot be edited
    if scenario.status == "finished" and bool(edit):
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/{step_number}", status_code=303
        )

    editing = bool(edit) and step.status in ("locked", "dirty") and scenario.status != "finished"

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

    ctx: dict[str, Any] = {
        "request": request,
        "user": user,
        "scenario": scenario,
        "steps": scenario.steps,
        "step": step,
        "step_number": step_number,
        "scenario_id": scenario_id,
        "draft": draft,
        "editing": editing,
    }

    # When step is running (manual run or step 3 → step 4 autorun), the page
    # template needs context data for the running partial: elapsed seconds and
    # stage labels. Without these, the partial would render with empty values
    # and the polling indicator (in #step-results) wouldn't appear.
    if step.status == "running":
        elapsed_seconds = (
            int((datetime.now(timezone.utc) - step.started_at).total_seconds())
            if step.started_at else 0
        )
        ctx["elapsed_seconds"] = elapsed_seconds
        ctx["stage_labels"] = _stage_labels_for_step(step_number)
        ctx["current_stage"] = step.current_stage or 1

    # Step 3: compute geometry baseline suggestions whenever step 1 is committed.
    # Two consumers of this:
    #   1) draft pre-fill — only when the user has no draft yet (preserves user input).
    #   2) baseline_suggestions ctx var — always shown as a hint under each input
    #      so the user always sees the system-suggested value, even after overriding.
    if step_number == 3:
        from app.services.mesh_generator import compute_geometry_baseline_defaults
        step1 = next(
            (s for s in scenario.steps if s.step_number == 1), None
        )
        max_power_kw = (
            float(step1.output_summary["max_power_kw"])
            if step1 and step1.output_summary and "max_power_kw" in step1.output_summary
            else None
        )
        if max_power_kw is not None:
            baseline = compute_geometry_baseline_defaults(max_power_kw)
            ctx["baseline_suggestions"] = baseline
            if not draft:
                draft = baseline
                ctx["draft"] = draft
        else:
            ctx["baseline_suggestions"] = None
    else:
        ctx["baseline_suggestions"] = None

    # Step 2 needs DB-backed catalyst/membrane lists for dropdowns.
    # Visibility: admin (non-simulating) sees all; others see system-by-tier + own private.
    if step_number == 2:
        from app.models.catalyst import Catalyst as CatalystModel
        from app.models.membrane import Membrane as MembraneModel
        from app.models.tier import Tier
        from app.services import catalog_service as cs
        from sqlalchemy import select as sa_select

        is_simulating = getattr(request.state, "is_simulating", False)
        if user.is_admin and not is_simulating:
            cat_stmt = sa_select(CatalystModel).order_by(CatalystModel.name)
            mem_stmt = sa_select(MembraneModel).order_by(MembraneModel.name)
        else:
            active_tier = getattr(request.state, "active_tier", None)
            user_rank = active_tier.rank if active_tier else 0
            allowed_slugs = (await db.execute(
                sa_select(Tier.slug).where(Tier.rank <= user_rank)
            )).scalars().all()
            cat_stmt = sa_select(CatalystModel).where(
                cs.visible_clause(CatalystModel, owner_id=user.id, allowed_slugs=allowed_slugs)
            ).order_by(CatalystModel.name)
            mem_stmt = sa_select(MembraneModel).where(
                cs.visible_clause(MembraneModel, owner_id=user.id, allowed_slugs=allowed_slugs)
            ).order_by(MembraneModel.name)
        ctx["catalysts"] = (await db.execute(cat_stmt)).scalars().all()
        ctx["membranes"] = (await db.execute(mem_stmt)).scalars().all()

    # Steps 5 and 6 need membrane list and tier/active-run info for the
    # optimization config modal (tier cap hint, checkbox enforcement, button lockout)
    if step_number in (5, 6):
        from sqlalchemy import select as sa_select
        from app.models.membrane import Membrane as MembraneModel
        mem_rows = (await db.execute(
            sa_select(MembraneModel).order_by(MembraneModel.name)
        )).scalars().all()
        ctx["membranes"] = mem_rows

        # Tier cap: expose max_scenarios and tier_slug for the modal hint + JS cap.
        # Cyclomatic complexity: 2  Algorithmic complexity: O(1)
        active_tier = await get_user_active_tier(db, user.id)
        ctx["max_scenarios"] = (
            active_tier.max_scenarios
            if active_tier is not None and active_tier.max_scenarios is not None
            else None
        )
        ctx["tier_slug"] = (
            active_tier.slug if active_tier is not None else "free"
        )

        # Active-run lockout: disable the Start button when the user already
        # has an optimization in progress.
        # Cyclomatic complexity: 4  Algorithmic complexity: O(1)
        active_opt = await user_active_optimization(db, user.id)
        ctx["has_active_run"] = active_opt is not None
        active_run_link: str | None = None
        active_optimization_partial_url: str | None = None
        if active_opt is not None:
            opt_type: str = active_opt["type"]
            parent_id: uuid.UUID = active_opt["parent_id"]
            if opt_type == "session":
                active_run_link = f"/sessions/{parent_id}"
                if parent_id == scenario.session_id:
                    active_optimization_partial_url = (
                        f"/session-optimization/{active_opt['id']}/progress-partial"
                    )
            else:
                active_run_link = f"/scenarios/{parent_id}/steps/1"
                if parent_id == scenario.id:
                    active_optimization_partial_url = (
                        f"/optimization/{active_opt['id']}/progress-partial"
                    )
        ctx["active_run_link"] = active_run_link
        ctx["active_optimization_partial_url"] = active_optimization_partial_url

        # Step 6: inject optimization report context when this scenario was
        # promoted by a completed OptimizationRun.
        # Cyclomatic complexity: 3  Algorithmic complexity: O(N) N = mesh cases
        if step_number == 6:
            import json as _json
            from app.services.optimization_report_service import build_report_context
            opt_context = await build_report_context(db, scenario_id)
            if opt_context is not None:
                mesh_records = (
                    opt_context.mesh_df
                    .where(opt_context.mesh_df.notna(), other=None)
                    .to_dict("records")
                )
                mesh_data_json = _json.dumps({
                    "cases": mesh_records,
                    "objective": opt_context.objective,
                    "objective_label": opt_context.objective_label,
                    "color_stops": ["#F5F5F5", "#FEA183", "#FD6231", "#3D3D3D"],
                    "color_reversed": opt_context.objective != "max_nav",
                })
                top_n_records = (
                    opt_context.top_n
                    .where(opt_context.top_n.notna(), other=None)
                    .to_dict("records")
                )
                # Reuse tier_slug already resolved above for this request.
                ctx["optimization_report"] = {
                    "show": True,
                    "is_legacy": opt_context.is_legacy,
                    "run": opt_context.run,
                    "top_n": top_n_records,
                    "objective_label": opt_context.objective_label,
                    "mesh_data_json": mesh_data_json,
                    "tier_slug": ctx["tier_slug"],
                }
            else:
                ctx["optimization_report"] = {"show": False}

    return templates.TemplateResponse(template_name, ctx)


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
    # Algorithmic complexity: O(F) where F is the number of form fields
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return _htmx_error("Scenario not found.")

    form_data = await _collect_form_data(request)

    try:
        await save_input_draft(db, scenario_id, step_number, form_data)
        await db.commit()
    except Exception as exc:
        user_message, _ref = sanitize_exception(
            exc, logger, context={"op": "save_draft", "step": step_number},
        )
        return _htmx_error(user_message)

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
    """Launch engine execution as a background task; return a polling partial immediately.

    The engine runs in a background asyncio task (_run_engine_background) that
    updates ScenarioStep.current_stage after each stage and writes the final
    output_summary when done.  The client polls /progress every 2 s via HTMX
    until the step transitions out of 'running'.

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(F) where F is the number of form fields
    """
    from app.config import get_settings

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return _htmx_error("Scenario not found.")

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        return _htmx_error("Step not found.")

    # Guard: enforce max_runs_month tier limit
    is_simulating = getattr(request.state, "is_simulating", False)
    if not (user.is_admin and not is_simulating):
        tier = request.state.active_tier
        if tier and tier.max_runs_month is not None:
            runs_this_month = await count_user_runs_this_month(db, user.id)
            if runs_this_month >= tier.max_runs_month:
                return _htmx_error(
                    f"Monthly run limit reached ({tier.max_runs_month} runs). "
                    f'<a href="/billing/upgrade" style="color:var(--cc-primary);">Upgrade your plan →</a>'
                )

    # Guard: if already running, return the progress partial so the client polls
    if step.status == "running":
        elapsed = int((datetime.now(timezone.utc) - step.started_at).total_seconds()) if step.started_at else 0
        return templates.TemplateResponse(
            "components/step_running_partial.html",
            {
                "request": request,
                "scenario_id": scenario_id,
                "step_number": step_number,
                "current_stage": step.current_stage or 1,
                "elapsed_seconds": elapsed,
                "stage_labels": _stage_labels_for_step(step_number),
            },
        )

    # --- Input collection (must happen before marking as running) ---

    # Extract CSV file bytes if present (step 1 Customized profile)
    csv_bytes: bytes | None = None
    form = await request.form()
    csv_upload = form.get("csv_file")
    if csv_upload and hasattr(csv_upload, "read"):
        csv_bytes = await csv_upload.read()

    # Save the current form data as draft before running.
    # Always save — even an empty dict for steps with no user inputs (e.g. 4, 6)
    # so that commit_step copies a non-null input_snapshot.
    form_data = await _collect_form_data(request)
    await save_input_draft(db, scenario_id, step_number, form_data)

    # Collect prior step inputs
    inputs_by_step = _collect_prior_inputs(scenario.steps, step_number)
    inputs_by_step[step_number] = step.input_draft or {}

    # When re-running the pipeline for step > 1, the engine re-executes
    # stage 1 from scratch.  If step 1 used a Customized CSV profile,
    # the original CSV must be loaded from the stored artifact because
    # it is not part of the current request form.
    if csv_bytes is None and step_number > 1:
        step1_inputs = inputs_by_step.get(1, {})
        if step1_inputs.get("used_power_profile") == "Customized":
            csv_bytes = await _load_step1_csv(db, scenario_id)

    # Inject DB-loaded catalyst/membrane data into step 2 inputs so the
    # engine reads from DB instead of CSV files.
    step2_inputs = inputs_by_step.get(2, {})
    if step2_inputs.get("catalyst_name") and "_catalyst_db_data" not in step2_inputs:
        from app.models.catalyst import Catalyst as CatalystModel
        from sqlalchemy import or_ as sa_or
        # Resolve only to a system item or the user's own private item.
        # If an admin later created a system item colliding with the user's
        # private name, prefer the private one (is_system ascending → False first).
        cat_row = (await db.execute(
            sa_select(CatalystModel).where(
                CatalystModel.name == step2_inputs["catalyst_name"],
                sa_or(CatalystModel.is_system.is_(True), CatalystModel.owner_id == user.id),
            ).order_by(CatalystModel.is_system.asc())
        )).scalars().first()
        if cat_row:
            step2_inputs["_catalyst_db_data"] = {
                "name": cat_row.name,
                "exchange_current_298k": cat_row.exchange_current_298k,
                "hfr_growth_constant": cat_row.hfr_growth_constant,
                "initial_loading": cat_row.initial_loading,
                "peak_dissolution": cat_row.peak_dissolution,
                "contact_resistance": cat_row.contact_resistance,
                "exchange_current_inf_60c": cat_row.exchange_current_inf_60c,
                "potential_step_dissolution": cat_row.potential_step_dissolution,
                "shutdown_degradation_factor": cat_row.shutdown_degradation_factor,
                "grc_thickness_cm3_per_mg": cat_row.grc_thickness_cm3_per_mg,
                "grc_kinetic_constant": cat_row.grc_kinetic_constant,
            }
    if step2_inputs.get("membrane_name") and "_membrane_db_data" not in step2_inputs:
        from app.models.membrane import Membrane as MembraneModel
        from sqlalchemy import or_ as sa_or  # noqa: F811 — re-import for clarity if catalyst block skipped
        # Resolve only to a system item or the user's own private item.
        # If an admin later created a system item colliding with the user's
        # private name, prefer the private one (is_system ascending → False first).
        mem_row = (await db.execute(
            sa_select(MembraneModel).where(
                MembraneModel.name == step2_inputs["membrane_name"],
                sa_or(MembraneModel.is_system.is_(True), MembraneModel.owner_id == user.id),
            ).order_by(MembraneModel.is_system.asc())
        )).scalars().first()
        if mem_row:
            step2_inputs["_membrane_db_data"] = {
                "name": mem_row.name,
                "initial_thickness_cm": mem_row.initial_thickness_cm,
                "density_g_per_cm3": mem_row.density_g_per_cm3,
                "frr_data": mem_row.frr_data,
                "f_mass_fraction": mem_row.f_mass_fraction,
                "water_content_lambda": mem_row.water_content_lambda,
            }
    inputs_by_step[2] = step2_inputs

    # Mark step as running and set current_stage = 1 before launching the task
    now = datetime.now(timezone.utc)
    await update_step_status(
        db, scenario_id, step_number, "running",
        started_at=now, error_message=None,
    )
    step_obj = await get_step(db, scenario_id, step_number)
    if step_obj is not None:
        step_obj.current_stage = 1
    await db.commit()

    # Launch background task — returns immediately; engine runs in background
    settings = get_settings()
    asyncio.create_task(
        _run_engine_background(
            scenario_id, step_number, inputs_by_step, csv_bytes,
            settings.engine_base_path,
        ),
        name=f"engine-step-{scenario_id}-{step_number}",
    )

    return templates.TemplateResponse(
        "components/step_running_partial.html",
        {
            "request": request,
            "scenario_id": scenario_id,
            "step_number": step_number,
            "current_stage": 1,
            "elapsed_seconds": 0,
            "stage_labels": _stage_labels_for_step(step_number),
        },
    )


@router.get("/scenarios/{scenario_id}/steps/{step_number}/progress")
async def step_progress(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """HTMX polling endpoint: returns running partial or final results.

    Called every 2 s by the step_running_partial.html template.
    - status 'running'          → step_running_partial.html (keeps polling)
    - status 'ready_to_commit'  → step_results_full.html (polling stops)
    - status 'error'            → step_results_full.html (polling stops)

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1)
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return _htmx_error("Scenario not found.")

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        return _htmx_error("Step not found.")

    if step.status == "running":
        elapsed = int((datetime.now(timezone.utc) - step.started_at).total_seconds()) if step.started_at else 0
        return templates.TemplateResponse(
            "components/step_running_partial.html",
            {
                "request": request,
                "scenario_id": scenario_id,
                "step_number": step_number,
                "current_stage": step.current_stage or 1,
                "elapsed_seconds": elapsed,
                "stage_labels": _stage_labels_for_step(step_number),
            },
        )

    # Step finished (ready_to_commit or error): return full results partial.
    # For step 4 (which can be auto-run from step 3 commit), also emit an
    # out-of-band swap that re-renders #run-controls with the enabled Run
    # button — otherwise the disabled "Processing…" button rendered at
    # initial page load stays disabled forever, blocking re-runs with new
    # CAPEX overrides until the user reloads the page.
    results_html = templates.get_template(
        "components/step_results_full.html"
    ).render({
        "request": request,
        "scenario": scenario,
        "step": step,
        "step_number": step_number,
        "scenario_id": scenario_id,
    })
    if step_number == 4:
        oob_html = templates.get_template(
            "components/_step4_run_controls.html"
        ).render({
            "request": request,
            "scenario": scenario,
            "step": step,
            "step_number": step_number,
            "scenario_id": scenario_id,
            "editing": False,
            "is_oob": True,
        })
        return HTMLResponse(oob_html + results_html)
    return HTMLResponse(results_html)


@router.post("/scenarios/{scenario_id}/steps/{step_number}/commit")
async def commit_step_route(
    request: Request,
    scenario_id: uuid.UUID,
    step_number: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Commit a step and redirect to the next one.

    Committing step 5 auto-runs and commits step 6 from cached step outputs
    (no engine re-execution) and immediately finishes the scenario.

    If the step was previously locked (re-commit), invalidate subsequent steps.

    # Cyclomatic complexity: 9
    # Algorithmic complexity: O(N) where N is the number of subsequent steps
    """
    from app.config import get_settings
    from app.engine.output_extractor import extract_step_output
    from app.services.artifact_service import save_artifact

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return RedirectResponse(url="/?error=not_found", status_code=303)

    current_step = await get_step(db, scenario_id, step_number)
    if current_step is None:
        return RedirectResponse(url="/?error=not_found", status_code=303)

    # Only allow commit if the step has been executed successfully
    if current_step.status != "ready_to_commit":
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/{step_number}?error=step_not_ready",
            status_code=303,
        )

    # Detect re-commit: if the step was previously committed (has a
    # committed_at timestamp), subsequent steps must be invalidated.
    # We cannot check status == "locked" because an edited step follows
    # the path locked → dirty → running → ready_to_commit.
    is_recommit = current_step.committed_at is not None

    try:
        await commit_step(db, scenario_id, step_number)
    except ValueError as exc:
        logger.error("Failed to commit step: %s", exc)
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/{step_number}?error=commit_failed",
            status_code=303,
        )

    # Track highest committed step
    if step_number > scenario.current_step:
        scenario.current_step = step_number

    if is_recommit:
        await invalidate_subsequent_steps(db, scenario_id, step_number)

    # Step 3 commit autoruns step 4 (CAPEX) in the background so the user lands
    # on step 4 with results already computed (or a 'running' indicator). Step 4
    # is not auto-committed — the user still clicks Commit when satisfied with
    # CAPEX overrides.
    if step_number == 3:
        # Refresh the scenario to pick up status changes from invalidate_subsequent_steps
        await db.refresh(scenario)
        scenario_steps = scenario.steps

        # Gather inputs: committed steps 1-3 + draft of step 4 (preserves CAPEX overrides)
        inputs_by_step: dict[int, dict[str, Any]] = {}
        for s in scenario_steps:
            if s.step_number < 4 and s.committed_at is not None:
                inputs_by_step[s.step_number] = s.input_snapshot or {}
        step4_obj = await get_step(db, scenario_id, 4)
        if step4_obj is not None and step4_obj.input_draft:
            inputs_by_step[4] = step4_obj.input_draft

        # Reload step 1 CSV bytes if Customized profile was used
        s1_inputs = inputs_by_step.get(1, {})
        autorun_csv_bytes: bytes | None = None
        if s1_inputs.get("used_power_profile") == "Customized":
            autorun_csv_bytes = await _load_step1_csv(db, scenario_id)

        # Mark step 4 as running before launching the background task so the
        # polling UI shows progress as soon as the user lands on step 4.
        now = datetime.now(timezone.utc)
        await update_step_status(
            db, scenario_id, 4, "running",
            started_at=now, error_message=None,
        )
        if step4_obj is not None:
            step4_obj.current_stage = 1
        await db.commit()

        # Launch background engine task — same pattern as run_step_route
        settings = get_settings()
        asyncio.create_task(
            _run_engine_background(
                scenario_id, 4, inputs_by_step, autorun_csv_bytes,
                settings.engine_base_path,
            ),
            name=f"engine-step-{scenario_id}-4-autorun",
        )

    # When step 5 is committed, auto-run and commit step 6 from cached
    # output_summary values stored in the DB.  No engine re-execution.
    if step_number == 5:
        s1 = await get_step(db, scenario_id, 1)
        s2 = await get_step(db, scenario_id, 2)
        s3 = await get_step(db, scenario_id, 3)
        s4 = await get_step(db, scenario_id, 4)
        s5 = await get_step(db, scenario_id, 5)
        step6_row = await get_step(db, scenario_id, 6)

        consolidated: dict[str, Any] = {
            "stage_1": s1.output_summary if s1 else {},
            "stage_2": s2.output_summary if s2 else {},
            "stage_3": s3.output_summary if s3 else {},
            "stage_4": s4.output_summary if s4 else {},
            "stage_5": s5.output_summary if s5 else {},
        }
        output_summary_6, artifacts_6 = extract_step_output(6, consolidated)

        if step6_row is not None:
            for filename, data in artifacts_6.items():
                artifact_type = filename.rsplit(".", 1)[-1] if "." in filename else "bin"
                await save_artifact(
                    db, scenario_id, step6_row.id, 6,
                    filename, data, artifact_type=artifact_type,
                )

        await update_step_status(
            db, scenario_id, 6, "ready_to_commit", output_summary=output_summary_6,
        )
        await commit_step(db, scenario_id, 6)

        if 6 > scenario.current_step:
            scenario.current_step = 6

        scenario.status = "finished"
        scenario.finished_at = datetime.now(timezone.utc)

        # Populate KPI columns from committed step outputs
        if s3 and s3.output_summary:
            h2_raw = s3.output_summary.get("BOL_yearly_hydrogen_production")
            if h2_raw is not None:
                scenario.final_h2_kg_per_year = float(h2_raw)

        if s4 and s4.output_summary:
            installed = s4.output_summary.get("Plant_installed_cost", {})
            capex_raw = installed.get("Electrolyzer_total_capex")
            if capex_raw is not None:
                scenario.final_capex_usd = float(capex_raw)

        if s5 and s5.output_summary:
            scenario.final_lcoh_usd_per_kg = s5.output_summary.get("lcoh_usd_per_kg")

        # final_efficiency derives from step3 BOL plant efficiency
        # (avg_energy_per_kg_h2_kwh emitted by output_extractor._extract_step3).
        if s3 and s3.output_summary:
            eff = s3.output_summary.get("avg_energy_per_kg_h2_kwh")
            if eff is not None:
                scenario.final_efficiency_kwh_per_kg = float(eff)

        await db.commit()
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6", status_code=303
        )

    # When step 6 is committed directly (fallback), lock the entire scenario
    if step_number == _MAX_STEP:
        scenario.status = "finished"
        scenario.finished_at = datetime.now(timezone.utc)

        # Populate KPI columns from step outputs
        step3 = await get_step(db, scenario_id, 3)
        if step3 and step3.output_summary:
            h2_raw = step3.output_summary.get("BOL_yearly_hydrogen_production")
            if h2_raw is not None:
                scenario.final_h2_kg_per_year = float(h2_raw)

        step4 = await get_step(db, scenario_id, 4)
        if step4 and step4.output_summary:
            installed = step4.output_summary.get("Plant_installed_cost", {})
            capex_raw = installed.get("Electrolyzer_total_capex")
            if capex_raw is not None:
                scenario.final_capex_usd = float(capex_raw)

        step5 = await get_step(db, scenario_id, 5)
        if step5 and step5.output_summary:
            summary = step5.output_summary
            scenario.final_lcoh_usd_per_kg = summary.get("lcoh_usd_per_kg")

        # final_efficiency derives from step3 BOL plant efficiency
        # (avg_energy_per_kg_h2_kwh emitted by output_extractor._extract_step3).
        if step3 and step3.output_summary:
            eff = step3.output_summary.get("avg_energy_per_kg_h2_kwh")
            if eff is not None:
                scenario.final_efficiency_kwh_per_kg = float(eff)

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
    # Algorithmic complexity: O(1)
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return {"step_number": step_number, "status": "error", "output_summary": None, "error_message": "Scenario not found"}

    step = await get_step(db, scenario_id, step_number)
    if step is None:
        return {"step_number": step_number, "status": "error", "output_summary": None, "error_message": "Step not found"}

    return {
        "step_number": step.step_number,
        "status": step.status,
        "output_summary": step.output_summary,
        "error_message": step.error_message,
    }


@router.get("/scenarios/{scenario_id}/plant-diagram.png")
async def get_plant_diagram(
    scenario_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Generate and return the Plant Flow Diagram PNG for a scenario.

    Requires step 1, step 3 output_summary, step 3 input_draft, and the
    bop_streams artifact to all be present. Returns 404 otherwise so the
    UI image element fails silently instead of showing a broken icon.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(P) where P is the pixel count of the base image
    """
    import tempfile
    from pathlib import Path

    from app.services.artifact_service import load_artifact_by_type
    from app.services.pdf_service import _compute_pfd_inputs, _load_bop_streams
    from app.services.plant_diagram_service import generate_plant_diagram

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return Response(status_code=404)

    steps = {s.step_number: s for s in scenario.steps}
    step1 = steps.get(1)
    step3 = steps.get(3)

    if (
        not step1 or not step1.output_summary
        or not step3 or not step3.output_summary
        or not step3.input_draft
    ):
        return Response(status_code=404)

    bop_streams = await _load_bop_streams(db, scenario_id)
    if bop_streams is None:
        return Response(status_code=404)

    pfd_inputs = _compute_pfd_inputs(
        step1.output_summary,
        step3.output_summary,
        step3.input_draft,
        bop_streams,
    )

    _template_dir = Path(__file__).resolve().parent.parent / "templates" / "pdf"
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = generate_plant_diagram(
            base_image_path=_template_dir / "PEMPFD1.png",
            overlay_image_path=_template_dir / "Calicat-PFD.png",
            output_dir=Path(tmpdir),
            **pfd_inputs,
        )
        png_bytes = out_path.read_bytes()

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/scenarios/{scenario_id}/pdf")
async def download_pdf(
    request: Request,
    scenario_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Generate and download PDF report for a scenario.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(L) where L is the complexity of PDF generation
    """
    from app.services.pdf_service import generate_pdf

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return RedirectResponse(url="/?error=not_found", status_code=303)

    try:
        pdf_bytes = await generate_pdf(db, scenario_id)
    except (ValueError, RuntimeError) as exc:
        logger.error("PDF generation failed for scenario %s: %s", scenario_id, exc)
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=pdf_failed",
            status_code=303,
        )

    filename = f"lcoh_report_{scenario_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/scenarios/{scenario_id}/csvs")
async def download_csvs_zip(
    request: Request,
    scenario_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Bundle all current scenario artifacts as CSVs inside a ZIP.

    Parquet artifacts are converted to CSV on-the-fly via pandas; raw CSVs
    are included as-is; JSON and other types are preserved with their
    original extension.

    Cyclomatic complexity: 7
    Algorithmic complexity: O(N * B) where N is artifact count and B avg bytes
    """
    import io
    import zipfile
    from pathlib import Path as _Path

    import pandas as pd

    from app.services.artifact_service import load_all_current_artifacts

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return RedirectResponse(url="/?error=not_found", status_code=303)

    active_tier = await get_user_active_tier(db, user.id)
    tier_slug = active_tier.slug if active_tier is not None else "free"
    if tier_slug == "free":
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=premium_required",
            status_code=303,
        )

    artifacts = await load_all_current_artifacts(db, scenario_id)
    # Do not short-circuit on empty artifacts here: an optimized scenario with no
    # step artifacts can still produce a valid ZIP via the optimization/ folder.
    # The written==0 guard below handles the truly empty case.

    buf = io.BytesIO()
    written: int = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for artifact, step_number, data in artifacts:
            original_name = _Path(artifact.file_path).name
            ext = (artifact.artifact_type or "").lower()
            arc_dir = f"step_{step_number}"
            if ext == "parquet":
                try:
                    df = pd.read_parquet(io.BytesIO(data))
                except (ValueError, OSError) as exc:
                    logger.warning(
                        "Skipping parquet %s in csv-zip for %s: %s",
                        original_name, scenario_id, exc,
                    )
                    continue
                csv_name = original_name.rsplit(".", 1)[0] + ".csv"
                zf.writestr(f"{arc_dir}/{csv_name}", df.to_csv(index=False).encode("utf-8"))
            else:
                zf.writestr(f"{arc_dir}/{original_name}", data)
            written += 1

        # Single-row consolidated KPI table at the top level of the ZIP.
        # Mirrors refcode `scenario_compilation_data.csv` from stage_6.
        # Built from per-step output_summary rows already in DB — no engine re-run.
        try:
            from app.services.scenario_compilation_service import (
                build_compilation_csv_bytes,
            )
            compilation_bytes = await build_compilation_csv_bytes(db, scenario)
            zf.writestr("scenario_compilation.csv", compilation_bytes)
            written += 1
        except (KeyError, AttributeError, ValueError) as exc:
            logger.warning(
                "Skipping scenario_compilation.csv for %s: %s", scenario_id, exc,
            )

        # Optimization mesh data (only if this scenario was promoted from an optimization run).
        # Must be placed inside the ZipFile context so zf is still open for writing.
        # Cyclomatic complexity: 3  Algorithmic complexity: O(N) where N = mesh cases
        from app.services.optimization_report_service import build_report_context

        opt_context = await build_report_context(db, scenario_id)
        if opt_context is not None and not opt_context.is_legacy and not opt_context.mesh_df.empty:
            # optimization/mesh_points.csv
            mesh_buf = io.StringIO()
            opt_context.mesh_df.to_csv(mesh_buf, index=False)
            zf.writestr("optimization/mesh_points.csv", mesh_buf.getvalue())

            # optimization/run_summary.csv — single-row summary of the run metadata
            run_summary_df = pd.DataFrame([{
                "run_id": str(opt_context.run.id),
                "objective": opt_context.run.objective,
                "total_cases": opt_context.run.total_cases,
                "completed_cases": opt_context.run.completed_cases,
                "failed_cases": opt_context.run.failed_cases,
                "best_case_id": str(opt_context.best_case_id) if opt_context.best_case_id else "",
                "best_lcoh_usd_per_kg": (
                    float(opt_context.top_n.iloc[0]["lcoh_usd_per_kg"])
                    if not opt_context.top_n.empty else None
                ),
                "best_nav_musd": (
                    float(opt_context.top_n.iloc[0]["nav_musd"])
                    if not opt_context.top_n.empty else None
                ),
                "started_at": (
                    opt_context.run.started_at.isoformat()
                    if opt_context.run.started_at else ""
                ),
                "completed_at": (
                    opt_context.run.completed_at.isoformat()
                    if opt_context.run.completed_at else ""
                ),
            }])
            summary_buf = io.StringIO()
            run_summary_df.to_csv(summary_buf, index=False)
            zf.writestr("optimization/run_summary.csv", summary_buf.getvalue())

            # optimization/top_5_comparison.csv — top-N cases ranked by objective
            top_n_buf = io.StringIO()
            opt_context.top_n.to_csv(top_n_buf, index=False)
            zf.writestr("optimization/top_5_comparison.csv", top_n_buf.getvalue())

            written += 3

    if written == 0:
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=no_csv_data",
            status_code=303,
        )

    safe_name = (scenario.name or str(scenario_id)).replace("/", "_").replace("\\", "_")
    filename = f"data_{safe_name}.zip"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/scenarios/{scenario_id}/optimization-mesh.csv")
async def download_optimization_mesh_csv(
    request: Request,
    scenario_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download the mesh of cases as a CSV. Premium-only.

    Returns a 303 redirect with error=premium_required for free-tier users.
    Returns a 303 redirect with error=not_found for unknown / unauthorised scenarios.
    Returns a 303 redirect with error=no_optimization_data when no mesh exists.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N = completed cases
    """
    import io

    from app.services.optimization_report_service import build_report_context

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return RedirectResponse(url="/?error=not_found", status_code=303)

    active_tier = await get_user_active_tier(db, user.id)
    tier_slug = active_tier.slug if active_tier is not None else "free"
    if tier_slug == "free":
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=premium_required",
            status_code=303,
        )

    context = await build_report_context(db, scenario_id)
    if context is None or context.is_legacy or context.mesh_df.empty:
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=no_optimization_data",
            status_code=303,
        )

    buf = io.StringIO()
    context.mesh_df.to_csv(buf, index=False)
    safe_name = (scenario.name or str(scenario_id)).replace("/", "_").replace("\\", "_")
    filename = f"optimization_mesh_{safe_name}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


_ALLOWED_OPTIMIZATION_CHARTS: frozenset[str] = frozenset({"voxel_3d", "faceted", "top_n"})


@router.get("/scenarios/{scenario_id}/optimization-charts/{chart_name}.png")
async def get_optimization_chart(
    request: Request,
    scenario_id: uuid.UUID,
    chart_name: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve an optimization chart PNG, generated on-the-fly and HTTP-cached.

    Cases are immutable once the run is finalized, so the chart is immutable
    and an aggressive 1-year immutable cache is applied.

    Returns 404 for unknown chart names, scenarios that don't belong to the
    authenticated user, or scenarios that have no completed optimization run.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) where N = mesh cases in the promoting run
    """
    import tempfile
    from pathlib import Path as _Path

    from app.services import chart_service
    from app.services.optimization_report_service import build_report_context

    if chart_name not in _ALLOWED_OPTIMIZATION_CHARTS:
        return Response(status_code=404)

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return Response(status_code=404)

    context = await build_report_context(db, scenario_id)
    if context is None or context.is_legacy or context.mesh_df.empty:
        return Response(status_code=404)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = _Path(tmp)
        if chart_name == "voxel_3d":
            png_path = chart_service.optimization_3d_voxel_plot(
                context.mesh_df, tmp_path, context.objective,
            )
        elif chart_name == "faceted":
            png_path = chart_service.optimization_faceted_heatmap(
                context.mesh_df, tmp_path, context.objective,
            )
        else:  # top_n
            png_path = chart_service.optimization_top_n_chart(
                context.top_n, tmp_path, n=5,
            )
        png_bytes = png_path.read_bytes()

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{context.run.id}-{chart_name}"',
        },
    )
