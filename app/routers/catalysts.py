"""Catalysts catalog route — read-only view for paid users.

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
from app.models.catalyst import Catalyst
from app.models.tier import Tier
from app.models.user import User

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
    min_tier rank <= the user's active tier rank.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N is number of catalysts
    """
    is_simulating = getattr(request.state, "is_simulating", False)

    if user.is_admin and not is_simulating:
        stmt = select(Catalyst).order_by(Catalyst.name)
    else:
        user_tier = request.state.active_tier
        user_rank: int = user_tier.rank if user_tier else 0

        allowed_slugs_stmt = select(Tier.slug).where(Tier.rank <= user_rank)
        allowed_slugs = (await db.execute(allowed_slugs_stmt)).scalars().all()

        stmt = (
            select(Catalyst)
            .where(
                or_(
                    Catalyst.min_tier_slug.is_(None),
                    Catalyst.min_tier_slug.in_(allowed_slugs),
                )
            )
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
