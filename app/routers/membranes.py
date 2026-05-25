"""Membranes catalog route — read-only view for paid users + user-facing CRUD for private items.

Filtering: admin (non-simulating) sees all. Others see only records whose
min_tier_slug is NULL or whose tier rank <= user's active tier rank, plus
the user's own private items.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.billing import require_paid
from app.models.membrane import Membrane
from app.models.tier import Tier
from app.models.user import User
from app.services import catalog_service as cs

router = APIRouter(prefix="/membranes", tags=["membranes"])
templates = Jinja2Templates(directory="app/templates")


@router.get("", response_class=HTMLResponse)
async def membranes_page(
    request: Request,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the membranes catalog page.

    Admin (non-simulating) sees all membranes.
    Other users see only membranes with NULL min_tier_slug or whose
    min_tier rank <= the user's active tier rank, plus their own private items.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N is number of membranes
    """
    is_simulating = getattr(request.state, "is_simulating", False)

    if user.is_admin and not is_simulating:
        stmt = select(Membrane).order_by(Membrane.name)
    else:
        user_tier = request.state.active_tier
        user_rank: int = user_tier.rank if user_tier else 0
        allowed_slugs = (await db.execute(
            select(Tier.slug).where(Tier.rank <= user_rank)
        )).scalars().all()
        stmt = (
            select(Membrane)
            .where(cs.visible_clause(Membrane, owner_id=user.id, allowed_slugs=allowed_slugs))
            .order_by(Membrane.name)
        )

    membranes = (await db.execute(stmt)).scalars().all()
    tiers = (
        (await db.execute(select(Tier).where(Tier.is_active == True).order_by(Tier.rank)))  # noqa: E712
        .scalars().all()
    )
    return templates.TemplateResponse(
        "membranes/index.html",
        {"request": request, "user": user, "membranes": membranes, "tiers": tiers},
    )


@router.get("/new", response_class=HTMLResponse)
async def new_membrane_form(
    request: Request,
    user: User = Depends(require_paid),
) -> HTMLResponse:
    """Render the create form for a user's private membrane.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "membranes/form.html",
        {"request": request, "user": user, "membrane": None, "is_new": True},
    )


@router.get("/{membrane_id}/edit", response_class=HTMLResponse, response_model=None)
async def edit_membrane_form(
    request: Request,
    membrane_id: uuid.UUID,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    """Render the edit form for the user's own private membrane.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    mem = await db.get(Membrane, membrane_id)
    if mem is None:
        return RedirectResponse(url="/membranes?error=not_found", status_code=303)
    try:
        cs.assert_can_mutate(mem, user)
    except cs.CatalogForbiddenError:
        return RedirectResponse(url="/membranes?error=forbidden", status_code=303)
    return templates.TemplateResponse(
        "membranes/form.html",
        {"request": request, "user": user, "membrane": mem, "is_new": False},
    )


@router.post("/save", response_model=None)
async def save_membrane(
    request: Request,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update the user's own private membrane.

    Forces is_system=False, owner_id=user, min_tier_slug=None. Rejects names that collide with a system item or another of the user's private items.

    # Cyclomatic complexity: 7
    # Algorithmic complexity: O(R) where R is number of FRR rows
    """
    form = await request.form()
    mem_id = form.get("membrane_id")
    if mem_id:
        try:
            mem_uuid = uuid.UUID(str(mem_id))
        except ValueError:
            return RedirectResponse(url="/membranes?error=invalid_id", status_code=303)
        mem = await db.get(Membrane, mem_uuid)
        if mem is None:
            return RedirectResponse(url="/membranes?error=not_found", status_code=303)
        try:
            cs.assert_can_mutate(mem, user)
        except cs.CatalogForbiddenError:
            return RedirectResponse(url="/membranes?error=forbidden", status_code=303)
    else:
        mem = Membrane()

    try:
        data = cs.parse_membrane_form(
            form,
            frr_temp=form.getlist("frr_temp"),
            frr_cd=form.getlist("frr_cd"),
            frr_val=form.getlist("frr_val"),
        )
        await cs.assert_name_available(
            db, Membrane, name=data["name"], owner_id=user.id,
            exclude_id=mem.id if mem_id else None,
        )
    except cs.CatalogValidationError as exc:
        return RedirectResponse(url=f"/membranes?error={exc.code}", status_code=303)

    for key, value in data.items():
        setattr(mem, key, value)
    if not mem_id:
        # New private item: stamp ownership/visibility. On edit these are
        # preserved (assert_can_mutate already authorized the caller), so an
        # admin editing a user's private item cannot reassign its owner.
        mem.is_system = False
        mem.owner_id = user.id
        mem.min_tier_slug = None
        db.add(mem)
    await db.commit()
    return RedirectResponse(url="/membranes", status_code=303)


@router.post("/{membrane_id}/delete", response_model=None)
async def delete_membrane(
    membrane_id: uuid.UUID,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Delete the user's own private membrane.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    mem = await db.get(Membrane, membrane_id)
    if mem is None:
        return RedirectResponse(url="/membranes?error=not_found", status_code=303)
    try:
        cs.assert_can_mutate(mem, user)
    except cs.CatalogForbiddenError:
        return RedirectResponse(url="/membranes?error=forbidden", status_code=303)
    await db.delete(mem)
    await db.commit()
    return RedirectResponse(url="/membranes", status_code=303)
