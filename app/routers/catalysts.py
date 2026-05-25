"""Catalysts catalog route — read-only view for paid users + user-facing CRUD for private items.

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
from app.models.catalyst import Catalyst
from app.models.tier import Tier
from app.models.user import User
from app.services import catalog_service as cs

router = APIRouter(prefix="/catalysts", tags=["catalysts"])
templates = Jinja2Templates(directory="app/templates")


@router.get("", response_class=HTMLResponse)
async def catalysts_page(
    request: Request,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the catalysts catalog page.

    Admin (non-simulating) sees all catalysts.
    Other users see only catalysts with NULL min_tier_slug or whose
    min_tier rank <= the user's active tier rank, plus their own private items.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N is number of catalysts
    """
    is_simulating = getattr(request.state, "is_simulating", False)

    if user.is_admin and not is_simulating:
        stmt = select(Catalyst).order_by(Catalyst.name)
    else:
        user_tier = request.state.active_tier
        user_rank: int = user_tier.rank if user_tier else 0
        allowed_slugs = (await db.execute(
            select(Tier.slug).where(Tier.rank <= user_rank)
        )).scalars().all()
        stmt = (
            select(Catalyst)
            .where(cs.visible_clause(Catalyst, owner_id=user.id, allowed_slugs=allowed_slugs))
            .order_by(Catalyst.name)
        )

    catalysts = (await db.execute(stmt)).scalars().all()
    tiers = (
        (await db.execute(select(Tier).where(Tier.is_active == True).order_by(Tier.rank)))  # noqa: E712
        .scalars().all()
    )
    return templates.TemplateResponse(
        "catalysts/index.html",
        {"request": request, "user": user, "catalysts": catalysts, "tiers": tiers},
    )


@router.get("/new", response_class=HTMLResponse)
async def new_catalyst_form(
    request: Request,
    user: User = Depends(require_paid),
) -> HTMLResponse:
    """Render the create form for a user's private catalyst.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse(
        "catalysts/form.html",
        {"request": request, "user": user, "catalyst": None, "is_new": True},
    )


@router.get("/{catalyst_id}/edit", response_class=HTMLResponse, response_model=None)
async def edit_catalyst_form(
    request: Request,
    catalyst_id: uuid.UUID,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    """Render the edit form for the user's own private catalyst.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    cat = await db.get(Catalyst, catalyst_id)
    if cat is None:
        return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    try:
        cs.assert_can_mutate(cat, user)
    except cs.CatalogForbiddenError:
        return RedirectResponse(url="/catalysts?error=forbidden", status_code=303)
    return templates.TemplateResponse(
        "catalysts/form.html",
        {"request": request, "user": user, "catalyst": cat, "is_new": False},
    )


@router.post("/save", response_model=None)
async def save_catalyst(
    request: Request,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update the user's own private catalyst.

    Forces is_system=False, owner_id=user, min_tier_slug=None. Rejects names that
    collide with a system item or another of the user's private items.

    # Cyclomatic complexity: 7
    # Algorithmic complexity: O(1)
    """
    form = await request.form()
    cat_id = form.get("catalyst_id")
    if cat_id:
        try:
            cat_uuid = uuid.UUID(str(cat_id))
        except ValueError:
            return RedirectResponse(url="/catalysts?error=invalid_id", status_code=303)
        cat = await db.get(Catalyst, cat_uuid)
        if cat is None:
            return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
        try:
            cs.assert_can_mutate(cat, user)
        except cs.CatalogForbiddenError:
            return RedirectResponse(url="/catalysts?error=forbidden", status_code=303)
    else:
        cat = Catalyst()

    try:
        data = cs.parse_catalyst_form(form)
        await cs.assert_name_available(
            db, Catalyst, name=data["name"], owner_id=user.id,
            exclude_id=cat.id if cat_id else None,
        )
    except cs.CatalogValidationError as exc:
        return RedirectResponse(url=f"/catalysts?error={exc.code}", status_code=303)

    for key, value in data.items():
        setattr(cat, key, value)
    if not cat_id:
        # New private item: stamp ownership/visibility. On edit these are
        # preserved (assert_can_mutate already authorized the caller), so an
        # admin editing a user's private item cannot reassign its owner.
        cat.is_system = False
        cat.owner_id = user.id
        cat.min_tier_slug = None
        db.add(cat)
    await db.commit()
    return RedirectResponse(url="/catalysts", status_code=303)


@router.post("/{catalyst_id}/delete", response_model=None)
async def delete_catalyst(
    catalyst_id: uuid.UUID,
    user: User = Depends(require_paid),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Delete the user's own private catalyst.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    cat = await db.get(Catalyst, catalyst_id)
    if cat is None:
        return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    try:
        cs.assert_can_mutate(cat, user)
    except cs.CatalogForbiddenError:
        return RedirectResponse(url="/catalysts?error=forbidden", status_code=303)
    await db.delete(cat)
    await db.commit()
    return RedirectResponse(url="/catalysts", status_code=303)
