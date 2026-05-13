"""Dashboard routes: sessions and scenario listing.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun
from app.models.user import User
from app.services.billing_service import get_user_active_tier
from app.services.concurrency_service import ACTIVE_STATUSES
from app.services.scenario_service import (
    count_user_runs_this_month,
    count_user_scenarios,
    create_scenario,
    create_session,
    list_user_scenarios,
    list_user_sessions,
)

router = APIRouter(tags=["dashboard"])
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the dashboard, or redirect free-tier users to the new-scenario page.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is the number of sessions
    """
    active_tier = await get_user_active_tier(db, user.id)
    is_simulating = getattr(request.state, "is_simulating", False)
    # When simulating a tier, treat as that tier's access level (not admin bypass)
    if is_simulating:
        sim_tier = getattr(request.state, "active_tier", None)
        is_paid = bool(sim_tier and sim_tier.price_usd_month and sim_tier.price_usd_month > 0)
    else:
        is_paid = bool((active_tier and active_tier.price_usd_month > 0) or user.is_admin)
    if not is_paid:
        return RedirectResponse(url="/scenarios/new", status_code=303)

    sessions = await list_user_sessions(db, user.id)

    # Eagerly load scenarios count for each session
    for session_obj in sessions:
        await db.refresh(session_obj, attribute_names=["scenarios"])

    return templates.TemplateResponse(
        "dashboard.html",
        {"request": request, "user": user, "sessions": sessions},
    )


@router.post("/sessions")
async def create_session_route(
    request: Request,
    name: str = Form(...),
    description: str = Form(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create a new session and redirect to its detail page.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    session_obj = await create_session(db, user.id, name, description)
    await db.commit()
    return RedirectResponse(url=f"/sessions/{session_obj.id}", status_code=303)


@router.get("/sessions/{session_id}", response_class=HTMLResponse)
async def session_detail(
    request: Request,
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render session detail with its scenarios.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N is the number of scenarios in the session
    """
    stmt = (
        select(Session)
        .where(Session.id == session_id, Session.user_id == user.id)
    )
    result = await db.execute(stmt)
    session_obj = result.scalar_one_or_none()

    if session_obj is None:
        return HTMLResponse("Session not found", status_code=404)

    scenarios = await list_user_scenarios(db, user.id, session_id=session_id)

    # Find latest active session optimization run to restore HTMX polling on
    # page reload. Use the same ACTIVE_STATUSES list that concurrency_service
    # uses for the global banner so both surfaces agree on what counts as
    # "in-flight" (created → validating → dispatching → orchestrating →
    # finalizing, plus legacy running/pending).
    active_session_run_result = await db.execute(
        select(SessionOptimizationRun)
        .where(
            SessionOptimizationRun.session_id == session_id,
            SessionOptimizationRun.status.in_(ACTIVE_STATUSES),
        )
        .order_by(SessionOptimizationRun.created_at.desc())
        .limit(1)
    )
    active_session_run = active_session_run_result.scalar_one_or_none()

    # Tier cap: expose max_scenarios and tier_slug for the session optimization modal hint.
    # Cyclomatic complexity: 2  Algorithmic complexity: O(1)
    active_tier = await get_user_active_tier(db, user.id)
    max_scenarios = (
        active_tier.max_scenarios
        if active_tier is not None and active_tier.max_scenarios is not None
        else None
    )
    tier_slug = active_tier.slug if active_tier is not None else "free"

    return templates.TemplateResponse(
        "session_detail.html",
        {
            "request": request,
            "user": user,
            "session": session_obj,
            "scenarios": scenarios,
            "active_session_run": active_session_run,
            "max_scenarios": max_scenarios,
            "tier_slug": tier_slug,
        },
    )


@router.post("/sessions/{session_id}/scenarios")
async def create_scenario_route(
    request: Request,
    session_id: uuid.UUID,
    name: str = Form(...),
    description: str = Form(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create a new scenario in a session and redirect to the first step.

    Enforces tier.max_scenarios limit. Admins (non-simulating) bypass limits.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    is_simulating = getattr(request.state, "is_simulating", False)
    if not (user.is_admin and not is_simulating):
        tier = request.state.active_tier
        if tier and tier.max_scenarios is not None:
            count = await count_user_scenarios(db, user.id)
            if count >= tier.max_scenarios:
                return RedirectResponse(
                    url=f"/sessions/{session_id}?error=scenario_limit&limit={tier.max_scenarios}",
                    status_code=303,
                )

    scenario = await create_scenario(
        db, user.id, session_id, name=name, description=description
    )
    await db.commit()
    return RedirectResponse(
        url=f"/scenarios/{scenario.id}/steps/1", status_code=303
    )


@router.get("/scenarios/new")
async def new_scenario_redirect(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create a sessionless scenario immediately and redirect to step 1.

    Free-tier users get ephemeral scenarios with no session.
    Enforces tier.max_scenarios limit. Admins (non-simulating) bypass limits.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    is_simulating = getattr(request.state, "is_simulating", False)
    if not (user.is_admin and not is_simulating):
        tier = request.state.active_tier
        if tier and tier.max_scenarios is not None:
            count = await count_user_scenarios(db, user.id)
            if count >= tier.max_scenarios:
                return RedirectResponse(
                    url=f"/billing/upgrade?error=scenario_limit&limit={tier.max_scenarios}",
                    status_code=303,
                )

    scenario = await create_scenario(db, user.id)
    await db.commit()
    return RedirectResponse(url=f"/scenarios/{scenario.id}/steps/1", status_code=303)
