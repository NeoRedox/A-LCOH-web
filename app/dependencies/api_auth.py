"""Bearer-token auth dependency for /api/v1/*.

Pipeline: header → SHA-256 lookup → User load → premium check →
monthly-run-limit check. Admins bypass premium and limit.

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: O(1) per dependency call (all DB hits indexed)
"""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.user import User
from app.services import api_key_service
from app.services.billing_service import get_user_active_tier
from app.services.scenario_service import count_user_runs_this_month


async def get_current_api_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Resolve and return the authenticated, authorised API user.

    Raises:
        HTTPException(401) — missing/malformed/invalid token.
        HTTPException(403) — inactive user, or not premium.
        HTTPException(429) — monthly run limit reached.

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(1)
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Missing Bearer token",
        )
    token = authorization.split(" ", 1)[1].strip()

    rec = await api_key_service.verify_token(db, token)
    if rec is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked token",
        )

    user = await db.get(User, rec.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail="User inactive",
        )

    if not user.is_admin:
        tier = await get_user_active_tier(db, user.id)
        if tier is None or float(getattr(tier, "price_usd_month", 0) or 0) == 0:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail="API access requires a premium subscription",
            )
        max_runs = getattr(tier, "max_runs_month", None)
        if max_runs is not None:
            used = await count_user_runs_this_month(db, user.id)
            if used >= max_runs:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "detail": "Monthly run limit reached",
                        "limit": max_runs,
                    },
                )

    try:
        await api_key_service.touch_last_used(db, key_id=rec.id)
    except Exception:
        pass

    return user
