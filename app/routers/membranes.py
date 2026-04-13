"""Membranes catalog route — read-only view for paid users.

Filtering: admin (non-simulating) sees all. Others see only records whose
min_tier_slug is NULL or whose tier rank <= user's active tier rank.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.billing import require_paid
from app.models.membrane import Membrane
from app.models.tier import Tier
from app.models.user import User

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
    min_tier rank <= the user's active tier rank.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N is number of membranes
    """
    is_simulating = getattr(request.state, "is_simulating", False)

    if user.is_admin and not is_simulating:
        stmt = select(Membrane).order_by(Membrane.name)
    else:
        user_tier = request.state.active_tier
        user_rank: int = user_tier.rank if user_tier else 0

        allowed_slugs_stmt = select(Tier.slug).where(Tier.rank <= user_rank)
        allowed_slugs = (await db.execute(allowed_slugs_stmt)).scalars().all()

        stmt = (
            select(Membrane)
            .where(
                or_(
                    Membrane.min_tier_slug.is_(None),
                    Membrane.min_tier_slug.in_(allowed_slugs),
                )
            )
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
