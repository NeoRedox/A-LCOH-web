# app/routers/deletion.py
"""Soft-delete endpoints for sessions and scenarios.

Confirm-by-name pattern: user types the resource name to confirm deletion.
All error paths redirect (browser-facing routes) per CLAUDE.md policy.

# Cyclomatic complexity per endpoint: documented inline
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.scenario import Scenario
from app.models.session import Session
from app.models.user import User
from app.services.deletion_service import (
    DeletionBlocked,
    soft_delete_scenario,
    soft_delete_session,
)

router = APIRouter(tags=["deletion"])
templates = Jinja2Templates(directory="app/templates")


async def _load_owned_session(
    db: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID,
) -> Session:
    """Load a Session owned by user or raise 404.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(Session).where(
            Session.id == session_id,
            Session.user_id == user_id,
            Session.deleted_at.is_(None),
        )
    )
    sess = result.scalar_one_or_none()
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return sess


async def _load_owned_scenario(
    db: AsyncSession, scenario_id: uuid.UUID, user_id: uuid.UUID,
) -> Scenario:
    """Load a Scenario owned by user or raise 404.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(Scenario).where(
            Scenario.id == scenario_id,
            Scenario.user_id == user_id,
            Scenario.deleted_at.is_(None),
        )
    )
    sc = result.scalar_one_or_none()
    if sc is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return sc


@router.get("/sessions/{session_id}/delete-confirm", response_class=HTMLResponse)
async def confirm_delete_session(
    session_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Render confirmation fragment for session deletion.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    sess = await _load_owned_session(db, session_id, user.id)
    return templates.TemplateResponse(
        "components/delete_confirm_session.html",
        {"request": request, "session": sess},
    )


@router.post("/sessions/{session_id}/delete")
async def delete_session(
    session_id: uuid.UUID,
    request: Request,
    confirm_name: str = Form(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RedirectResponse:
    """Soft-delete session after name confirmation.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    sess = await _load_owned_session(db, session_id, user.id)
    if confirm_name.strip() != sess.name.strip():
        return RedirectResponse(
            f"/sessions/{session_id}?delete_error=name_mismatch", status_code=303,
        )
    try:
        await soft_delete_session(db, session_id)
    except DeletionBlocked:
        return RedirectResponse(
            f"/sessions/{session_id}?delete_error=ACTIVE_OPTIMIZATION_BLOCKS_DELETE",
            status_code=303,
        )
    return RedirectResponse("/dashboard?deleted=session", status_code=303)


@router.get("/scenarios/{scenario_id}/delete-confirm", response_class=HTMLResponse)
async def confirm_delete_scenario(
    scenario_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """Render confirmation fragment for scenario deletion.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    sc = await _load_owned_scenario(db, scenario_id, user.id)
    return templates.TemplateResponse(
        "components/delete_confirm_scenario.html",
        {"request": request, "scenario": sc},
    )


@router.post("/scenarios/{scenario_id}/delete")
async def delete_scenario(
    scenario_id: uuid.UUID,
    request: Request,
    confirm_name: str = Form(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RedirectResponse:
    """Soft-delete scenario after name confirmation.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    sc = await _load_owned_scenario(db, scenario_id, user.id)
    if confirm_name.strip() != sc.name.strip():
        return RedirectResponse(
            f"/scenarios/{scenario_id}/steps/1?delete_error=name_mismatch",
            status_code=303,
        )
    session_id = sc.session_id
    try:
        await soft_delete_scenario(db, scenario_id)
    except DeletionBlocked as e:
        if "only scenario" in str(e):
            return RedirectResponse(
                f"/scenarios/{scenario_id}/steps/1?delete_error=last_scenario",
                status_code=303,
            )
        return RedirectResponse(
            f"/scenarios/{scenario_id}/steps/1?delete_error=ACTIVE_OPTIMIZATION_BLOCKS_DELETE",
            status_code=303,
        )
    return RedirectResponse(f"/sessions/{session_id}?deleted=scenario", status_code=303)
