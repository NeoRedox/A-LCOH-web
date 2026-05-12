"""Account routes: user profile and subscription management.

# Cyclomatic complexity annotations are included per function.
# Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

import bcrypt

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.subscription import Subscription
from app.models.user import User
from app.services import api_key_service
from app.services.billing_service import cancel_subscription, get_user_active_subscription, get_user_active_tier, get_user_display_subscription

router = APIRouter(prefix="/account", tags=["account"])
templates = Jinja2Templates(directory="app/templates")


@router.get("", response_class=HTMLResponse)
async def account_page(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the user account page with profile and subscription info.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone
    active_tier = await get_user_active_tier(db, user.id)
    active_subscription = await get_user_display_subscription(db, user.id)
    return templates.TemplateResponse(
        "account/index.html",
        {
            "request": request,
            "user": user,
            "active_tier": active_tier,
            "active_subscription": active_subscription,
            "now": datetime.now(tz=timezone.utc),
            "pw_error": request.query_params.get("pw_error"),
        },
    )


@router.post("/profile", response_class=RedirectResponse, response_model=None)
async def update_profile(
    request: Request,
    display_name: str = Form(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Update the user's display name.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user.display_name = display_name or None
    await db.commit()
    return RedirectResponse(url=request.url_for("account_page"), status_code=303)


@router.post("/cancel-subscription", response_class=RedirectResponse, response_model=None)
async def cancel_subscription_route(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Cancel the user's active subscription.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(Subscription).where(
            Subscription.user_id == user.id,
            Subscription.status == "active",
        ).limit(1)
    )
    subscription = result.scalars().first()
    if subscription is not None:
        await cancel_subscription(db, subscription)
    return RedirectResponse(url=request.url_for("account_page"), status_code=303)


@router.post("/change-password", response_class=RedirectResponse, response_model=None)
async def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse | templates.TemplateResponse:
    """Change the user's password after verifying the current one.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if not bcrypt.checkpw(
        current_password.encode("utf-8"), user.password_hash.encode("utf-8")
    ):
        active_tier = await get_user_active_tier(db, user.id)
        active_subscription = await get_user_active_subscription(db, user.id)
        return templates.TemplateResponse(
            "account/index.html",
            {
                "request": request,
                "user": user,
                "active_tier": active_tier,
                "active_subscription": active_subscription,
                "pw_error": "Current password is incorrect.",
            },
            status_code=400,
        )
    user.password_hash = bcrypt.hashpw(
        new_password.encode("utf-8"), bcrypt.gensalt()
    ).decode("utf-8")
    await db.commit()
    return RedirectResponse(url=request.url_for("account_page"), status_code=303)


@router.get("/api-keys", response_class=HTMLResponse)
async def api_keys_page(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render the API keys management page (active keys only).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)  — N = keys per user
    """
    rows = await api_key_service.list_user_api_keys(db, user_id=user.id)
    active = [r for r in rows if r.revoked_at is None]
    return templates.TemplateResponse(
        "account/api_keys.html",
        {"request": request, "user": user, "keys": active},
    )
