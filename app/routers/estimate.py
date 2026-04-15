# app/routers/estimate.py
"""HTMX endpoints for live case-count + duration estimates on the optimize form.

Returns partial HTML for HTMX injection. No DB writes — read-only.

Cyclomatic complexity: documented per function
Algorithmic complexity: O(1) for scenario, O(S) for session (S = scenarios in session)
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Form, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.templating import _TemplateResponse

from app.config import get_settings
from app.db import get_db
from app.models.scenario import Scenario
from app.services import metrics_service
from app.services.billing_service import get_user_active_tier
from app.services.concurrency_service import user_active_optimization
from app.services.estimate_service import (
    classify_case_count,
    estimate_duration_seconds,
    estimate_mesh_cases,
    format_duration_human,
)
from app.services.optimization_error_messages import get_error_message
from app.services.optimization_preflight import run_preflight
from app.services.mesh_generator import OptimizationConfig

router = APIRouter(tags=["estimate"])
templates = Jinja2Templates(directory="app/templates")


def _parse_form_lists(
    membrane_candidates: list[str],
    pressure_range_bar: list[str],
    mesh_points: str,
) -> tuple[int, int, int]:
    """Coerce form list inputs to the 3 mesh dimensions.

    Returns (n_membranes, n_pressures, mesh_points_int).
    Returns 0 for mesh_points if the value is not a valid integer.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    try:
        mp = int(mesh_points)
    except (TypeError, ValueError):
        mp = 0
    return len(membrane_candidates), len(pressure_range_bar), mp


@router.post("/scenarios/{scenario_id}/optimize/estimate")
async def scenario_estimate(
    request: Request,
    scenario_id: uuid.UUID,
    membrane_candidates: list[str] = Form(default_factory=list),
    pressure_range_bar: list[str] = Form(default_factory=list),
    mesh_points: str = Form("11"),
    db: AsyncSession = Depends(get_db),
) -> _TemplateResponse:
    """Return estimate partial HTML for a single-scenario optimization.

    Computes total cases = M * P * G, estimates duration, classifies result.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    m, p, g = _parse_form_lists(membrane_candidates, pressure_range_bar, mesh_points)
    try:
        total = estimate_mesh_cases(membranes=m, pressures=p, mesh_points=g) if m > 0 and p > 0 and g > 0 else 0
    except ValueError:
        total = 0
    duration_s = (
        estimate_duration_seconds(
            total_cases=total,
            avg_case_s=metrics_service.get_avg_case_seconds(),
            workers=settings.worker_concurrency,
        )
        if total > 0
        else 0
    )
    cls = classify_case_count(
        total,
        warn=settings.warn_cases_threshold,
        hard_cap=settings.max_cases_per_scenario,
    )

    user_id_str = request.session.get("user_id")
    active = None
    if user_id_str:
        active = await user_active_optimization(db, uuid.UUID(user_id_str))

    # Dry-run preflight: surface errors in estimate modal before submit
    preflight_error_code = None
    preflight_error_msg = None
    if user_id_str and m > 0 and p > 0 and g > 0:
        from app.models.user import User as _User
        _user_res = await db.execute(select(_User).where(_User.id == uuid.UUID(user_id_str)))
        _user = _user_res.scalar_one_or_none()
        # Load scenario to resolve session_id for preflight ownership check
        _sc_res = await db.execute(select(Scenario).where(Scenario.id == scenario_id))
        _scenario = _sc_res.scalar_one_or_none()
        if _user is not None and _scenario is not None:
            _user.active_tier = await get_user_active_tier(db, _user.id)
            _config = OptimizationConfig(
                objective="lcoh",
                membrane_candidates=membrane_candidates,
                pressure_range_bar=[float(x) for x in pressure_range_bar],
                mesh_points=g,
            )
            preflight = await run_preflight(
                session_id=_scenario.session_id,
                user=_user,
                scenario_ids=[scenario_id],
                config=_config,
                db=db,
            )
            preflight_error_code = preflight.error_code.value if not preflight.is_valid else None
            if not preflight.is_valid:
                _msg = get_error_message(preflight.error_code, preflight.error_details)
                preflight_error_msg = _msg.description

    return templates.TemplateResponse(
        "components/optimization_estimate_partial.html",
        {
            "request": request,
            "scope": "scenario",
            "total": total,
            "duration_human": format_duration_human(duration_s),
            "duration_s": duration_s,
            "classification": cls,
            "warn": settings.warn_cases_threshold,
            "hard_cap": settings.max_cases_per_scenario,
            "active": active,
            "workers": settings.worker_concurrency,
            "avg_case_s": metrics_service.get_avg_case_seconds(),
            "preflight_error_code": preflight_error_code,
            "preflight_error_msg": preflight_error_msg,
        },
    )


@router.post("/sessions/{session_id}/optimize/estimate")
async def session_estimate(
    request: Request,
    session_id: uuid.UUID,
    membrane_candidates: list[str] = Form(default_factory=list),
    pressure_range_bar: list[str] = Form(default_factory=list),
    mesh_points: str = Form("11"),
    db: AsyncSession = Depends(get_db),
) -> _TemplateResponse:
    """Return estimate partial HTML for a session optimization.

    Counts scenarios with current_step >= 5, multiplies by per-scenario case count.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is the number of scenarios in the session
    """
    settings = get_settings()
    m, p, g = _parse_form_lists(membrane_candidates, pressure_range_bar, mesh_points)
    try:
        per_scenario = (
            estimate_mesh_cases(
                membranes=max(m, 1), pressures=max(p, 1), mesh_points=max(g, 1),
            )
            if m > 0 and p > 0 and g > 0
            else 0
        )
    except ValueError:
        per_scenario = 0

    scenario_ids = (
        await db.execute(
            select(Scenario.id).where(
                Scenario.session_id == session_id,
                Scenario.current_step >= 5,
            )
        )
    ).scalars().all()
    n_scenarios = len(scenario_ids)
    total = per_scenario * n_scenarios

    duration_s = (
        estimate_duration_seconds(
            total_cases=total,
            avg_case_s=metrics_service.get_avg_case_seconds(),
            workers=settings.worker_concurrency,
        )
        if total > 0
        else 0
    )
    cls = classify_case_count(
        total,
        warn=settings.warn_cases_threshold,
        hard_cap=settings.max_cases_per_session,
    )

    user_id_str = request.session.get("user_id")
    active = None
    if user_id_str:
        active = await user_active_optimization(db, uuid.UUID(user_id_str))

    # Dry-run preflight: surface errors in estimate modal before submit
    preflight_error_code = None
    preflight_error_msg = None
    if user_id_str and m > 0 and p > 0 and g > 0 and len(scenario_ids) > 0:
        from app.models.user import User as _User
        _user_res = await db.execute(select(_User).where(_User.id == uuid.UUID(user_id_str)))
        _user = _user_res.scalar_one_or_none()
        if _user is not None:
            _user.active_tier = await get_user_active_tier(db, _user.id)
            _config = OptimizationConfig(
                objective="lcoh",
                membrane_candidates=membrane_candidates,
                pressure_range_bar=[float(x) for x in pressure_range_bar],
                mesh_points=g,
            )
            preflight = await run_preflight(
                session_id=session_id,
                user=_user,
                scenario_ids=list(scenario_ids),
                config=_config,
                db=db,
            )
            preflight_error_code = preflight.error_code.value if not preflight.is_valid else None
            if not preflight.is_valid:
                _msg = get_error_message(preflight.error_code, preflight.error_details)
                preflight_error_msg = _msg.description

    return templates.TemplateResponse(
        "components/optimization_estimate_partial.html",
        {
            "request": request,
            "scope": "session",
            "total": total,
            "per_scenario": per_scenario,
            "n_scenarios": n_scenarios,
            "duration_human": format_duration_human(duration_s),
            "duration_s": duration_s,
            "classification": cls,
            "warn": settings.warn_cases_threshold,
            "hard_cap": settings.max_cases_per_session,
            "active": active,
            "workers": settings.worker_concurrency,
            "avg_case_s": metrics_service.get_avg_case_seconds(),
            "preflight_error_code": preflight_error_code,
            "preflight_error_msg": preflight_error_msg,
        },
    )
