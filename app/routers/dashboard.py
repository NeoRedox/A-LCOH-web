"""Dashboard routes: sessions and scenario listing.

Cyclomatic complexity annotations are included per function.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.session import Session
from app.models.user import User
from app.services.scenario_service import (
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
    """Render the dashboard with all user sessions.

    # Cyclomatic complexity: 1
    """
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

    # Cyclomatic complexity: 2
    """
    from sqlalchemy import select

    stmt = (
        select(Session)
        .where(Session.id == session_id, Session.user_id == user.id)
    )
    result = await db.execute(stmt)
    session_obj = result.scalar_one_or_none()

    if session_obj is None:
        return HTMLResponse("Session not found", status_code=404)

    scenarios = await list_user_scenarios(db, user.id, session_id=session_id)

    return templates.TemplateResponse(
        "session_detail.html",
        {
            "request": request,
            "user": user,
            "session": session_obj,
            "scenarios": scenarios,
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

    # Cyclomatic complexity: 1
    """
    scenario = await create_scenario(
        db, user.id, session_id, name=name, description=description
    )
    await db.commit()
    return RedirectResponse(
        url=f"/scenarios/{scenario.id}/steps/1", status_code=303
    )
