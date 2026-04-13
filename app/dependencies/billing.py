"""Billing dependency — tier enforcement for route protection.

Usage:
    @router.get("/premium-feature")
    async def feature(user: User = Depends(require_tier("pro"))):
        ...

Unauthenticated users → AuthRedirectError → login redirect (not payment wall).
Insufficient tier → InsufficientTierError → /billing/upgrade redirect.

Admin simulation: when an admin uses "Use as:", request.state.is_simulating=True
and request.state.active_tier holds the simulated tier. Dependencies honour this
so the admin can experience exactly what that tier sees.
"""
from __future__ import annotations

import logging

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.tier import Tier
from app.models.user import User
from app.services.billing_service import get_user_active_tier


class InsufficientTierError(Exception):
    """Raised when user's tier rank is below the required minimum.

    Handled by an exception handler in app.main that redirects to /billing/upgrade.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    def __init__(self, required_slug: str) -> None:
        self.required_slug = required_slug
        super().__init__(f"Requires tier: {required_slug}")


def _effective_tier(request: Request, db_tier):
    """Return the tier to enforce: simulated tier if admin is simulating, else db_tier.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    if getattr(request.state, "is_simulating", False):
        return request.state.active_tier
    return db_tier


def require_tier(min_slug: str):
    """Return a FastAPI dependency that enforces a minimum tier.

    Respects admin simulation: when is_simulating=True, the simulated tier is
    used instead of the user's real subscription.
    Real admin without simulation bypasses tier checks entirely.

    # Cyclomatic complexity: 1 (outer) + 5 (inner)
    # Algorithmic complexity: O(1)
    """

    async def _dependency(
        request: Request,
        db: AsyncSession = Depends(get_db),
        user: User = Depends(get_current_user),
    ) -> User:
        """Enforce tier access control.

        # Cyclomatic complexity: 5
        # Algorithmic complexity: O(1)
        """
        is_simulating = getattr(request.state, "is_simulating", False)

        if user.is_admin and not is_simulating:
            return user

        stmt = select(Tier).where(Tier.slug == min_slug, Tier.is_active == True)  # noqa: E712
        result = await db.execute(stmt)
        required_tier = result.scalar_one_or_none()
        if required_tier is None:
            logging.getLogger(__name__).error(
                "require_tier: tier '%s' not found in DB — allowing access", min_slug
            )
            return user

        if is_simulating:
            user_tier = request.state.active_tier
        else:
            user_tier = await get_user_active_tier(db, user.id)

        user_rank = user_tier.rank if user_tier else 0

        if user_rank >= required_tier.rank:
            return user

        raise InsufficientTierError(required_slug=min_slug)

    return _dependency


async def require_paid(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> User:
    """FastAPI dependency that allows access only to paid-tier users and admins.

    Respects admin simulation: when is_simulating=True, uses simulated tier.
    Real admin without simulation bypasses entirely.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    is_simulating = getattr(request.state, "is_simulating", False)

    if user.is_admin and not is_simulating:
        return user

    if is_simulating:
        user_tier = request.state.active_tier
    else:
        user_tier = await get_user_active_tier(db, user.id)

    if user_tier and user_tier.price_usd_month > 0:
        return user

    raise InsufficientTierError(required_slug="paid")
